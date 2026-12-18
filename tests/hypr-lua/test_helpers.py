"""Hyprland 0.57 helper ports: behavior against the Lua fake compositor.

Every helper runs from a scratch HOME with a stub PATH: the fake hyprctl, and
recording stubs for notify-send, sudo, pkill and every other side effect. No
test talks to a compositor, a display, a seat or a real service.

Set HYPR_REQUEST_LOG to collect every Lua payload for the real-engine replay.
"""
import hashlib, json, os, pathlib, re, signal, subprocess, tempfile, time, unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
BIN = ROOT / 'private_dot_local/bin'
LIB = ROOT / 'private_dot_local/lib'
TOGGLES = ROOT / 'dot_config/hypr/omarchy-3/toggles'
FAKE = ROOT / 'tests/hypr-lua/fake_hyprctl.py'
EVAL = ROOT / 'tests/hypr-lua/fake_eval.lua'
PIN = 'f4378f0de5b44d331ee943746a97872b718a6c18'
OMARCHY = pathlib.Path.home() / '.local/share/omarchy'
HOSTILE = 'x"); os.execute("touch PWNED") --/--batch;\\]]'

STUBS = {
    # name: shell body; every stub records its argv first.
    'notify-send': '', 'omarchy-swayosd-client': '', 'powerprofilesctl': '', 'walker': '',
    'wl-copy': 'cat >/dev/null', 'wtype': '', 'setsid': '', 'uwsm-app': '',
    'sudo': 'exit 99',
    'openrgb': '[[ ${FAIL_OPENRGB:-0} == 1 ]] && exit 1; exit 0',
    'systemctl': (
        'if [[ ${1:-} == --user && ${2:-} == stop && $# -eq 3 && $3 == openrgb-effects@*.service ]]; then '
        'rm -f "${FAKE_STATE}.openrgb-effect"; exit 0; '
        'elif [[ ${1:-} == --user && ${2:-} == start && $# -eq 3 && $3 == openrgb-effects@*.service ]]; then '
        '[[ ${FAIL_OPENRGB_SERVICE:-0} == 1 ]] && exit 1; '
        's=${3#openrgb-effects@}; printf "%s\\n" "${s%.service}" > "${FAKE_STATE}.openrgb-effect"; exit 0; '
        'elif [[ ${1:-} == --user && ${2:-} == list-units && ${3:-} == --type=service && ${4:-} == --state=active && ${5:-} == --plain && ${6:-} == --no-legend && $# -eq 7 && $7 == openrgb-effects@*.service ]]; then '
        'if [[ -n ${OPENRGB_ACTIVE_EFFECT+set} ]]; then active=$OPENRGB_ACTIVE_EFFECT; '
        'elif [[ -r ${FAKE_STATE}.openrgb-effect ]]; then IFS= read -r active < "${FAKE_STATE}.openrgb-effect" || true; '
        'else active=; fi; '
        '[[ -n $active ]] && printf "openrgb-effects@%s.service loaded active running\\n" "$active"; exit 0; '
        'fi; exit 99'
    ),
    'pkill': '', 'tte': 'sleep 0.2',
    'pgrep': 'case "$*" in *org.omarchy.screensaver*) exit 1;; esac; exit 0',
    'tty': 'echo /dev/pts/99', 'xdg-terminal-exec': 'echo kitty.desktop',
    'omarchy-toggle-enabled': 'exit 1', 'omarchy-hyprland-monitor-focused': 'echo DP-2',
    'omarchy-hw-touchpad': 'printf "%s\\n" "$HW_DEVICE"', 'omarchy-hw-touchscreen': 'printf "%s\\n" "$HW_DEVICE"',
    'omarchy-hw-external-monitors': 'exit ${EXTERNAL_RC:-0}',
    'alacritty': 'for a; do f=$a; done; printf "typed text" > "$f"',
}


def ws(i):
    return {'address': str(i), 'id': i, 'type': 'normal', 'name': str(i)}


def desktop(**extra):
    s = {
        'monitors': [{'name': f'DP-{i}', 'focused': i == 2, 'width': 3840, 'height': 2160, 'refreshRate': 60.0,
                      'scale': 1.5, 'colorManagementPreset': 'srgb',
                      'activeWorkspace': ws((i - 1) * 3 + 1),
                      'specialWorkspace': {'address': '', 'type': '', 'name': ''}} for i in (1, 2, 3)],
        'workspaces': [{**ws(i), 'monitor': f'DP-{(i - 1) // 3 + 1}', 'windows': 0, 'ispersistent': True}
                       for i in range(1, 10)],
        'clients': [{'address': '0xabc', 'class': 'kitty', 'title': 'shell', 'workspace': ws(4)},
                    {'address': '0xdef', 'class': 'Slack', 'title': 'Slack', 'workspace': ws(5)}],
        'activewindow': {'address': '0xabc', 'class': 'kitty', 'pinned': False},
        'binds': [], 'calls': [], 'visible_history': [],
    }
    s.update(extra)
    return s


