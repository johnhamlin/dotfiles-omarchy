#!/usr/bin/env python3
"""Unit and live localsend-cli integration tests for clip2iphone."""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import http.server
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import pty
import select
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
from typing import Iterator
import unittest
import zlib

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "private_dot_local" / "bin" / "executable_clip2iphone"
LOCALSEND_CLI = Path("/usr/bin/localsend-cli")
VAR_TMP = Path("/var/tmp")


def _load_clip2iphone_module():
    loader = importlib.machinery.SourceFileLoader("clip2iphone_mod", str(SCRIPT_PATH))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


clip2iphone = _load_clip2iphone_module()


def _free_tcp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _generate_self_signed_cert(directory: Path, name: str) -> tuple[str, str, str, Path, Path]:
    cert_path = directory / f"{name}.pem"
    key_path = directory / f"{name}.key"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            str(key_path),
            "-out",
            str(cert_path),
            "-days",
            "1",
            "-subj",
            f"/CN={name}",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    cert_pem = cert_path.read_text(encoding="utf-8")
    key_pem = key_path.read_text(encoding="utf-8")
    cert_hash = hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert_pem)).hexdigest().upper()
    return cert_pem, key_pem, cert_hash, cert_path, key_path


def _minimal_png_bytes() -> bytes:
    """Build a valid 1x1 RGB PNG using stdlib only."""
    def chunk(kind: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(kind + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    raw_scanline = b"\x00\xff\x00\x80"
    idat = zlib.compress(raw_scanline)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def _write_fake_wl_paste(directory: Path, list_types: list[str], payloads: dict[str, bytes], list_rc: int = 0) -> Path:
    """Create an executable fake wl-paste script serving canned MIME payloads."""
    data_dir = directory / "wl-data"
    data_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, str] = {}
    for idx, (mime, raw) in enumerate(payloads.items()):
        blob = data_dir / f"blob-{idx}.bin"
        blob.write_bytes(raw)
        manifest[mime] = str(blob)
    config = {
        "list_types": list_types,
        "list_rc": list_rc,
        "payloads": manifest,
    }
    config_path = directory / "wl-config.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")

    script = directory / "wl-paste"
    script.write_text(
        f"#!{sys.executable}\n"
        + textwrap.dedent(
            f"""\
            import json, sys
            from pathlib import Path

            cfg = json.loads(Path({str(config_path)!r}).read_text(encoding="utf-8"))
            args = sys.argv[1:]
            if "--list-types" in args:
                if cfg["list_rc"] != 0:
                    sys.stderr.write("Nothing is copied\\n")
                    sys.exit(cfg["list_rc"])
                sys.stdout.write("\\n".join(cfg["list_types"]) + ("\\n" if cfg["list_types"] else ""))
                sys.exit(0)
            mime = None
            if "--type" in args:
                idx = args.index("--type")
                if idx + 1 < len(args):
                    mime = args[idx + 1]
            key = mime if mime is not None else "__default__"
            path = cfg["payloads"].get(key)
            if path is None:
                sys.exit(1)
            sys.stdout.buffer.write(Path(path).read_bytes())
            sys.exit(0)
            """
        ),
        encoding="utf-8",
    )
    script.chmod(0o755)
    return script


