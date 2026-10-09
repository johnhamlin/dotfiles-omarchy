#!/usr/bin/env python3
"""Exercise personal pane retention on private disposable tmux sockets."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]

# Removing retention loses failed panes; using 'on' strands successful exits.
# Applying it to common tmux.conf changes servers outside the personal workflow.
PROBE = '''import os, signal, sys, time
from pathlib import Path
print("RETENTION-CONTENTS-" + sys.argv[1], flush=True)
while not Path(sys.argv[2]).exists():
    time.sleep(.02)
if sys.argv[1] == "sigkill":
    os.kill(os.getpid(), signal.SIGKILL)
sys.exit(int(sys.argv[1]))
'''


class Retention(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='tmux-retention-')
        self.addCleanup(self.tmp.cleanup)
        self.work = Path(self.tmp.name)
        self.socket = self.work / 'server.sock'
        self.env = dict(os.environ)
        for key in ('TMUX', 'TMUX_PANE'):
            self.env.pop(key, None)
        self.common = self.work / 'common.conf'
        self.common.write_text((ROOT / 'dot_config/tmux/tmux.conf').read_text())
        personal = (ROOT / 'dot_config/tmux/personal.conf').read_text()
        inherited = 'source-file -q ~/.config/tmux/tmux.conf'
        self.assertEqual(personal.count(inherited), 1)
        self.config = self.work / 'personal.conf'
        self.config.write_text(personal.replace(inherited, f'source-file {self.common}'))
        self.probe = self.work / 'probe.py'
        self.probe.write_text(PROBE)
        self.addCleanup(self.cleanup_server)

    def tmux(self, *args, check=True):
        return subprocess.run(['tmux', '-S', str(self.socket), *args],
                              env=self.env, capture_output=True, text=True,
                              check=check, timeout=5)

    def cleanup_server(self):
        # This absolute socket path is newly created in our private temp dir.
        self.tmux('kill-session', '-t', 'retention-test', check=False)

    def start(self, common_only=False):
        config = self.common if common_only else self.config
        self.tmux('-f', str(config), 'new-session', '-d', '-s',
                  'retention-test', '/bin/sleep', '60')

    def eventually(self, condition, description):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if condition():
                return
            time.sleep(.02)
        self.fail(description)

    def panes(self):
        result = self.tmux('list-panes', '-a', '-F', '#{pane_id}', check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.splitlines()

    def field(self, pane, field):
        # Enumerate panes to avoid display-message falling back to another pane.
        result = self.tmux('list-panes', '-a', '-F', '#{pane_id}|#{' + field + '}')
        return dict(row.split('|', 1) for row in result.stdout.splitlines()).get(pane)

    def launch(self, outcome):
        gate = self.work / ('release-' + outcome)
        pane = self.tmux('new-window', '-d', '-P', '-F', '#{pane_id}',
                         '-t', 'retention-test:', sys.executable,
                         str(self.probe), outcome, str(gate)).stdout.strip()
        self.assertRegex(pane, r'^%\d+$')
        marker = 'RETENTION-CONTENTS-' + outcome
        self.eventually(lambda: marker in self.tmux('capture-pane', '-p', '-t', pane).stdout,
                        'probe failed to print before exit')
        return pane, gate, marker

    def retained(self, pane, marker):
        self.eventually(lambda: self.field(pane, 'pane_dead') == '1',
                        f'failed pane {pane} disappeared instead of being retained')
        # tmux scrolls existing contents into history to show the death message.
        self.assertIn(marker, self.tmux('capture-pane', '-p', '-S', '-', '-t', pane).stdout)

    def test_successful_exit_closes(self):
        self.start()
        pane, gate, _ = self.launch('0')
        gate.touch()
        self.eventually(lambda: pane not in self.panes(), 'successful exit left a dead pane')

    def test_nonzero_exit_preserves_contents_and_status(self):
        self.start()
        pane, gate, marker = self.launch('42')
        gate.touch()
        self.retained(pane, marker)
        self.assertEqual(self.field(pane, 'pane_dead_status'), '42')
        self.assertEqual(self.field(pane, 'pane_dead_signal'), '')

    def test_sigkill_preserves_contents_and_signal(self):
        self.start()
        pane, gate, marker = self.launch('sigkill')
        gate.touch()
        self.retained(pane, marker)
        self.assertEqual(self.field(pane, 'pane_dead_signal'), str(signal.SIGKILL.value))
        self.assertEqual(self.field(pane, 'pane_dead_status'), '')

    def test_explicit_kill_closes_live_pane(self):
        self.start()
        pane, _, _ = self.launch('42')
        self.tmux('kill-pane', '-t', pane)
        self.eventually(lambda: pane not in self.panes(), 'kill-pane retained a live pane')

    def test_explicit_kill_closes_retained_pane(self):
        self.start()
        pane, gate, marker = self.launch('42')
        gate.touch()
        self.retained(pane, marker)
        self.tmux('kill-pane', '-t', pane)
        self.eventually(lambda: pane not in self.panes(), 'kill-pane retained a dead pane')

    def test_common_config_still_closes_failed_panes(self):
        self.start(common_only=True)
        pane, gate, _ = self.launch('42')
        gate.touch()
        self.eventually(lambda: pane not in self.panes(), 'personal retention leaked into common config')


if __name__ == '__main__':
    unittest.main(verbosity=2)