class Helpers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = pathlib.Path(tmp.name)
        self.home = self.base / 'home'
        self.bin = self.base / 'stubs'
        self.local = self.home / '.local'
        self.log = self.base / 'stub.log'
        for d in (self.bin, self.local / 'bin', self.home / '.config/hypr/omarchy-3', self.base / 'run'):
            d.mkdir(parents=True)
        (self.base / 'run').chmod(0o700)
        (self.local / 'lib').symlink_to(LIB)
        (self.home / '.config/hypr/omarchy-3/toggles').symlink_to(TOGGLES)
        for f in BIN.glob('executable_*'):  # as chezmoi deploys them: copies, mode 0755
            target = self.local / 'bin' / f.name.removeprefix('executable_')
            target.write_bytes(f.read_bytes())
            target.chmod(0o755)
        (self.bin / 'hyprctl').write_text('#!/bin/sh\nexec python3 %s "$@"\n' % FAKE)
        for name, body in STUBS.items():
            (self.bin / name).write_text('#!/bin/bash\nprintf "%%s\\0" %s "$@" >> "$STUB_LOG"; printf "\\n" >> "$STUB_LOG"\n%s\n' % (name, body))
        for f in self.bin.iterdir():
            f.chmod(0o755)
        self.omarchy = self.base / 'omarchy'
        (self.omarchy / 'bin').mkdir(parents=True)
        (self.omarchy / 'bin/omarchy-brightness-display').write_text('#!/bin/bash\nprintf "%s\\0" original "$@" >> "$STUB_LOG"; printf "\\n" >> "$STUB_LOG"\n')
        (self.omarchy / 'bin/omarchy-brightness-display').chmod(0o755)
        self.state = self.base / 'desktop.json'
        self.state.write_text(json.dumps(desktop()))
        self.env = {'HOME': str(self.home), 'XDG_RUNTIME_DIR': str(self.base / 'run'),
                    'PATH': f'{self.local}/bin:{self.bin}:/usr/bin', 'FAKE_STATE': str(self.state),
                    'STUB_LOG': str(self.log), 'OMARCHY_PATH': str(self.omarchy), 'LANG': 'C.UTF-8',
                    'HYPRLAND_INSTANCE_SIGNATURE': 'test-instance'}
        self.addCleanup(self.log_requests)

    def log_requests(self):
        log = os.environ.get('HYPR_REQUEST_LOG')
        if log and self.state.exists():
            with open(log, 'a') as f:
                for r in self.desktop().get('requests', []):
                    if r and r[0] in ('dispatch', 'eval'):
                        f.write(json.dumps({'source': self.id(), 'request': r}) + '\n')
        for p in (self.home / '.local/state/omarchy/toggles/hypr').glob('*.lua'):
            if log:
                with open(log, 'a') as f:
                    f.write(json.dumps({'source': self.id(), 'state_file': p.read_text()}) + '\n')

    def record_state(self, path):
        """Queue a generated state file for the real-engine replay."""
        log = os.environ.get('HYPR_REQUEST_LOG')
        if log:
            with open(log, 'a') as f:
                f.write(json.dumps({'source': self.id(), 'state_file': path.read_text()}) + '\n')

    def run_helper(self, name, *args, ok=True, stdin=subprocess.DEVNULL, **env):
        p = subprocess.run([str(self.local / 'bin' / name), *args], env={**self.env, **env}, capture_output=True,
                           text=True, timeout=30, stdin=stdin, cwd=self.base)
        self.assertEqual(p.returncode == 0, ok, f'{name} {args}: rc={p.returncode}\n{p.stdout}{p.stderr}')
        return p

    def desktop(self):
        return json.loads(self.state.read_text())

    def set_desktop(self, **changes):
        s = self.desktop()
        s.update(changes)
        self.state.write_text(json.dumps(s))

    def requests(self, kind=None):
        return [r for r in self.desktop().get('requests', []) if kind is None or r[0] == kind]

    def lua(self):
        return [r for r in self.requests() if r[0] in ('dispatch', 'eval')]

    def payloads(self):
        return [r[1] for r in self.requests() if r[0] in ('dispatch', 'eval')]

    def actions(self, kind, payload):
        p = subprocess.run(['lua', str(EVAL), kind, payload], capture_output=True, text=True, check=True)
        return json.loads(p.stdout)

    def stub_calls(self, name=None):
        if not self.log.exists():
            return []
        # Each stub record is NAME\0ARG\0...\0 followed by a newline.
        calls = [rec.split('\0') for rec in self.log.read_text().split('\0\n') if rec]
        return [c[1:] for c in calls if name is None or c[0] == name]

    def assert_no_legacy(self):
        for r in self.requests():
            self.assertNotIn(r[0], ('keyword', '--batch', 'setprop'))
            if r[0] == 'dispatch':
                self.assertTrue(r[1].startswith('hl.dsp.'), r)

    def shell_words(self, cmd):
        """Split an exec_cmd string the way sh would, without executing it."""
        p = subprocess.run(['bash', '-c', 'eval "set -- $1"; printf "%s\\0" "$@"', '_', cmd], capture_output=True, text=True, check=True)
        return p.stdout.split('\0')[:-1]

    # --- local helpers -------------------------------------------------------

    def test_hdr_mode_on_off_on_restores_sdr_explicitly(self):
        self.run_helper('hdr-mode')
        self.run_helper('hdr-mode')
        self.run_helper('hdr-mode')
        evals = [self.actions('eval', p)[0]['args'] for p in self.payloads()]
        geometry = {'output': 'DP-1', 'mode': '3840x2160@240.02', 'position': '1440x511', 'scale': 1.5}
        self.assertEqual(evals, [{**geometry, 'cm': 'hdr', 'bitdepth': 10}, {**geometry, 'cm': 'srgb', 'bitdepth': 8},
                                 {**geometry, 'cm': 'hdr', 'bitdepth': 10}])
        self.assertEqual(self.desktop()['monitor_rules']['DP-1']['cm'], 'hdr')
        self.assert_no_legacy()

    def test_hdr_mode_failure_is_reported(self):
        self.run_helper('hdr-mode', ok=False, FAIL_EVAL='1')
        self.assertEqual(self.stub_calls('notify-send'), [])

    def test_gaming_mode_on_off_on_and_full_reload(self):
        lock = self.base / 'run/gaming-mode.lck'
        self.run_helper('gaming-mode')
        self.assertTrue(lock.exists())
        acts = self.actions('eval', self.payloads()[0])
        self.assertEqual([a['kind'] for a in acts], ['monitor', 'monitor', 'monitor', 'config'])
        self.assertEqual(acts[0]['args'], {'output': 'DP-2', 'disabled': True})
        self.assertEqual(acts[1]['args'], {'output': 'DP-3', 'disabled': True})
        self.assertEqual(acts[2]['args'], {'output': 'DP-1', 'mode': '3840x2160@240.02', 'position': '1440x511', 'scale': 1.5, 'cm': 'hdr', 'bitdepth': 10})
        self.assertEqual(acts[3]['args'], {'cursor': {'no_hardware_cursors': False}, 'animations': {'enabled': False},
                                           'decoration': {'blur': {'enabled': False}, 'shadow': {'enabled': False}}})
        self.assertIn(['set', 'performance'], self.stub_calls('powerprofilesctl'))
        self.run_helper('hdr-mode')  # composable: hdr off while gaming
        self.run_helper('gaming-mode')
        self.assertFalse(lock.exists())
        self.assertIn(['reload'], self.requests())
        d = self.desktop()
        self.assertEqual((d['monitor_rules'], d['options']), ({}, {}))  # every runtime change reset
        self.run_helper('gaming-mode')
        self.assertTrue(lock.exists())
        self.assert_no_legacy()

    def test_gaming_mode_failures_keep_a_recoverable_state(self):
        lock = self.base / 'run/gaming-mode.lck'
        self.run_helper('gaming-mode', ok=False, FAIL_EVAL='1')
        self.assertTrue(lock.exists())  # next toggle runs the full reload
        self.assertTrue(any('-u' in c and 'critical' in c for c in self.stub_calls('notify-send')))
        self.run_helper('gaming-mode', ok=False, FAIL_RELOAD='1')
        self.assertTrue(lock.exists())
        self.run_helper('gaming-mode', ok=False, CONFIG_ERRORS='bad theme')
        self.assertFalse(lock.exists())  # reload happened; errors still surfaced

    def playstation_desktop(self):
        """The real layout: DP-3 portrait, DP-1 landscape, DP-2 portrait, left to right."""
        geometry = {'DP-1': (1440, 511, 0, 3840, 2160, 1.5), 'DP-2': (4000, 0, 3, 3840, 2160, 1.5),
                    'DP-3': (0, 0, 1, 2560, 1440, 1.0)}
        monitors = self.desktop()['monitors']
        for m in monitors:
            m['x'], m['y'], m['transform'], m['width'], m['height'], m['scale'] = geometry[m['name']]
        self.set_desktop(monitors=monitors)
        layout = self.home / '.config/hypr/monitors.lua'
        layout.write_text('-- Generated by nwg-displays.\n' + ''.join(
            'hl.monitor({ output = "%s", position = "%dx%d", scale = %s, transform = %d })\n' % (n, g[0], g[1], g[5], g[2])
            for n, g in geometry.items()))

    def openrgb_defaults(self):
        cfg = self.home / '.config/OpenRGB-defaults'
        (cfg / 'profiles').mkdir(parents=True, exist_ok=True)
        (cfg / 'Configuration.json').write_text('{}\n')
        (cfg / 'EffectsLaunch.json').write_text(json.dumps({'ProfileManager': {'open_profile': {'name': ''}}}) + '\n')

    def test_playstation_mode_closes_the_gap_and_restores_the_layout(self):
        self.playstation_desktop()
        run = self.base / 'run'
        self.run_helper('playstation-mode')
        on = self.actions('eval', self.payloads()[0])
        # Only DP-2 sits right of DP-1 (2560 logical px wide); DP-3 keeps its place.
        self.assertEqual([a['args'] for a in on], [{'output': 'DP-1', 'disabled': True},
                                                    {'output': 'DP-2', 'position': '1440x0'}])
        self.assertEqual((run / 'openrgb-scene.current').read_text().strip(), 'off')
        self.assertEqual((run / 'playstation-mode.rgb').read_text().strip(), 'cyan')
        self.run_helper('hdr-mode')  # must not wake DP-1
        self.assertTrue(self.desktop()['monitor_rules']['DP-1']['disabled'])
        self.run_helper('playstation-mode')
        rules = self.desktop()['monitor_rules']
        self.assertEqual((rules['DP-1']['disabled'], rules['DP-1']['position'], rules['DP-2']['position'],
                          rules['DP-3']['position']), (False, '1440x511', '4000x0', '0x0'))
        self.assertEqual(self.actions('eval', self.payloads()[-1])[-1]['args'], {'output': 'DP-1', 'disabled': False})
        self.assertEqual((run / 'openrgb-scene.current').read_text().strip(), 'cyan')
        self.assertFalse((run / 'playstation-mode.rgb').exists())
        self.run_helper('playstation-mode')  # toggles again from live state, no monitor lock file
        self.assertTrue(self.desktop()['monitor_rules']['DP-1']['disabled'])
        self.assertEqual([c[-1] for c in self.stub_calls('openrgb')], ['Lights Off', 'Cyan Violet', 'Lights Off'])
        self.assertEqual({p.name for p in run.iterdir()},
                         {'openrgb-scene.lock', 'openrgb-scene.current', 'playstation-mode.lock', 'playstation-mode.rgb'})
        self.assert_no_legacy()

    def test_playstation_mode_rgb_default_and_static_scenes(self):
        self.playstation_desktop()
        run = self.base / 'run'
        self.run_helper('playstation-mode')
        self.assertEqual(self.stub_calls('notify-send')[-1],
                         ['PlayStation mode ON', 'DP-1 off; turning case RGB off; switch its input to the console'])
        self.assertEqual((run / 'playstation-mode.rgb').read_text().strip(), 'cyan')
        self.run_helper('playstation-mode')
        self.assertEqual(self.stub_calls('notify-send')[-1],
                         ['PlayStation mode OFF', 'DP-1 back; restoring case RGB (cyan); switch its input to DisplayPort'])
        self.assertFalse((run / 'playstation-mode.rgb').exists())

        self.run_helper('rgb-scene', 'amber')
        self.assertEqual((run / 'openrgb-scene.current').read_text().strip(), 'amber')
        self.run_helper('playstation-mode')
        self.assertEqual((run / 'playstation-mode.rgb').read_text().strip(), 'amber')
        self.assertEqual((run / 'openrgb-scene.current').read_text().strip(), 'off')
        self.run_helper('playstation-mode')
        self.assertEqual(self.stub_calls('notify-send')[-1],
                         ['PlayStation mode OFF', 'DP-1 back; restoring case RGB (amber); switch its input to DisplayPort'])
        self.assertEqual((run / 'openrgb-scene.current').read_text().strip(), 'amber')
        self.assertEqual([c[-1] for c in self.stub_calls('openrgb')],
                         ['Lights Off', 'Cyan Violet', 'Warm Amber', 'Lights Off', 'Warm Amber'])

    def test_playstation_mode_rgb_animated_prism(self):
        self.playstation_desktop()
        self.openrgb_defaults()
        run = self.base / 'run'
        (run / 'openrgb-scene.current').write_text('amber\n')  # systemd unit takes precedence
        self.run_helper('playstation-mode', OPENRGB_ACTIVE_EFFECT='prism')
        self.assertEqual((run / 'playstation-mode.rgb').read_text().strip(), 'prism')
        self.assertEqual((run / 'openrgb-scene.current').read_text().strip(), 'off')
        self.assertEqual([c[-1] for c in self.stub_calls('openrgb')], ['Lights Off'])

        self.run_helper('playstation-mode')
        self.assertEqual(self.stub_calls('notify-send')[-1],
                         ['PlayStation mode OFF', 'DP-1 back; restoring case RGB (prism); switch its input to DisplayPort'])
        self.assertIn(['--user', 'start', 'openrgb-effects@prism.service'], self.stub_calls('systemctl'))
        staged = json.loads((run / 'openrgb-scenes/prism/OpenRGB.json').read_text())
        self.assertEqual(staged['ProfileManager']['open_profile']['name'], 'Prism')
        self.assertEqual((run / 'openrgb-scene.current').read_text().strip(), 'prism')
        self.assertFalse((run / 'playstation-mode.rgb').exists())

    def test_playstation_mode_rgb_respects_manual_off_and_manual_change(self):
        self.playstation_desktop()
        run = self.base / 'run'
        self.run_helper('rgb-scene', 'off')
        before = len(self.stub_calls('openrgb'))
        self.run_helper('playstation-mode')
        self.assertEqual(len(self.stub_calls('openrgb')), before)
        self.assertFalse((run / 'playstation-mode.rgb').exists())
        self.assertEqual(self.stub_calls('notify-send')[-1],
                         ['PlayStation mode ON', 'DP-1 off; switch its input to the console'])
        self.run_helper('playstation-mode')
        self.assertEqual(len(self.stub_calls('openrgb')), before)
        self.assertFalse((run / 'playstation-mode.rgb').exists())
        self.assertEqual(self.stub_calls('notify-send')[-1],
                         ['PlayStation mode OFF', 'DP-1 back; switch its input to DisplayPort'])

        self.run_helper('rgb-scene', 'cyan')
        self.run_helper('playstation-mode')
        self.run_helper('rgb-scene', 'amber')  # manual change while in PlayStation mode clears saved state
        self.assertFalse((run / 'playstation-mode.rgb').exists())
        before = len(self.stub_calls('openrgb'))
        self.run_helper('playstation-mode')
        self.assertEqual(len(self.stub_calls('openrgb')), before)
        self.assertEqual((run / 'openrgb-scene.current').read_text().strip(), 'amber')
        self.assertFalse((run / 'playstation-mode.rgb').exists())
        self.assertEqual(self.stub_calls('notify-send')[-1],
                         ['PlayStation mode OFF', 'DP-1 back; switch its input to DisplayPort'])

        # Reload, then manual amber -> off clears old saved state so later PS mode stays off.
        self.run_helper('rgb-scene', 'cyan')
        self.run_helper('playstation-mode')
        subprocess.run(['hyprctl', 'reload'], env=self.env, check=True, capture_output=True)
        self.run_helper('rgb-scene', 'amber')
        self.run_helper('rgb-scene', 'off')
        before = len(self.stub_calls('openrgb'))
        self.run_helper('playstation-mode')
        self.run_helper('playstation-mode')
        self.assertEqual(len(self.stub_calls('openrgb')), before)
        self.assertEqual((run / 'openrgb-scene.current').read_text().strip(), 'off')
        self.assertFalse((run / 'playstation-mode.rgb').exists())

    def test_playstation_mode_rgb_survives_reload_and_reenter(self):
        self.playstation_desktop()
        run = self.base / 'run'
        self.run_helper('playstation-mode')
        self.assertEqual((run / 'playstation-mode.rgb').read_text().strip(), 'cyan')
        subprocess.run(['hyprctl', 'reload'], env=self.env, check=True, capture_output=True)
        before = len(self.stub_calls('openrgb'))
        self.run_helper('playstation-mode')  # re-enter while RGB is already off
        self.assertTrue(self.desktop()['monitor_rules']['DP-1']['disabled'])
        self.assertEqual(len(self.stub_calls('openrgb')), before)
        self.assertEqual((run / 'playstation-mode.rgb').read_text().strip(), 'cyan')
        self.assertEqual(self.stub_calls('notify-send')[-1],
                         ['PlayStation mode ON', 'DP-1 off; switch its input to the console'])
        self.run_helper('playstation-mode')
        self.assertEqual([c[-1] for c in self.stub_calls('openrgb')][before:], ['Cyan Violet'])
        self.assertEqual((run / 'openrgb-scene.current').read_text().strip(), 'cyan')
        self.assertFalse((run / 'playstation-mode.rgb').exists())

    def test_playstation_mode_and_rgb_scene_failure_isolation(self):
        self.playstation_desktop()
        self.openrgb_defaults()
        run = self.base / 'run'

        # Monitor failure on ON never touches RGB or saved state.
        self.run_helper('playstation-mode', ok=False, FAIL_EVAL='1')
        self.assertEqual(self.stub_calls('openrgb'), [])
        self.assertFalse((run / 'playstation-mode.rgb').exists())

        # rgb-scene failures never overwrite openrgb-scene.current.
        self.run_helper('rgb-scene', 'amber')
        self.run_helper('rgb-scene', 'cyan', ok=False, FAIL_OPENRGB='1')
        self.assertEqual((run / 'openrgb-scene.current').read_text().strip(), 'amber')
        self.run_helper('rgb-scene', 'prism', ok=False, FAIL_OPENRGB_SERVICE='1')
        self.assertEqual((run / 'openrgb-scene.current').read_text().strip(), 'amber')

        # FAIL_OPENRGB=1 on ON keeps DP-1 disabled, saves prior scene for recovery, notifies critically.
        self.run_helper('playstation-mode', ok=False, FAIL_OPENRGB='1')
        self.assertTrue(self.desktop()['monitor_rules']['DP-1']['disabled'])
        self.assertEqual((run / 'openrgb-scene.current').read_text().strip(), 'amber')
        self.assertEqual((run / 'playstation-mode.rgb').read_text().strip(), 'amber')
        self.assertEqual(self.stub_calls('notify-send')[-1],
                         ['-u', 'critical', 'PlayStation mode', 'DP-1 is off, but could not turn case RGB off'])

        # Clean OFF restores amber, then clean ON turns RGB off.
        self.run_helper('playstation-mode')
        self.assertEqual((run / 'openrgb-scene.current').read_text().strip(), 'amber')
        self.run_helper('playstation-mode')
        self.assertEqual((run / 'openrgb-scene.current').read_text().strip(), 'off')
        self.assertEqual((run / 'playstation-mode.rgb').read_text().strip(), 'amber')

        # Monitor failure on OFF leaves RGB and saved state untouched.
        before = len(self.stub_calls('openrgb'))
        self.run_helper('playstation-mode', ok=False, FAIL_EVAL='1')
        self.assertEqual(len(self.stub_calls('openrgb')), before)
        self.assertEqual((run / 'playstation-mode.rgb').read_text().strip(), 'amber')

        # FAIL_OPENRGB=1 on OFF keeps DP-1 restored, notifies critically, and preserves playstation-mode.rgb.
        self.run_helper('playstation-mode', ok=False, FAIL_OPENRGB='1')
        self.assertFalse(self.desktop()['monitor_rules']['DP-1']['disabled'])
        self.assertEqual((run / 'openrgb-scene.current').read_text().strip(), 'off')
        self.assertEqual((run / 'playstation-mode.rgb').read_text().strip(), 'amber')
        self.assertEqual(self.stub_calls('notify-send')[-1],
                         ['-u', 'critical', 'PlayStation mode', 'DP-1 is back, but could not restore case RGB (amber)'])

        # Animated scene stopped by failed openrgb on ON: clears stale animated current and restores on OFF.
        self.run_helper('rgb-scene', 'prism')
        self.run_helper('playstation-mode', ok=False, FAIL_OPENRGB='1')
        self.assertFalse((run / 'openrgb-scene.current').exists())
        self.assertEqual((run / 'playstation-mode.rgb').read_text().strip(), 'prism')
        self.run_helper('playstation-mode')
        self.assertEqual((run / 'openrgb-scene.current').read_text().strip(), 'prism')
        self.assertFalse((run / 'playstation-mode.rgb').exists())

    def test_playstation_mode_rejects_concurrent_toggle_and_corrupt_rgb_state(self):
        import fcntl
        self.playstation_desktop()
        run = self.base / 'run'

        # Corrupt current file falls back to cyan; corrupt saved file is cleaned up without calling openrgb.
        (run / 'openrgb-scene.current').write_text('bogus;rm -rf\n')
        self.run_helper('playstation-mode')
        self.assertEqual((run / 'playstation-mode.rgb').read_text().strip(), 'cyan')
        (run / 'playstation-mode.rgb').write_text('not-a-scene\n')
        before = len(self.stub_calls('openrgb'))
        self.run_helper('playstation-mode')
        self.assertEqual(len(self.stub_calls('openrgb')), before)
        self.assertFalse((run / 'playstation-mode.rgb').exists())

        # Concurrent toggle fails fast without touching monitors or RGB.
        before_req = len(self.requests())
        before_rgb = len(self.stub_calls('openrgb'))
        with (run / 'playstation-mode.lock').open('w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.run_helper('playstation-mode', ok=False)
        self.assertEqual(len(self.requests()), before_req)
        self.assertEqual(len(self.stub_calls('openrgb')), before_rgb)
        self.assertEqual(self.stub_calls('notify-send')[-1],
                         ['-u', 'critical', 'PlayStation mode', 'Toggle already in progress'])

        # Guard against reintroducing hardcoded /usr/bin/openrgb in rgb-scene.
        self.assertNotIn('/usr/bin/openrgb', (BIN / 'executable_rgb-scene').read_text())

    def test_playstation_mode_follows_a_reload(self):
        self.playstation_desktop()
        self.run_helper('playstation-mode')
        self.run_helper('hypr-workspace-layout', 'master')  # any eval; then a reload ends the mode
        subprocess.run(['hyprctl', 'reload'], env=self.env, check=True, capture_output=True)
        self.run_helper('playstation-mode')
        self.assertTrue(self.desktop()['monitor_rules']['DP-1']['disabled'])  # ON again, not a stale OFF

    def test_playstation_and_gaming_mode_never_disable_every_output(self):
        self.playstation_desktop()
        self.run_helper('playstation-mode')
        before = len(self.payloads())
        self.run_helper('gaming-mode', ok=False)
        self.assertFalse((self.base / 'run/gaming-mode.lck').exists())
        self.assertEqual(len(self.payloads()), before)
        self.run_helper('playstation-mode')
        self.run_helper('gaming-mode')
        before = len(self.payloads())
        self.run_helper('playstation-mode', ok=False)  # DP-1 is the only output left
        self.assertEqual(len(self.payloads()), before)

    def test_gaming_mode_still_starts_without_a_dp1(self):
        self.set_desktop(monitors=[m for m in self.desktop()['monitors'] if m['name'] != 'DP-1'])
        self.run_helper('gaming-mode')
        self.assertTrue((self.base / 'run/gaming-mode.lck').exists())

    def test_playstation_mode_failures_send_nothing_or_report(self):
        self.playstation_desktop()
        self.run_helper('playstation-mode', ok=False, FAIL_EVAL='1')
        self.assertTrue(any('critical' in c for c in self.stub_calls('notify-send')))
        self.set_desktop(monitors=[m for m in self.desktop()['monitors'] if m['name'] != 'DP-1'])
        before = len(self.payloads())
        self.run_helper('playstation-mode', ok=False)  # DP-1 unplugged
        self.assertEqual(len(self.payloads()), before)

    def test_playstation_mode_off_needs_the_layout_file(self):
        self.playstation_desktop()
        self.run_helper('playstation-mode')
        (self.home / '.config/hypr/monitors.lua').unlink()
        before = len(self.payloads())
        self.run_helper('playstation-mode', ok=False)
        self.assertEqual(len(self.payloads()), before)

    def test_workspace_layout_merges_instead_of_stacking(self):
        self.run_helper('hypr-workspace-layout', 'master')
        self.run_helper('hypr-workspace-layout', 'master')
        self.run_helper('hypr-workspace-layout', 'dwindle')
        self.assertEqual(self.desktop()['workspace_rules'], {'4': {'workspace': '4', 'layout': 'dwindle'}})
        before = len(self.requests())
        self.run_helper('hypr-workspace-layout', 'x"); os.exit()', ok=False)
        self.assertEqual(len(self.requests()), before + 0)

    def test_agent_browser_exec_rules_and_argument_quoting(self):
        url = "https://example.test/?a=1;b='$(touch PWNED)'\"/--batch"
        self.run_helper('agent-browser', url, '--incognito')
        [payload] = self.payloads()
        [act] = self.actions('dispatch', payload)
        self.assertEqual(act['name'], 'exec_cmd')
        self.assertEqual(act['args']['rules'], {'workspace': 'name:agent silent', 'no_initial_focus': True, 'focus_on_activate': False})
        self.assertEqual(self.shell_words(act['args']['cmd']), [
            '/usr/bin/google-chrome-stable', f'--user-data-dir={self.home}/.local/share/agent-browser/chrome',
            '--ozone-platform=wayland', '--class=google-chrome-agent', '--new-window', url, '--incognito'])
        self.assertNotRegex(payload, r'/|;')
        self.assertFalse((self.base / 'PWNED').exists())

    def test_vim_anywhere_refocuses_and_still_pastes_when_window_vanished(self):
        self.run_helper('vim-anywhere')
        self.assertEqual(self.desktop()['calls'][-1], ['dispatch', 'focuswindow', 'address:0xabc'])
        self.assertEqual(len(self.stub_calls('wtype')), 1)
        self.set_desktop(activewindow={'address': '0x999', 'class': 'gone'})
        p = self.run_helper('vim-anywhere')
        self.assertIn('window not found', p.stderr)
        self.assertEqual(len(self.stub_calls('wtype')), 2)

    def test_power_mode_refuses_stale_envs_write(self):
        (self.home / '.config/hypr/hyprland.lua').write_text('-- entry\n')
        p = self.run_helper('power-mode', 'battery', ok=False)
        self.assertIn('Nothing was changed', p.stdout + p.stderr)
        self.assertEqual(self.stub_calls('sudo'), [])
        self.assertFalse((self.home / '.config/hypr-custom').exists())

    def test_binds_check_reports_stacks_with_lua_dispatchers(self):
        binds = [
            {'submap': '', 'modmask': 64, 'key': 'Q', 'keycode': 0, 'release': False, 'mouse': False, 'description': 'Close window', 'dispatcher': 'HL.Dispatcher(close)', 'arg': '12'},
            {'submap': '', 'modmask': 64, 'key': 'q', 'keycode': 0, 'release': False, 'mouse': False, 'description': 'Quit app', 'dispatcher': 'HL.Dispatcher(exec_cmd)', 'arg': '13'},
            {'submap': '', 'modmask': 8, 'key': 'TAB', 'keycode': 0, 'release': False, 'mouse': False, 'description': 'Next window', 'dispatcher': 'HL.Dispatcher(cycle_next)', 'arg': '14'},
            {'submap': '', 'modmask': 8, 'key': 'Tab', 'keycode': 0, 'release': False, 'mouse': False, 'description': 'Raise', 'dispatcher': 'HL.Dispatcher(bring_to_top)', 'arg': '15'},
            {'submap': 'passthrough', 'modmask': 64, 'key': 'F12', 'keycode': 0, 'release': False, 'mouse': False, 'description': '', 'dispatcher': 'HL.Dispatcher(submap)', 'arg': '16'},
            {'submap': '', 'modmask': 64, 'key': 'F12', 'keycode': 0, 'release': False, 'mouse': False, 'description': '', 'dispatcher': 'HL.Dispatcher(submap)', 'arg': '17'},
        ]
        self.set_desktop(binds=binds)
        p = self.run_helper('hypr-binds-check', ok=False)
        self.assertIn('STACKED: modmask=64 key=q', p.stdout)
        self.assertIn('-> HL.Dispatcher(close)   "Close window"', p.stdout)
        self.assertIn('hl.unbind', p.stdout)
        self.assertNotIn('key=tab', p.stdout)
        self.set_desktop(binds=binds[2:])
        self.assertIn('OK: no stacked binds (4 total)', self.run_helper('hypr-binds-check').stdout)

    # --- Omarchy shadows -----------------------------------------------------

    def test_shadow_provenance_matches_pinned_originals(self):
        found = 0
        for f in sorted(BIN.glob('executable_omarchy-*')):
            m = re.search(r'\$OMARCHY_PATH/bin/(\S+)\n# \(Omarchy f4378f0d, sha256 ([0-9a-f]{64})\)', f.read_text())
            assert m is not None, f.name
            src = subprocess.run(['git', '-C', str(OMARCHY), 'show', f'{PIN}:bin/{m.group(1)}'], capture_output=True, check=True).stdout
            self.assertEqual(hashlib.sha256(src).hexdigest(), m.group(2), f.name)
            self.assertEqual(m.group(1), f.name.removeprefix('executable_'))
            found += 1
        self.assertEqual(found, 18)

    def test_menu_copies_preserve_labels_and_only_change_edit_targets(self):
        source = subprocess.check_output(
            ['git', '-C', str(OMARCHY), 'show', f'{PIN}:bin/omarchy-menu'], text=True)
        staged = (ROOT / 'dot_config/omarchy/extensions/menu.sh').read_text()
        replacements = {
            'open_in_editor ~/.config/hypr/looknfeel.conf': 'open_in_editor "$HYPR_LUA_SOURCE/hypr-custom/appearance.lua"',
            'open_in_editor ~/.config/hypr/monitors.conf': 'open_in_editor ~/.config/hypr/monitors.lua',
            'open_in_editor ~/.config/hypr/hyprland.conf': 'open_in_editor "$HYPR_LUA_SOURCE/hypr/hyprland.lua"',
        }
        for name in ('show_style_menu', 'show_setup_menu', 'show_setup_config_menu'):
            pattern = rf'^{name}\(\) \{{\n.*?^\}}'
            expected = re.search(pattern, source, re.M | re.S).group()
            for old, new in replacements.items():
                expected = expected.replace(old, new)
            self.assertEqual(re.search(pattern, staged, re.M | re.S).group(), expected, name)

    def test_brightness_display_dpms_on_lock_path(self):
        self.run_helper('omarchy-brightness-display', 'off')
        self.run_helper('omarchy-brightness-display', 'on')
        self.assertEqual([self.actions('dispatch', p)[0]['args'] for p in self.payloads()], [{'action': 'disable'}, {'action': 'enable'}])
        self.run_helper('omarchy-brightness-display', '+5%')
        self.assertEqual(self.stub_calls('original'), [['+5%']])
        p = self.run_helper('omarchy-brightness-display', 'off', ok=False, FAIL_EVAL_DISPATCH='1')
        self.assertIn('injected', p.stderr)

    def test_screensaver_hides_and_restores_cursor(self):
        # Focus lost: the loop exits on the next one-second check.
        self.set_desktop(activewindow={'address': '0x1', 'class': 'kitty'})
        proc = subprocess.Popen([str(self.local / 'bin/omarchy-screensaver')], env=self.env, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=self.base)
        proc.wait(timeout=20)
        configs = [self.actions('eval', p)[0]['args'] for p in self.payloads()]
        self.assertEqual(configs, [{'cursor': {'invisible': True}}, {'cursor': {'invisible': False}}])
        # Interrupted while focused: the trap restores the cursor.
        self.set_desktop(activewindow={'address': '0x2', 'class': 'org.omarchy.screensaver'}, requests=[])
        proc = subprocess.Popen([str(self.local / 'bin/omarchy-screensaver')], env=self.env, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=self.base)
        time.sleep(1.5)
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=20)
        configs = [self.actions('eval', p)[0]['args'] for p in self.payloads()]
        self.assertEqual(configs, [{'cursor': {'invisible': True}}, {'cursor': {'invisible': False}}])
        self.assertIn(['-x', 'tte'], self.stub_calls('pkill'))

    def test_launch_screensaver_on_every_monitor_then_refocus(self):
        self.run_helper('omarchy-launch-screensaver')
        acts = [self.actions('dispatch', p)[0] for p in self.payloads()]
        self.assertEqual([a['args'].get('monitor') for a in acts[0::2]], ['DP-1', 'DP-2', 'DP-3', 'DP-2'])
        for a in acts[1::2]:
            self.assertEqual(a['name'], 'exec_cmd')
            self.assertEqual(self.shell_words(a['args']['cmd']), ['kitty', '--class=org.omarchy.screensaver', '--override', 'font_size=18',
                                                                  '--override', 'window_padding_width=0', '-e', 'omarchy-screensaver'])

    def test_launch_screensaver_skips_when_dp1_disabled_unless_forced(self):
        self.playstation_desktop()
        self.run_helper('playstation-mode')  # disables DP-1
        self.set_desktop(requests=[])
        self.run_helper('omarchy-launch-screensaver')
        self.assertEqual(self.payloads(), [])
        self.assertEqual(self.stub_calls('walker'), [])

        self.run_helper('omarchy-launch-screensaver', 'force')
        acts = [self.actions('dispatch', p)[0] for p in self.payloads()]
        self.assertEqual([a['args'].get('monitor') for a in acts[0::2]], ['DP-2', 'DP-3', 'DP-2'])

        self.run_helper('playstation-mode')  # re-enables DP-1
        self.set_desktop(requests=[])
        self.run_helper('omarchy-launch-screensaver')
        acts = [self.actions('dispatch', p)[0] for p in self.payloads()]
        self.assertEqual([a['args'].get('monitor') for a in acts[0::2]], ['DP-1', 'DP-2', 'DP-3', 'DP-2'])

    def test_window_pop_and_unpop(self):
        self.run_helper('omarchy-hyprland-window-pop')
        names = [[a['name'] for a in self.actions(r[0], r[1])] for r in self.requests() if r[0] in ('dispatch', 'eval')]
        self.assertEqual(names, [['window.float'], ['window.resize'], ['window.center'], ['window.pin', 'window.alter_zorder', 'window.tag']])
        acts = [a for r in self.requests() if r[0] in ('dispatch', 'eval') for a in self.actions(r[0], r[1])]
        self.assertTrue(all(a['args']['window'] == 'address:0xabc' for a in acts))
        self.assertEqual(acts[1]['args'], {'x': 1300, 'y': 900, 'window': 'address:0xabc'})
        self.assertEqual(acts[-1]['args']['tag'], '+pop')
        self.set_desktop(activewindow={'address': '0xabc', 'pinned': True}, requests=[])
        self.run_helper('omarchy-hyprland-window-pop')
        [r] = self.lua()
        self.assertEqual([a['name'] for a in self.actions(*r)], ['window.pin', 'window.float', 'window.tag'])
        self.set_desktop(activewindow={'address': '0xabc', 'pinned': False}, requests=[])
        self.run_helper('omarchy-hyprland-window-pop', '800', '600', '10', '-20')
        move = self.actions(*self.lua()[2])[0]
        self.assertEqual(move['args'], {'x': 10, 'y': -20, 'relative': True, 'window': 'address:0xabc'})
        self.set_desktop(requests=[])
        self.run_helper('omarchy-hyprland-window-pop', '1); os.exit(', ok=False)
        self.assertEqual(self.lua(), [])

    def test_close_all_attempts_every_window(self):
        self.run_helper('omarchy-hyprland-window-close-all')
        self.assertEqual(self.desktop()['clients'], [])
        self.assertEqual(self.desktop()['calls'][-1], ['dispatch', 'workspace', '1'])
        self.set_desktop(clients=[{'address': '0x1', 'workspace': ws(1)}], requests=[])
        s = self.desktop(); s['clients'].append({'address': '0x2', 'workspace': ws(1)}); self.state.write_text(json.dumps(s))
        self.run_helper('omarchy-hyprland-window-close-all', ok=False, FAIL_CLOSE='0x1')
        self.assertEqual([c['address'] for c in self.desktop()['clients']], ['0x1'])
        self.assertEqual(self.desktop()['calls'][-1], ['dispatch', 'workspace', '1'])

    def test_transparency_toggle_sets_opaque_prop(self):
        self.run_helper('omarchy-hyprland-window-transparency-toggle')
        [a] = self.actions('dispatch', self.payloads()[0])
        self.assertEqual((a['name'], a['args']), ('window.set_prop', {'prop': 'opaque', 'value': 'toggle', 'window': 'address:0xabc'}))

    def test_launch_or_focus(self):
        self.run_helper('omarchy-launch-or-focus', 'slack')
        self.assertEqual(self.desktop()['calls'][-1], ['dispatch', 'focuswindow', 'address:0xdef'])
        self.run_helper('omarchy-launch-or-focus', 'spotify')
        self.assertEqual(self.stub_calls('setsid'), [['uwsm-app', '--', 'spotify']])

    def test_upstream_layout_toggle(self):
        self.run_helper('omarchy-hyprland-workspace-layout-toggle')
        self.set_desktop(tiled_layout='scrolling')
        self.run_helper('omarchy-hyprland-workspace-layout-toggle')
        layouts = [self.actions('eval', p)[0]['args'] for p in self.payloads()]
        self.assertEqual(layouts, [{'workspace': '4', 'layout': 'scrolling'}, {'workspace': '4', 'layout': 'dwindle'}])

    def test_layout_controls_select_named_workspaces_by_address(self):
        postboot = json.loads((ROOT / 'tests/hypr-remote/postboot-0.57.json').read_text())
        self.set_desktop(**postboot)
        self.run_helper('hypr-workspace-layout', 'master')
        self.run_helper('omarchy-hyprland-workspace-layout-toggle')
        agent = next({k: w[k] for k in ('address', 'type', 'name')} for w in postboot['workspaces'] if w['name'] == 'agent')
        monitors = self.desktop()['monitors']
        monitors[0]['activeWorkspace'] = agent
        self.set_desktop(monitors=monitors)
        for layout in ('master', 'master', 'dwindle'):
            self.run_helper('hypr-workspace-layout', layout)
        self.run_helper('omarchy-hyprland-workspace-layout-toggle')
        self.set_desktop(tiled_layout='scrolling')
        self.run_helper('omarchy-hyprland-workspace-layout-toggle')
        self.assertEqual(self.payloads(), [
            'hl.workspace_rule({ workspace = "1", layout = "master" })',
            'hl.workspace_rule({ workspace = "1", layout = "scrolling" })',
            'hl.workspace_rule({ workspace = "name:agent", layout = "master" })',
            'hl.workspace_rule({ workspace = "name:agent", layout = "master" })',
            'hl.workspace_rule({ workspace = "name:agent", layout = "dwindle" })',
            'hl.workspace_rule({ workspace = "name:agent", layout = "scrolling" })',
            'hl.workspace_rule({ workspace = "name:agent", layout = "dwindle" })',
        ])
        self.assertEqual(self.desktop()['workspace_rules'], {'1': {'workspace': '1', 'layout': 'scrolling'},
                                                             'name:agent': {'workspace': 'name:agent', 'layout': 'dwindle'}})

    def test_layout_controls_reject_unexpected_descriptors_without_ipc(self):
        normal = {'address': 'agent', 'type': 'normal', 'name': 'agent', 'tiledLayout': 'dwindle'}
        bad = [
            {'address': '', 'type': '', 'name': '', 'tiledLayout': 'dwindle'},
            {'address': 'special:magic', 'type': 'special', 'name': 'special:magic', 'tiledLayout': 'dwindle'},
            {**normal, 'id': 0}, {**normal, 'id': -98}, {**normal, 'id': 1.5}, {**normal, 'id': '4'}, {**normal, 'id': None},
            {k: v for k, v in normal.items() if k != 'address'}, {**normal, 'address': 7},
            {k: v for k, v in normal.items() if k != 'name'}, {k: v for k, v in normal.items() if k != 'type'},
            [normal], 'agent', None,
        ]
        for descriptor in bad:
            for helper, args in (('hypr-workspace-layout', ('master',)), ('omarchy-hyprland-workspace-layout-toggle', ())):
                with self.subTest(helper=helper, descriptor=descriptor):
                    self.set_desktop(activeworkspace=descriptor, requests=[])
                    self.run_helper(helper, *args, ok=False)
                    self.assertEqual(self.lua(), [])
        for descriptor in ({k: v for k, v in normal.items() if k != 'tiledLayout'}, {**normal, 'tiledLayout': None}):
            with self.subTest(descriptor=descriptor):
                self.set_desktop(activeworkspace=descriptor, requests=[])
                self.run_helper('omarchy-hyprland-workspace-layout-toggle', ok=False)
                self.assertEqual(self.lua(), [])
        for helper, args in (('hypr-workspace-layout', ('master',)), ('omarchy-hyprland-workspace-layout-toggle', ())):
            self.run_helper(helper, *args, ok=False, BAD_JSON='1')
        self.assertEqual(self.lua(), [])
        self.assertEqual(self.stub_calls('notify-send'), [])

    def test_layout_controls_quote_hostile_named_address(self):
        address = HOSTILE + '\n'
        self.set_desktop(activeworkspace={'address': address, 'type': 'normal', 'name': address, 'tiledLayout': 'dwindle'})
        self.run_helper('hypr-workspace-layout', 'master')
        self.run_helper('omarchy-hyprland-workspace-layout-toggle')
        selector = 'name:' + address
        self.assertEqual(self.desktop()['workspace_rules'], {selector: {'workspace': selector, 'layout': 'scrolling'}})
        self.assertEqual([self.actions('eval', p)[0]['args']['workspace'] for p in self.payloads()], [selector, selector])
        self.assertFalse((self.base / 'PWNED').exists())

    def test_scaling_cycle_keeps_geometry_and_persists_only_catch_all(self):
        monitors = self.home / '.config/hypr/monitors.lua'
        nwg = 'hl.monitor({\n    output = "DP-2",\n    scale = 1.5,\n    transform = 3\n})\n'
        monitors.write_text(nwg)
        self.run_helper('omarchy-hyprland-monitor-scaling-cycle')
        [a] = self.actions('eval', self.payloads()[0])
        self.assertEqual(a['args'], {'output': 'DP-2', 'mode': '3840x2160@60.0', 'scale': 2})  # 1.5 snaps to 1.6, next is 2; position/transform kept by merge
        self.assertEqual(monitors.read_text(), nwg)
        catch_all = '-- generic\nhl.monitor({ output = "", mode = "preferred", position = "auto", scale = 1.5 })\n'
        monitors.write_text(catch_all)
        self.run_helper('omarchy-hyprland-monitor-scaling-cycle', '--reverse')
        self.assertEqual(self.actions('eval', self.payloads()[1])[0]['args']['scale'], 1.25)
        self.assertEqual(monitors.read_text(), catch_all.replace('scale = 1.5', 'scale = 1.25'))

    def test_generic_toggle_copies_lua_definition_and_reloads(self):
        flag = self.home / '.local/state/omarchy/toggles/hypr/window-no-gaps.lua'
        self.run_helper('omarchy-hyprland-toggle-disabled', 'window-no-gaps')
        self.run_helper('omarchy-hyprland-toggle', 'window-no-gaps')
        self.assertEqual(flag.read_bytes(), (TOGGLES / 'window-no-gaps.lua').read_bytes())
        self.run_helper('omarchy-hyprland-toggle-enabled', 'window-no-gaps')
        self.run_helper('omarchy-hyprland-toggle', '--enabled-notification', 'on', '--disabled-notification', 'off', 'window-no-gaps')
        self.assertFalse(flag.exists())
        self.assertIn(['-u', 'low', 'off'], self.stub_calls('notify-send'))
        self.run_helper('omarchy-hyprland-toggle', 'single-window-aspect-ratio')
        self.run_helper('omarchy-hyprland-toggle', 'single-window-aspect-ratio')
        self.run_helper('omarchy-hyprland-toggle', 'single-window-aspect-ratio')
        self.assertEqual(self.requests().count(['reload']), 5)
        self.assertIn('Flag not found', self.run_helper('omarchy-hyprland-toggle', 'nope', ok=False).stdout)
        self.assertIn('Invalid flag name', self.run_helper('omarchy-hyprland-toggle', '../../x', ok=False).stdout)
        p = self.run_helper('omarchy-hyprland-toggle', 'window-no-gaps', ok=False, CONFIG_ERRORS='toggle broke')
        self.assertIn('toggle broke', p.stderr)

    def test_touch_toggles_runtime_and_persistent_state(self):
        for dev in ('touchpad', 'touchscreen'):
            with self.subTest(dev=dev):
                state = self.home / f'.local/state/omarchy/toggles/hypr/{dev}-disabled.lua'
                self.set_desktop(requests=[])
                self.run_helper(f'omarchy-toggle-{dev}', HW_DEVICE=HOSTILE)
                self.assertTrue(state.exists())
                self.record_state(state)
                data = self.actions('data', str(state))
                self.assertEqual(data, [{'kind': 'device', 'args': {'name': HOSTILE, 'enabled': False}}])
                self.run_helper(f'omarchy-toggle-{dev}', HW_DEVICE=HOSTILE)
                self.assertFalse(state.exists())
                self.run_helper(f'omarchy-toggle-{dev}', 'on', HW_DEVICE=HOSTILE)
                runtime = [self.actions('eval', p)[0]['args'] for p in self.payloads()]
                self.assertEqual([r['enabled'] for r in runtime], [False, True, True])
                self.assertTrue(all(r['name'] == HOSTILE for r in runtime))
                self.run_helper(f'omarchy-toggle-{dev}', ok=False, HW_DEVICE='')
        self.assertFalse((self.base / 'PWNED').exists())

    def test_internal_monitor_and_mirror_state(self):
        flag = self.home / '.local/state/omarchy/toggles/hypr/internal-monitor-disable.lua'
        mirror = self.home / '.local/state/omarchy/toggles/hypr/internal-monitor-mirror.lua'
        # Desktop (no eDP): refuse instead of writing a catch-all disable.
        self.run_helper('omarchy-hyprland-monitor-internal', 'off', ok=False)
        self.assertFalse(flag.exists())
        s = self.desktop()
        s['monitors'][0]['name'] = 'eDP-1'
        self.state.write_text(json.dumps(s))
        self.run_helper('omarchy-hyprland-monitor-internal', 'toggle')
        self.record_state(flag)
        self.assertEqual(self.actions('data', str(flag)), [{'kind': 'monitor', 'args': {'output': 'eDP-1', 'disabled': True}}])
        self.run_helper('omarchy-hyprland-monitor-internal', 'toggle')
        self.assertFalse(flag.exists())
        self.run_helper('omarchy-hyprland-monitor-internal-mirror', 'on')
        self.record_state(mirror)
        self.assertEqual(self.actions('data', str(mirror)), [{'kind': 'monitor', 'args': {
            'output': 'DP-2', 'mode': 'preferred', 'position': 'auto', 'scale': 1, 'mirror': 'eDP-1'}}])
        self.run_helper('omarchy-hyprland-monitor-internal', 'off')  # refused while mirroring, as before
        self.assertFalse(flag.exists())
        self.run_helper('omarchy-hyprland-monitor-internal-mirror', 'off')
        self.assertFalse(mirror.exists())
        self.run_helper('omarchy-hyprland-monitor-internal', 'off')
        self.assertTrue(flag.exists())
        # Recovery: kept while an external display exists, cleared without one.
        self.run_helper('omarchy-hw-recover-internal-monitor')
        self.assertTrue(flag.exists())
        self.run_helper('omarchy-hw-recover-internal-monitor', EXTERNAL_RC='1')
        self.assertFalse(flag.exists())
        self.assertEqual(self.requests().count(['reload']), 5)


if __name__ == '__main__':
    unittest.main()