class LocalSendCliHarness:
    """Manage an isolated localsend-cli receiver attached to a PTY under /var/tmp."""

    def __init__(self, root: Path, port: int, alias: str = "TestReceiver", auto_accept: bool = True) -> None:
        self.root = root
        self.port = port
        self.alias = alias
        self.auto_accept = auto_accept
        self.dest = root / "dest"
        self.cfg = root / "cfg"
        self.dest.mkdir(parents=True, exist_ok=True)
        self.cfg.mkdir(parents=True, exist_ok=True)
        self._proc: subprocess.Popen[bytes] | None = None
        self._master_fd: int | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._output = bytearray()
        self._thread: threading.Thread | None = None
        self._accepted_prompts = 0

    @property
    def output(self) -> str:
        with self._lock:
            return self._output.decode("utf-8", errors="replace")

    def start(self, ready_timeout: float = 8.0) -> None:
        env = os.environ.copy()
        env["XDG_CONFIG_HOME"] = str(self.cfg)
        master_fd, slave_fd = pty.openpty()
        self._master_fd = master_fd
        self._proc = subprocess.Popen(
            [
                str(LOCALSEND_CLI),
                "--alias",
                self.alias,
                "--port",
                str(self.port),
                "--destination",
                str(self.dest),
            ],
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
            env=env,
            close_fds=True,
        )
        os.close(slave_fd)
        self._thread = threading.Thread(target=self._pump_pty, daemon=True)
        self._thread.start()

        deadline = time.monotonic() + ready_timeout
        while time.monotonic() < deadline:
            if "Ready to accept requests." in self.output:
                return
            if self._proc.poll() is not None:
                raise RuntimeError(f"localsend-cli exited early ({self._proc.returncode}): {self.output}")
            time.sleep(0.05)
        raise TimeoutError(f"localsend-cli did not become ready in {ready_timeout}s: {self.output}")

    def _pump_pty(self) -> None:
        assert self._master_fd is not None
        while not self._stop.is_set():
            try:
                ready, _, _ = select.select([self._master_fd], [], [], 0.05)
            except (OSError, ValueError):
                break
            if not ready:
                continue
            try:
                chunk = os.read(self._master_fd, 4096)
            except OSError:
                break
            if not chunk:
                break
            with self._lock:
                self._output.extend(chunk)
                text = self._output.decode("utf-8", errors="replace")
            if self.auto_accept:
                prompt_count = text.count("Accept?")
                while self._accepted_prompts < prompt_count:
                    self._accepted_prompts += 1
                    time.sleep(0.05)
                    try:
                        os.write(self._master_fd, b"y")
                    except OSError:
                        return

    def stop(self) -> None:
        self._stop.set()
        if self._proc is not None:
            if self._proc.poll() is None:
                self._proc.terminate()
                try:
                    self._proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
                    self._proc.wait(timeout=3)
        if self._thread is not None:
            self._thread.join(timeout=2)
        if self._master_fd is not None:
            try:
                os.close(self._master_fd)
            except OSError:
                pass
            self._master_fd = None


@contextmanager
def _temp_var_dir(prefix: str) -> Iterator[Path]:
    path = Path(tempfile.mkdtemp(prefix=prefix, dir=str(VAR_TMP)))
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


class PrefsAndTargetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="clip2iphone-unit-", dir=str(VAR_TMP)))
        self.cert_pem, self.key_pem, self.cert_hash, _, _ = _generate_self_signed_cert(self.tmp, "sender")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_prefs(self, favorites: list[dict[str, object]], alias: str = "DeskBox") -> Path:
        prefs_path = self.tmp / "shared_preferences.json"
        prefs_path.write_text(
            json.dumps(
                {
                    "flutter.ls_alias": alias,
                    "flutter.ls_security_context": json.dumps(
                        {
                            "certificate": self.cert_pem,
                            "privateKey": self.key_pem,
                            "certificateHash": self.cert_hash,
                        }
                    ),
                    "flutter.ls_favorites": [json.dumps(fav) for fav in favorites],
                }
            ),
            encoding="utf-8",
        )
        return prefs_path

    def test_load_prefs_parses_identity_and_hides_private_key_in_repr(self) -> None:
        prefs_path = self._write_prefs(
            [
                {
                    "alias": "John iPhone",
                    "ip": "192.0.2.20",
                    "port": 53317,
                    "fingerprint": "a" * 64,
                }
            ]
        )
        identity, favorites = clip2iphone.load_prefs(prefs_path)
        self.assertEqual(identity.alias, "DeskBox")
        self.assertEqual(identity.fingerprint, self.cert_hash)
        self.assertNotIn("PRIVATE KEY", repr(identity))
        self.assertEqual(len(favorites), 1)
        self.assertEqual(favorites[0].alias, "John iPhone")
        self.assertEqual(favorites[0].host, "192.0.2.20")
        self.assertEqual(favorites[0].fingerprint, "A" * 64)

    def test_resolve_target_defaults_to_john_iphone_case_insensitive(self) -> None:
        favs = [
            clip2iphone.PeerTarget("Work iPad", "192.0.2.10", 53317, "B" * 64),
            clip2iphone.PeerTarget("john iphone", "192.0.2.20", 53317, "A" * 64),
        ]
        target = clip2iphone.resolve_target(favs)
        self.assertEqual(target.host, "192.0.2.20")
        self.assertEqual(target.fingerprint, "A" * 64)

    def test_resolve_target_sole_favorite_and_ambiguous_error(self) -> None:
        sole = [clip2iphone.PeerTarget("My Tablet", "192.0.2.30", 53318, "C" * 64)]
        self.assertEqual(clip2iphone.resolve_target(sole).alias, "My Tablet")

        multiple = [
            clip2iphone.PeerTarget("Device A", "192.0.2.31", 53317, None),
            clip2iphone.PeerTarget("Device B", "192.0.2.32", 53317, None),
        ]
        with self.assertRaises(clip2iphone.Clip2IphoneError) as ctx:
            clip2iphone.resolve_target(multiple)
        self.assertIn("Device A", str(ctx.exception))
        self.assertIn("Device B", str(ctx.exception))

    def test_resolve_target_explicit_alias_ip_host_and_unknown_alias(self) -> None:
        favs = [clip2iphone.PeerTarget("John iPhone", "192.0.2.20", 53317, "A" * 64)]
        by_alias = clip2iphone.resolve_target(favs, to="JOHN IPHONE")
        self.assertEqual(by_alias.host, "192.0.2.20")
        self.assertEqual(by_alias.fingerprint, "A" * 64)

        by_ip = clip2iphone.resolve_target(favs, to="192.0.2.20")
        self.assertEqual(by_ip.alias, "John iPhone")
        self.assertEqual(by_ip.fingerprint, "A" * 64)

        direct_ip = clip2iphone.resolve_target(favs, to="127.0.0.1", port=54321)
        self.assertEqual(direct_ip.host, "127.0.0.1")
        self.assertEqual(direct_ip.port, 54321)
        self.assertIsNone(direct_ip.fingerprint)

        direct_host = clip2iphone.resolve_target(favs, to="iphone.local", fingerprint="d" * 64)
        self.assertEqual(direct_host.host, "iphone.local")
        self.assertEqual(direct_host.port, 53317)
        self.assertEqual(direct_host.fingerprint, "D" * 64)

        with self.assertRaises(clip2iphone.Clip2IphoneError) as ctx:
            clip2iphone.resolve_target(favs, to="Missing Phone")
        self.assertIn("John iPhone", str(ctx.exception))


class ClipboardReadingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="clip2iphone-clip-", dir=str(VAR_TMP)))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_uri_list_local_files_with_comments_and_percent_encoding(self) -> None:
        spaced = self.tmp / "hello world.txt"
        spaced.write_bytes(b"file-one")
        second = self.tmp / "data.bin"
        second.write_bytes(b"\x00\x01\x02")
        uri_body = (
            "# comment line\n\n"
            f"file://{spaced.parent}/hello%20world.txt\n"
            f"file://localhost{second}\n"
        ).encode("utf-8")
        wl = _write_fake_wl_paste(
            self.tmp,
            ["text/uri-list", "text/plain"],
            {"text/uri-list": uri_body, "text/plain": b"ignored"},
        )
        payload = clip2iphone.read_clipboard(str(wl))
        self.assertEqual(payload.kind, "files")
        self.assertEqual([item.file_name for item in payload.items], ["hello world.txt", "data.bin"])
        self.assertEqual(payload.items[0].file_type, "text/plain")
        self.assertEqual(payload.items[0].sha256, hashlib.sha256(b"file-one").hexdigest())
        self.assertEqual(payload.items[1].file_type, "application/octet-stream")
        self.assertIsNone(payload.items[0].preview)

    def test_uri_list_directory_rejected(self) -> None:
        folder = self.tmp / "myfolder"
        folder.mkdir()
        wl = _write_fake_wl_paste(
            self.tmp,
            ["text/uri-list"],
            {"text/uri-list": f"file://{folder}\n".encode("utf-8")},
        )
        with self.assertRaises(clip2iphone.Clip2IphoneError) as ctx:
            clip2iphone.read_clipboard(str(wl))
        self.assertIn("Folders cannot be sent via clipboard", str(ctx.exception))

    def test_uri_list_https_falls_through_to_text(self) -> None:
        wl = _write_fake_wl_paste(
            self.tmp,
            ["text/uri-list", "text/plain;charset=utf-8"],
            {
                "text/uri-list": b"https://example.com/path\n",
                "text/plain;charset=utf-8": b"https://example.com/path",
            },
        )
        payload = clip2iphone.read_clipboard(str(wl))
        self.assertEqual(payload.kind, "text")
        self.assertEqual(payload.items[0].preview, "https://example.com/path")

    def test_image_mime_priority_png_over_jpeg_and_webp(self) -> None:
        png_bytes = _minimal_png_bytes()
        wl_png = _write_fake_wl_paste(
            self.tmp / "png",
            ["image/jpeg", "image/png", "image/webp", "text/plain"],
            {"image/png": png_bytes, "image/jpeg": b"fakejpg", "image/webp": b"fakewebp"},
        )
        payload = clip2iphone.read_clipboard(str(wl_png))
        self.assertEqual(payload.kind, "image")
        self.assertEqual(payload.items[0].file_type, "image/png")
        self.assertTrue(payload.items[0].file_name.endswith(".png"))
        self.assertEqual(payload.items[0].data, png_bytes)

        wl_webp = _write_fake_wl_paste(
            self.tmp / "webp",
            ["image/webp"],
            {"image/webp": b"RIFFxxxxWEBP"},
        )
        payload_webp = clip2iphone.read_clipboard(str(wl_webp))
        self.assertEqual(payload_webp.items[0].file_type, "image/webp")
        self.assertTrue(payload_webp.items[0].file_name.endswith(".webp"))

    def test_small_text_has_preview_and_large_text_omits_preview(self) -> None:
        small_wl = _write_fake_wl_paste(
            self.tmp / "small",
            ["text/plain"],
            {"text/plain": b"hello world"},
        )
        small_payload = clip2iphone.read_clipboard(str(small_wl))
        self.assertEqual(small_payload.kind, "text")
        self.assertEqual(small_payload.items[0].preview, "hello world")
        self.assertEqual(small_payload.items[0].file_name, f"{small_payload.items[0].file_id}.txt")

        big_bytes = b"x" * (clip2iphone.MAX_INLINE_TEXT_BYTES + 1)
        big_wl = _write_fake_wl_paste(
            self.tmp / "big",
            ["UTF8_STRING"],
            {"UTF8_STRING": big_bytes},
        )
        big_payload = clip2iphone.read_clipboard(str(big_wl))
        self.assertEqual(big_payload.kind, "text")
        self.assertIsNone(big_payload.items[0].preview)
        self.assertTrue(big_payload.items[0].file_name.startswith("clipboard-"))
        self.assertTrue(big_payload.items[0].file_name.endswith(".txt"))

    def test_empty_clipboard_raises(self) -> None:
        wl_rc = _write_fake_wl_paste(self.tmp / "empty-rc", [], {}, list_rc=1)
        with self.assertRaises(clip2iphone.Clip2IphoneError) as ctx1:
            clip2iphone.read_clipboard(str(wl_rc))
        self.assertIn("Clipboard is empty", str(ctx1.exception))

        wl_zero = _write_fake_wl_paste(self.tmp / "empty-bytes", ["text/plain"], {"text/plain": b""})
        with self.assertRaises(clip2iphone.Clip2IphoneError) as ctx2:
            clip2iphone.read_clipboard(str(wl_zero))
        self.assertIn("Clipboard is empty", str(ctx2.exception))

    def test_unsupported_binary_mime_rejected(self) -> None:
        wl_bin = _write_fake_wl_paste(self.tmp / "avif", ["image/avif"], {"image/avif": b"\x00\x00\x00\x1cftypavif"})
        with self.assertRaises(clip2iphone.Clip2IphoneError) as ctx:
            clip2iphone.read_clipboard(str(wl_bin))
        self.assertIn("Unsupported clipboard type", str(ctx.exception))

    def test_unreadable_file_raises_user_error(self) -> None:
        secret = self.tmp / "unreadable.txt"
        secret.write_bytes(b"nope")
        secret.chmod(0o000)
        try:
            with self.assertRaises(clip2iphone.Clip2IphoneError):
                clip2iphone.build_files_payload([secret])
        finally:
            secret.chmod(0o600)


class ProtocolAndSecurityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="clip2iphone-sec-", dir=str(VAR_TMP)))
        self.client_pem, self.client_key, self.client_hash, _, _ = _generate_self_signed_cert(self.tmp, "client")
        self.server_pem, self.server_key, self.server_hash, self.server_cert_path, self.server_key_path = (
            _generate_self_signed_cert(self.tmp, "server")
        )
        self.identity = clip2iphone.LocalIdentity(
            alias="UnitSender",
            cert_pem=self.client_pem,
            key_pem=self.client_key,
            fingerprint=self.client_hash,
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_http_error_status_mapping_via_mock_server(self) -> None:
        expected_cases = {
            401: "PIN required",
            403: "rejected",
            409: "busy",
            422: "checksum",
        }
        status_box = {"code": 403}

        class StatusHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                if length:
                    self.rfile.read(length)
                self.send_response(status_box["code"])
                self.end_headers()

            def log_message(self, _fmt: str, *_args: object) -> None:
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), StatusHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            target = clip2iphone.PeerTarget("MockPeer", "127.0.0.1", port, None, protocol="http")
            payload = clip2iphone.build_text_payload(b"test status")
            notifier = clip2iphone.Notifier(enabled=False)
            for code, snippet in expected_cases.items():
                status_box["code"] = code
                with self.subTest(status=code):
                    with self.assertRaises(clip2iphone.TransferRejectedError) as ctx:
                        clip2iphone.prepare_and_upload(self.identity, target, payload, None, 5.0, notifier)
                    self.assertIn(snippet.lower(), str(ctx.exception).lower())
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_fingerprint_mismatch_aborts_before_sending_http_body(self) -> None:
        server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server_ctx.load_cert_chain(certfile=str(self.server_cert_path), keyfile=str(self.server_key_path))

        received_bytes = bytearray()
        accepted_event = threading.Event()

        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        listener.listen(2)

        def serve_one() -> None:
            listener.settimeout(5.0)
            try:
                raw_sock, _ = listener.accept()
            except OSError:
                return
            try:
                with server_ctx.wrap_socket(raw_sock, server_side=True) as tls_sock:
                    accepted_event.set()
                    tls_sock.settimeout(1.0)
                    try:
                        data = tls_sock.recv(4096)
                        if data:
                            received_bytes.extend(data)
                    except (OSError, ssl.SSLError):
                        pass
            finally:
                raw_sock.close()

        thread = threading.Thread(target=serve_one, daemon=True)
        thread.start()
        try:
            ssl_ctx = clip2iphone.build_ssl_context(self.identity)
            wrong_fp = ("0" if self.server_hash[0] != "0" else "F") + self.server_hash[1:]
            target = clip2iphone.PeerTarget("PinnedPeer", "127.0.0.1", port, wrong_fp, protocol="https")
            payload = clip2iphone.build_text_payload(b"TOP-SECRET-CLIPBOARD-BYTES")
            notifier = clip2iphone.Notifier(enabled=False)

            with self.assertRaises(clip2iphone.FingerprintMismatchError):
                clip2iphone.prepare_and_upload(self.identity, target, payload, ssl_ctx, 5.0, notifier)

            thread.join(timeout=3)
            self.assertTrue(accepted_event.is_set())
            self.assertEqual(bytes(received_bytes), b"")
        finally:
            listener.close()

    def test_unpinned_https_fails_closed_without_insecure(self) -> None:
        ssl_ctx = clip2iphone.build_ssl_context(self.identity)
        target = clip2iphone.PeerTarget("Unpinned", "127.0.0.1", _free_tcp_port(), None, protocol="https")
        with self.assertRaises(clip2iphone.Clip2IphoneError) as ctx:
            clip2iphone.open_verified_connection(target, ssl_ctx, timeout=1.0, allow_unpinned=False)
        self.assertIn("Refusing unpinned HTTPS", str(ctx.exception))

    def test_multicast_packet_matching_rejects_non_ascii_unpinned_and_http(self) -> None:
        pinned = clip2iphone.PeerTarget("John iPhone", "192.0.2.20", 53317, self.server_hash, protocol="https")
        bad_non_ascii = json.dumps({"fingerprint": "é" * 64, "port": 53317}).encode("utf-8")
        self.assertIsNone(clip2iphone._match_multicast_packet(bad_non_ascii, "192.0.2.99", self.identity, pinned))

        unpinned = clip2iphone.PeerTarget("John iPhone", "192.0.2.20", 53317, None, protocol="https")
        alias_only = json.dumps({"alias": "John iPhone", "port": 53317}).encode("utf-8")
        self.assertIsNone(clip2iphone._match_multicast_packet(alias_only, "192.0.2.99", self.identity, unpinned))

        plain_http = clip2iphone.PeerTarget("John iPhone", "192.0.2.20", 53317, self.server_hash, protocol="http")
        good_pkt = json.dumps({"fingerprint": self.server_hash, "port": 53319}).encode("utf-8")
        self.assertIsNone(clip2iphone._match_multicast_packet(good_pkt, "192.0.2.99", self.identity, plain_http))

        matched = clip2iphone._match_multicast_packet(good_pkt, "192.0.2.99", self.identity, pinned)
        self.assertIsNotNone(matched)
        assert matched is not None
        self.assertEqual(matched.host, "192.0.2.99")
        self.assertEqual(matched.port, 53319)
        self.assertEqual(matched.fingerprint, self.server_hash)

    def test_notifier_inserts_end_of_options_for_dash_prefixed_body(self) -> None:
        captured: list[list[str]] = []
        orig_run = clip2iphone.subprocess.run

        def fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
            captured.append(list(cmd))
            return subprocess.CompletedProcess(cmd, 0, stdout="42\n", stderr="")

        clip2iphone.subprocess.run = fake_run
        try:
            notifier = clip2iphone.Notifier(enabled=True)
            notifier.notify("Sent to John iPhone", "--leading-flag")
        finally:
            clip2iphone.subprocess.run = orig_run

        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0][-3:], ["--", "Sent to John iPhone", "--leading-flag"])

    def test_pid_superseding_terminates_waiting_instance_quietly(self) -> None:
        prefs_path = self.tmp / "prefs.json"
        prefs_path.write_text(
            json.dumps(
                {
                    "flutter.ls_alias": "SupTest",
                    "flutter.ls_security_context": json.dumps(
                        {
                            "certificate": self.client_pem,
                            "privateKey": self.client_key,
                            "certificateHash": self.client_hash,
                        }
                    ),
                    "flutter.ls_favorites": [],
                }
            ),
            encoding="utf-8",
        )
        runtime_dir = self.tmp / "runtime"
        runtime_dir.mkdir()
        pid_file = runtime_dir / "clip2iphone.pid"
        closed_port = _free_tcp_port()

        env = os.environ.copy()
        env["XDG_RUNTIME_DIR"] = str(runtime_dir)

        first = subprocess.Popen(
            [
                str(SCRIPT_PATH),
                "--prefs",
                str(prefs_path),
                "--to",
                "127.0.0.1",
                "--port",
                str(closed_port),
                "--insecure",
                "--wait",
                "15",
                "--no-notify",
                "--text",
                "first waiting run",
            ],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                if pid_file.exists() and pid_file.read_text(encoding="utf-8").strip() == str(first.pid):
                    break
                time.sleep(0.05)
            self.assertTrue(pid_file.exists(), "First instance did not write PID file")

            second = subprocess.run(
                [
                    str(SCRIPT_PATH),
                    "--prefs",
                    str(prefs_path),
                    "--to",
                    "127.0.0.1",
                    "--port",
                    str(closed_port),
                    "--insecure",
                    "--wait",
                    "0",
                    "--no-notify",
                    "--text",
                    "second replacing run",
                ],
                env=env,
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(second.returncode, 1)

            stdout1, stderr1 = first.communicate(timeout=5)
            self.assertEqual(first.returncode, 143)
            self.assertEqual(stdout1, "")
            self.assertEqual(stderr1, "")
            self.assertFalse(pid_file.exists())
        finally:
            if first.poll() is None:
                first.kill()
                first.wait(timeout=3)


@unittest.skipUnless(LOCALSEND_CLI.exists(), "localsend-cli binary not installed")
class LiveLocalSendCliIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.shared_tmp = Path(tempfile.mkdtemp(prefix="clip2iphone-e2e-shared-", dir=str(VAR_TMP)))
        cert_pem, key_pem, cert_hash, _, _ = _generate_self_signed_cert(cls.shared_tmp, "e2e-sender")
        cls.prefs_path = cls.shared_tmp / "shared_preferences.json"
        cls.prefs_path.write_text(
            json.dumps(
                {
                    "flutter.ls_alias": "E2ESender",
                    "flutter.ls_security_context": json.dumps(
                        {
                            "certificate": cert_pem,
                            "privateKey": key_pem,
                            "certificateHash": cert_hash,
                        }
                    ),
                    "flutter.ls_favorites": [],
                }
            ),
            encoding="utf-8",
        )

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.shared_tmp, ignore_errors=True)

    def _run_cli(self, extra_args: list[str], *, stdin_bytes: bytes | None = None, env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[bytes]:
        env = os.environ.copy()
        if env_extra:
            env.update(env_extra)
        return subprocess.run(
            [
                str(SCRIPT_PATH),
                "--prefs",
                str(self.prefs_path),
                "--no-notify",
                "--no-replace",
                *extra_args,
            ],
            input=stdin_bytes,
            env=env,
            capture_output=True,
            timeout=25,
        )

    def _receiver_fingerprint(self, port: int) -> str:
        identity, _ = clip2iphone.load_prefs(self.prefs_path)
        ssl_ctx = clip2iphone.build_ssl_context(identity)
        info = clip2iphone.probe_info(
            clip2iphone.PeerTarget("LocalReceiver", "127.0.0.1", port, None),
            ssl_ctx,
            timeout=3.0,
            allow_unpinned=True,
        )
        return str(info["fingerprint"])

    def test_e2e_small_text_message_via_204_default_pinned_favorite(self) -> None:
        port = _free_tcp_port()
        with _temp_var_dir("clip2iphone-e2e-text-") as td:
            receiver = LocalSendCliHarness(td, port)
            receiver.start()
            try:
                real_fp = self._receiver_fingerprint(port)
                fav_prefs = td / "fav_prefs.json"
                base = json.loads(self.prefs_path.read_text(encoding="utf-8"))
                base["flutter.ls_favorites"] = [
                    json.dumps(
                        {
                            "alias": "John iPhone",
                            "ip": "127.0.0.1",
                            "port": port,
                            "fingerprint": real_fp,
                        }
                    )
                ]
                fav_prefs.write_text(json.dumps(base), encoding="utf-8")

                res = subprocess.run(
                    [
                        str(SCRIPT_PATH),
                        "--prefs",
                        str(fav_prefs),
                        "--wait",
                        "5",
                        "--no-notify",
                        "--no-replace",
                        "--text",
                        "hello-localsend-e2e",
                    ],
                    capture_output=True,
                    timeout=25,
                )
                time.sleep(0.2)
                self.assertEqual(res.returncode, 0, res.stderr.decode(errors="replace"))
                self.assertIn("Sent to John iPhone", res.stdout.decode(errors="replace"))
                self.assertIn("hello-localsend-e2e", receiver.output)
                self.assertIn("Message received", receiver.output)
                self.assertEqual(list(receiver.dest.iterdir()), [])
            finally:
                receiver.stop()

    def test_e2e_large_text_over_64kib_uploads_exact_bytes(self) -> None:
        port = _free_tcp_port()
        large_text = ("LocalSend large text line 0123456789\n" * 2000).encode("utf-8")
        self.assertGreater(len(large_text), clip2iphone.MAX_INLINE_TEXT_BYTES)
        with _temp_var_dir("clip2iphone-e2e-bigtext-") as td:
            receiver = LocalSendCliHarness(td, port)
            receiver.start()
            try:
                real_fp = self._receiver_fingerprint(port)
                res = self._run_cli(
                    [
                        "--to",
                        "127.0.0.1",
                        "--port",
                        str(port),
                        "--fingerprint",
                        real_fp,
                        "--wait",
                        "5",
                        "--accept-timeout",
                        "15",
                        "--text",
                        "-",
                    ],
                    stdin_bytes=large_text,
                )
                self.assertEqual(res.returncode, 0, res.stderr.decode(errors="replace"))
                saved = list(receiver.dest.iterdir())
                self.assertEqual(len(saved), 1)
                self.assertTrue(saved[0].name.startswith("clipboard-"))
                self.assertTrue(saved[0].name.endswith(".txt"))
                self.assertEqual(saved[0].read_bytes(), large_text)
            finally:
                receiver.stop()

    def test_e2e_png_image_from_mocked_wl_paste(self) -> None:
        port = _free_tcp_port()
        png_bytes = _minimal_png_bytes()
        with _temp_var_dir("clip2iphone-e2e-png-") as td:
            fake_bin = td / "bin"
            fake_bin.mkdir()
            _write_fake_wl_paste(fake_bin, ["image/png"], {"image/png": png_bytes})

            receiver = LocalSendCliHarness(td, port)
            receiver.start()
            try:
                real_fp = self._receiver_fingerprint(port)
                res = self._run_cli(
                    [
                        "--to",
                        "127.0.0.1",
                        "--port",
                        str(port),
                        "--fingerprint",
                        real_fp,
                        "--wait",
                        "5",
                        "--accept-timeout",
                        "15",
                    ],
                    env_extra={"PATH": f"{fake_bin}:{os.environ.get('PATH', '')}"},
                )
                self.assertEqual(res.returncode, 0, res.stderr.decode(errors="replace"))
                saved = list(receiver.dest.iterdir())
                self.assertEqual(len(saved), 1)
                self.assertTrue(saved[0].name.endswith(".png"))
                self.assertEqual(saved[0].read_bytes(), png_bytes)
            finally:
                receiver.stop()

    def test_e2e_multiple_files_exact_bytes(self) -> None:
        port = _free_tcp_port()
        with _temp_var_dir("clip2iphone-e2e-files-") as td:
            file_a = td / "alpha.txt"
            file_b = td / "beta.bin"
            bytes_a = b"alpha contents\n" * 50
            bytes_b = bytes(range(256)) * 20
            file_a.write_bytes(bytes_a)
            file_b.write_bytes(bytes_b)

            receiver = LocalSendCliHarness(td, port)
            receiver.start()
            try:
                real_fp = self._receiver_fingerprint(port)
                res = self._run_cli(
                    [
                        "--to",
                        "127.0.0.1",
                        "--port",
                        str(port),
                        "--fingerprint",
                        real_fp,
                        "--wait",
                        "5",
                        "--accept-timeout",
                        "15",
                        "--file",
                        str(file_a),
                        "--file",
                        str(file_b),
                    ]
                )
                self.assertEqual(res.returncode, 0, res.stderr.decode(errors="replace"))
                saved_map = {p.name: p.read_bytes() for p in receiver.dest.iterdir()}
                self.assertEqual(saved_map, {"alpha.txt": bytes_a, "beta.bin": bytes_b})
            finally:
                receiver.stop()

    def test_e2e_wait_retry_succeeds_when_receiver_starts_later(self) -> None:
        port = _free_tcp_port()
        with _temp_var_dir("clip2iphone-e2e-wait-") as td:
            receiver = LocalSendCliHarness(td, port)
            proc = subprocess.Popen(
                [
                    str(SCRIPT_PATH),
                    "--prefs",
                    str(self.prefs_path),
                    "--to",
                    "127.0.0.1",
                    "--port",
                    str(port),
                    "--insecure",
                    "--wait",
                    "8",
                    "--accept-timeout",
                    "15",
                    "--no-notify",
                    "--no-replace",
                    "--text",
                    "delayed-arrival-ok",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                time.sleep(1.5)
                self.assertIsNone(proc.poll(), "clip2iphone exited before receiver started")
                receiver.start()
                stdout, stderr = proc.communicate(timeout=15)
                time.sleep(0.2)
                self.assertEqual(proc.returncode, 0, stderr)
                self.assertIn("Sent to 127.0.0.1", stdout)
                self.assertIn("delayed-arrival-ok", receiver.output)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=3)
                receiver.stop()

    def test_e2e_wrong_pinned_fingerprint_fails_immediately(self) -> None:
        port = _free_tcp_port()
        with _temp_var_dir("clip2iphone-e2e-pin-") as td:
            receiver = LocalSendCliHarness(td, port)
            receiver.start()
            try:
                wrong_fp = "A" * 64
                started = time.monotonic()
                res = self._run_cli(
                    [
                        "--to",
                        "127.0.0.1",
                        "--port",
                        str(port),
                        "--fingerprint",
                        wrong_fp,
                        "--wait",
                        "10",
                        "--text",
                        "must-not-be-sent",
                    ]
                )
                elapsed = time.monotonic() - started
                self.assertEqual(res.returncode, 1)
                self.assertLess(elapsed, 4.0, "Fingerprint mismatch should abort immediately without waiting")
                self.assertIn("fingerprint mismatch", res.stderr.decode(errors="replace").lower())
                self.assertNotIn("must-not-be-sent", receiver.output)
                self.assertEqual(list(receiver.dest.iterdir()), [])
            finally:
                receiver.stop()


if __name__ == "__main__":
    unittest.main()
