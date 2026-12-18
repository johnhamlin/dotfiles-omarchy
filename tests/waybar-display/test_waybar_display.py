#!/usr/bin/env python3
"""Isolated subprocess tests for waybar-display."""

from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import textwrap
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / 'private_dot_local' / 'bin' / 'executable_waybar-display'


def _write_stub(directory: Path, name: str, *parts: str) -> Path:
    path = directory / name
    body = '\n'.join(textwrap.dedent(part).lstrip('\n') for part in parts)
    path.write_text(f'#!{sys.executable}\n{body}', encoding='utf-8')
    path.chmod(0o755)
    return path


def _pid_is_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    stat_path = Path(f'/proc/{pid}/stat')
    try:
        fields = stat_path.read_text(encoding='utf-8').rsplit(')', 1)[1].split()
        return fields[0] != 'Z'
    except (OSError, IndexError):
        return False


class StubHarness:
    """Scratch XDG_RUNTIME_DIR and stub PATH for isolated subprocess runs."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.bin_dir = root / 'bin'
        self.runtime_dir = root / 'runtime'
        self.state_file = root / 'state.json'
        self.calls_file = root / 'calls.jsonl'
        self.bin_dir.mkdir(parents=True)
        self.runtime_dir.mkdir(parents=True, mode=0o700)
        self.spawned_procs: list[subprocess.Popen[bytes]] = []
        self.set_state(
            pid=None,
            gamma=100,
            temperature=6000,
            monitors=[{'name': 'DP-1', 'disabled': False}],
            fail_gamma_query=False,
            gamma_query_error='socket unreachable <bad>',
            gamma_query_format='int',
            fail_gamma_set=False,
            gamma_set_output='ok',
            fail_temperature_query=False,
            fail_monitors=False,
            ready_polls_before_ok=0,
            pkill_exit=0,
            off_exit=0,
            off_stderr='',
        )
        self._install_stubs()

    def set_state(self, **updates: object) -> None:
        state: dict[str, object] = {}
        if self.state_file.exists():
            state = json.loads(self.state_file.read_text(encoding='utf-8'))
        state.update(updates)
        self.state_file.write_text(json.dumps(state), encoding='utf-8')

    def get_state(self) -> dict[str, object]:
        return json.loads(self.state_file.read_text(encoding='utf-8'))

    def start_dummy_hyprsunset(self, gamma: int | float = 40, temperature: int = 6000) -> int:
        proc = subprocess.Popen(
            [sys.executable, '-c', 'import signal, time; signal.signal(signal.SIGTERM, lambda *_: exit(0)); time.sleep(60)'],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        self.spawned_procs.append(proc)
        self.set_state(pid=proc.pid, gamma=gamma, temperature=temperature)
        return proc.pid

    def cleanup(self) -> None:
        pids: set[int] = set()
        for proc in self.spawned_procs:
            pids.add(proc.pid)
        if self.state_file.exists():
            state = self.get_state()
            pid = state.get('pid')
            if isinstance(pid, int):
                pids.add(pid)
        for pid in pids:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        for proc in self.spawned_procs:
            try:
                proc.wait(timeout=2)
            except subprocess.SubprocessError:
                pass

    def calls(self) -> list[dict[str, object]]:
        if not self.calls_file.exists():
            return []
        return [
            json.loads(line)
            for line in self.calls_file.read_text(encoding='utf-8').splitlines()
            if line.strip()
        ]

    def clear_calls(self) -> None:
        if self.calls_file.exists():
            self.calls_file.unlink()

    def env(self) -> dict[str, str]:
        return {
            'PATH': f'{self.bin_dir}:{os.path.dirname(sys.executable)}:/usr/bin:/bin',
            'XDG_RUNTIME_DIR': str(self.runtime_dir),
            'HOME': str(self.root),
            'WAYBAR_DISPLAY_TEST_STATE': str(self.state_file),
            'WAYBAR_DISPLAY_TEST_CALLS': str(self.calls_file),
        }

    def run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(SCRIPT), *args],
            env=self.env(),
            capture_output=True,
            text=True,
            timeout=10,
        )

    @property
    def preset_file(self) -> Path:
        return self.runtime_dir / 'waybar-display' / 'dim-level'

    def _install_stubs(self) -> None:
        common = """
        import json, os, pathlib, subprocess, sys

        STATE_FILE = pathlib.Path(os.environ['WAYBAR_DISPLAY_TEST_STATE'])
        CALLS_FILE = pathlib.Path(os.environ['WAYBAR_DISPLAY_TEST_CALLS'])

        def record(name, argv):
            with CALLS_FILE.open('a', encoding='utf-8') as f:
                f.write(json.dumps({'cmd': name, 'argv': argv}) + '\\n')

        def load_state():
            return json.loads(STATE_FILE.read_text(encoding='utf-8'))

        def save_state(state):
            STATE_FILE.write_text(json.dumps(state), encoding='utf-8')

        def pid_alive(pid):
            if not isinstance(pid, int):
                return False
            try:
                os.kill(pid, 0)
            except OSError:
                return False
            try:
                fields = pathlib.Path(f'/proc/{pid}/stat').read_text(encoding='utf-8').rsplit(')', 1)[1].split()
                return fields[0] != 'Z'
            except (OSError, IndexError):
                return False
        """

        _write_stub(
            self.bin_dir,
            'pgrep',
            common,
            """
            record('pgrep', sys.argv[1:])
            state = load_state()
            if state.get('pgrep_exit') is not None:
                print('pgrep error', file=sys.stderr)
                sys.exit(int(state['pgrep_exit']))
            if sys.argv[1:] == ['-u', str(os.getuid()), '-x', 'hyprsunset']:
                pid = state.get('pid')
                if pid_alive(pid):
                    print(pid)
                    sys.exit(0)
                sys.exit(1)
            sys.exit(2)
            """,
        )

        _write_stub(
            self.bin_dir,
            'uwsm-app',
            common,
            """
            record('uwsm-app', sys.argv[1:])
            if sys.argv[1:] == ['--', 'hyprsunset']:
                state = load_state()
                if state.get('ignore_sigterm'):
                    body = 'import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)'
                else:
                    body = 'import signal, time; signal.signal(signal.SIGTERM, lambda *_: exit(0)); time.sleep(60)'
                proc = subprocess.Popen(
                    [sys.executable, '-c', body],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                state['pid'] = proc.pid
                state['gamma'] = 100
                save_state(state)
                sys.exit(0)
            sys.exit(1)
            """,
        )

        _write_stub(
            self.bin_dir,
            'hyprctl',
            common,
            """
            args = sys.argv[1:]
            record('hyprctl', args)
            state = load_state()

            if args == ['monitors', 'all', '-j']:
                if state.get('fail_monitors'):
                    print('monitor ipc failed', file=sys.stderr)
                    sys.exit(1)
                print(json.dumps(state.get('monitors', [])))
                sys.exit(0)

            if args == ['hyprsunset', 'gamma']:
                if not pid_alive(state.get('pid')):
                    print("Couldn't connect to hyprsunset", file=sys.stderr)
                    sys.exit(1)
                if state.get('never_ready'):
                    print('still starting', file=sys.stderr)
                    sys.exit(1)
                remaining = int(state.get('ready_polls_before_ok', 0))
                if remaining > 0:
                    state['ready_polls_before_ok'] = remaining - 1
                    save_state(state)
                    print('starting up', file=sys.stderr)
                    sys.exit(1)
                if state.get('fail_gamma_query'):
                    print(state.get('gamma_query_error', 'gamma query failed'), file=sys.stderr)
                    sys.exit(1)
                gamma = state.get('gamma', 100)
                if state.get('gamma_query_format') == 'float':
                    print(f'{float(gamma):.1f}')
                else:
                    print(gamma)
                sys.exit(0)

            if len(args) == 3 and args[:2] == ['hyprsunset', 'gamma']:
                if not pid_alive(state.get('pid')):
                    print("Couldn't connect to hyprsunset", file=sys.stderr)
                    sys.exit(1)
                if state.get('fail_gamma_set'):
                    print(state.get('gamma_set_output', 'broken'))
                    sys.exit(1 if state.get('gamma_set_output') == 'ok' else 0)
                state['gamma'] = int(args[2])
                save_state(state)
                print(state.get('gamma_set_output', 'ok'))
                sys.exit(0)

            if args == ['hyprsunset', 'temperature']:
                if not pid_alive(state.get('pid')):
                    print("Couldn't connect to hyprsunset", file=sys.stderr)
                    sys.exit(1)
                if state.get('fail_temperature_query'):
                    print('temp query failed', file=sys.stderr)
                    sys.exit(1)
                print(state.get('temperature', 6000))
                sys.exit(0)

            print(f'unexpected hyprctl args: {args}', file=sys.stderr)
            sys.exit(1)
            """,
        )

        _write_stub(
            self.bin_dir,
            'pkill',
            common,
            """
            record('pkill', sys.argv[1:])
            state = load_state()
            sys.exit(int(state.get('pkill_exit', 0)))
            """,
        )

        _write_stub(
            self.bin_dir,
            'omarchy-brightness-display',
            common,
            """
            record('omarchy-brightness-display', sys.argv[1:])
            state = load_state()
            stderr = state.get('off_stderr', '')
            if stderr:
                print(stderr, file=sys.stderr)
            sys.exit(int(state.get('off_exit', 0)))
            """,
        )

        _write_stub(
            self.bin_dir,
            'notify-send',
            common,
            """
            record('notify-send', sys.argv[1:])
            sys.exit(0)
            """,
        )


class WaybarDisplayTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(prefix='waybar-display-test-')
        self.addCleanup(self._tmpdir.cleanup)
        self.harness = StubHarness(Path(self._tmpdir.name))
        self.addCleanup(self.harness.cleanup)

    def assertNoIdentityCall(self) -> None:
        for call in self.harness.calls():
            if call['cmd'] == 'hyprctl':
                self.assertNotIn('identity', call['argv'])

    def test_status_full_when_hyprsunset_stopped(self) -> None:
        for args in ((), ('status',)):
            result = self.harness.run(*args)
            self.assertEqual(result.returncode, 0, result.stderr)
            lines = result.stdout.splitlines()
            self.assertEqual(len(lines), 1)
            payload = json.loads(lines[0])
            self.assertEqual(payload['text'], '\U000f00e0')
            self.assertEqual(payload['class'], 'full')
            self.assertEqual(
                payload['tooltip'],
                '\n'.join([
                    'Display brightness: 100%',
                    '',
                    'Left click: dim to 40%',
                    'Scroll: adjust brightness (10%-100%)',
                    'Right click: turn displays off (move mouse or press key to wake)',
                ]),
            )
        self.assertNoIdentityCall()

    def test_status_dimmed_float_gamma_playstation_and_nightlight(self) -> None:
        self.harness.start_dummy_hyprsunset(gamma=40, temperature=4000)
        self.harness.set_state(
            gamma_query_format='float',
            monitors=[
                {'name': 'DP-1', 'disabled': True},
                {'name': 'DP-2', 'disabled': False},
            ],
        )
        result = self.harness.run('status')
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload['text'], '\U000f00df 40%')
        self.assertEqual(payload['class'], 'dimmed')
        self.assertEqual(
            payload['tooltip'],
            '\n'.join([
                'Display brightness: 40%',
                'PlayStation mode active (side monitors)',
                'Nightlight: 4000K',
                '',
                'Left click: restore 100%',
                'Scroll: adjust brightness (10%-100%)',
                'Right click: turn displays off (move mouse or press key to wake)',
            ]),
        )
        self.assertNoIdentityCall()

    def test_status_monitor_query_failure_falls_back_gracefully(self) -> None:
        self.harness.set_state(fail_monitors=True)
        result = self.harness.run('status')
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload['class'], 'full')
        self.assertNotIn('PlayStation mode', payload['tooltip'])

    def test_status_error_when_gamma_query_fails_while_running(self) -> None:
        self.harness.start_dummy_hyprsunset(gamma=40, temperature=6000)
        self.harness.set_state(fail_gamma_query=True, gamma_query_error='boom <ipc> & broken')
        result = self.harness.run('status')
        self.assertEqual(result.returncode, 0)
        payload = json.loads(result.stdout)
        self.assertEqual(payload['text'], '\U000f0026')
        self.assertEqual(payload['class'], 'error')
        self.assertIn('boom &lt;ipc&gt; &amp; broken', payload['tooltip'])

    def test_toggle_dim_starts_dims_and_stops_when_nightlight_off(self) -> None:
        self.harness.set_state(ready_polls_before_ok=2)
        first = self.harness.run('toggle-dim')
        self.assertEqual(first.returncode, 0, first.stderr)
        state = self.harness.get_state()
        pid = state['pid']
        self.assertIsInstance(pid, int)
        self.assertTrue(_pid_is_alive(pid))
        self.assertEqual(state['gamma'], 40)
        self.assertEqual(self.harness.preset_file.read_text(encoding='utf-8').strip(), '40')

        calls = self.harness.calls()
        self.assertIn({'cmd': 'uwsm-app', 'argv': ['--', 'hyprsunset']}, calls)
        self.assertIn({'cmd': 'hyprctl', 'argv': ['hyprsunset', 'gamma', '40']}, calls)
        self.assertIn({'cmd': 'pkill', 'argv': ['-RTMIN+11', '-x', 'waybar']}, calls)

        self.harness.clear_calls()
        second = self.harness.run('toggle-dim')
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertFalse(_pid_is_alive(pid))
        self.assertEqual(self.harness.get_state()['gamma'], 100)
        calls = self.harness.calls()
        self.assertIn({'cmd': 'hyprctl', 'argv': ['hyprsunset', 'gamma', '100']}, calls)
        self.assertIn({'cmd': 'hyprctl', 'argv': ['hyprsunset', 'temperature']}, calls)
        self.assertIn({'cmd': 'pkill', 'argv': ['-RTMIN+11', '-x', 'waybar']}, calls)
        self.assertNoIdentityCall()

    def test_toggle_dim_keeps_hyprsunset_alive_when_nightlight_active(self) -> None:
        pid = self.harness.start_dummy_hyprsunset(gamma=50, temperature=4000)
        result = self.harness.run('toggle-dim')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(_pid_is_alive(pid))
        self.assertEqual(self.harness.get_state()['gamma'], 100)
        self.assertNoIdentityCall()

    def test_toggle_dim_keeps_hyprsunset_alive_when_temperature_query_fails(self) -> None:
        pid = self.harness.start_dummy_hyprsunset(gamma=50, temperature=6000)
        self.harness.set_state(fail_temperature_query=True)
        result = self.harness.run('toggle-dim')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(_pid_is_alive(pid))
        self.assertEqual(self.harness.get_state()['gamma'], 100)

    def test_down_up_set_clamping_and_preset_persistence(self) -> None:
        res = self.harness.run('down')
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.harness.get_state()['gamma'], 90)
        self.assertEqual(self.harness.preset_file.read_text(encoding='utf-8').strip(), '90')

        res = self.harness.run('down', '30')
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.harness.get_state()['gamma'], 60)
        self.assertEqual(self.harness.preset_file.read_text(encoding='utf-8').strip(), '60')

        # Toggle to 100%, then back to the saved 60% preset.
        res = self.harness.run('toggle-dim')
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.harness.get_state()['gamma'], 100)
        self.assertFalse(_pid_is_alive(self.harness.get_state()['pid']))

        res = self.harness.run('toggle-dim')
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.harness.get_state()['gamma'], 60)

        # Clamp at lower bound 10%.
        res = self.harness.run('down', '90')
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.harness.get_state()['gamma'], 10)
        self.assertEqual(self.harness.preset_file.read_text(encoding='utf-8').strip(), '10')

        # Step up with custom step, then clamp at 100%.
        res = self.harness.run('up', '25')
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.harness.get_state()['gamma'], 35)

        pid = self.harness.get_state()['pid']
        res = self.harness.run('up', '90')
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.harness.get_state()['gamma'], 100)
        self.assertFalse(_pid_is_alive(pid))

        # Direct set command updates preset and gamma.
        res = self.harness.run('set', '55')
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.harness.get_state()['gamma'], 55)
        self.assertEqual(self.harness.preset_file.read_text(encoding='utf-8').strip(), '55')

        res = self.harness.run('set', '100')
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.harness.get_state()['gamma'], 100)
        self.assertEqual(self.harness.preset_file.read_text(encoding='utf-8').strip(), '55')
        # Up at 100% while stopped is a no-op that does not start hyprsunset.
        self.harness.clear_calls()
        res = self.harness.run('up')
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertNotIn({'cmd': 'uwsm-app', 'argv': ['--', 'hyprsunset']}, self.harness.calls())
        self.assertNoIdentityCall()

    def test_corrupt_or_out_of_range_dim_level_falls_back_to_default(self) -> None:
        self.harness.preset_file.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        for bad_value in ('not-a-number\n', '5\n', '95\n', '100\n', ''):
            with self.subTest(bad_value=bad_value):
                self.harness.preset_file.write_text(bad_value, encoding='utf-8')
                status = self.harness.run('status')
                self.assertEqual(status.returncode, 0, status.stderr)
                payload = json.loads(status.stdout)
                self.assertIn('Left click: dim to 40%', payload['tooltip'])

        self.harness.preset_file.write_text('garbage\n', encoding='utf-8')
        res = self.harness.run('toggle-dim')
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.harness.get_state()['gamma'], 40)

    def test_off_calls_dpms_without_touching_hyprsunset_or_preset(self) -> None:
        self.harness.preset_file.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.harness.preset_file.write_text('55\n', encoding='utf-8')
        res = self.harness.run('off', '--delay', '0')
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(
            self.harness.calls(),
            [{'cmd': 'omarchy-brightness-display', 'argv': ['off']}],
        )
        self.assertEqual(self.harness.preset_file.read_text(encoding='utf-8'), '55\n')

    def test_off_failure_notifies_critically_and_exits_nonzero(self) -> None:
        # Harmless stderr on exit 0 must not trigger a false failure.
        self.harness.set_state(off_exit=0, off_stderr='bash: warning: locale')
        ok = self.harness.run('off', '--delay', '0')
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual([c for c in self.harness.calls() if c['cmd'] == 'notify-send'], [])

        self.harness.clear_calls()
        self.harness.set_state(off_exit=1, off_stderr='dpms failed')
        res = self.harness.run('off', '--delay', '0')
        self.assertEqual(res.returncode, 1)
        notify_calls = [c for c in self.harness.calls() if c['cmd'] == 'notify-send']
        self.assertEqual(len(notify_calls), 1)
        self.assertEqual(notify_calls[0]['argv'][:3], ['-u', 'critical', 'Display control'])
        self.assertIn('dpms failed', notify_calls[0]['argv'][3])

    def test_mutating_failure_notifies_and_ignores_missing_waybar_on_success(self) -> None:
        self.harness.set_state(pkill_exit=1)
        ok = self.harness.run('set', '45')
        self.assertEqual(ok.returncode, 0, ok.stderr)

        # Reject non-exact replies such as 'not ok' and fail cleanly.
        self.harness.clear_calls()
        self.harness.set_state(fail_gamma_set=True, gamma_set_output='not ok')
        fail = self.harness.run('set', '30')
        self.assertEqual(fail.returncode, 1)
        self.assertEqual(self.harness.preset_file.read_text(encoding='utf-8').strip(), '45')
        notify_calls = [c for c in self.harness.calls() if c['cmd'] == 'notify-send']
        self.assertEqual(len(notify_calls), 1)
        self.assertEqual(notify_calls[0]['argv'][:3], ['-u', 'critical', 'Display control'])

        # pkill error (exit >= 2) fails and notifies.
        self.harness.clear_calls()
        self.harness.set_state(fail_gamma_set=False, gamma_set_output='ok', pkill_exit=2)
        pkill_fail = self.harness.run('set', '50')
        self.assertEqual(pkill_fail.returncode, 1)
        notify_calls = [c for c in self.harness.calls() if c['cmd'] == 'notify-send']
        self.assertEqual(len(notify_calls), 1)
        self.assertIn('waybar', notify_calls[0]['argv'][3])

        # pgrep error (exit >= 2) fails and notifies.
        self.harness.clear_calls()
        self.harness.set_state(pkill_exit=0, pgrep_exit=2)
        pgrep_fail = self.harness.run('toggle-dim')
        self.assertEqual(pgrep_fail.returncode, 1)
        notify_calls = [c for c in self.harness.calls() if c['cmd'] == 'notify-send']
        self.assertEqual(len(notify_calls), 1)
        self.assertIn('hyprsunset', notify_calls[0]['argv'][3])

    def test_startup_timeout_notifies_and_fails(self) -> None:
        self.harness.set_state(never_ready=True)
        start_fail = self.harness.run('set', '45')
        self.assertEqual(start_fail.returncode, 1)
        self.assertFalse(self.harness.preset_file.exists())
        notify_calls = [c for c in self.harness.calls() if c['cmd'] == 'notify-send']
        self.assertEqual(len(notify_calls), 1)
        self.assertIn('ready', notify_calls[0]['argv'][3])

    def test_shutdown_timeout_notifies_and_fails(self) -> None:
        self.harness.set_state(ignore_sigterm=True)
        dimmed = self.harness.run('set', '45')
        self.assertEqual(dimmed.returncode, 0, dimmed.stderr)
        self.harness.clear_calls()
        stop_fail = self.harness.run('set', '100')
        self.assertEqual(stop_fail.returncode, 1)
        notify_calls = [c for c in self.harness.calls() if c['cmd'] == 'notify-send']
        self.assertEqual(len(notify_calls), 1)
        self.assertIn('stop', notify_calls[0]['argv'][3])

    def test_invalid_cli_args_exit_2_without_side_effects(self) -> None:
        invalid_cases = [
            ('set', '0'),
            ('set', '101'),
            ('set', 'abc'),
            ('set',),
            ('up', '0'),
            ('up', '-5'),
            ('up', '91'),
            ('down', '0'),
            ('off', '--delay', '-1'),
            ('off', '--delay', '10.1'),
            ('off', '--delay', 'nan'),
            ('off', '--delay', 'inf'),
            ('unknown-command',),
            ('status', 'extra'),
        ]
        for args in invalid_cases:
            with self.subTest(args=args):
                self.harness.clear_calls()
                res = self.harness.run(*args)
                self.assertEqual(res.returncode, 2)
                self.assertEqual(self.harness.calls(), [])
                self.assertFalse((self.harness.runtime_dir / 'waybar-display').exists())


if __name__ == '__main__':
    unittest.main()
