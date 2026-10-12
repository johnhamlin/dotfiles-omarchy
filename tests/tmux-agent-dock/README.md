# Agent dock regressions

Run the unit checks:

```bash
python tests/tmux-agent-dock/test_dock.py
```

The PTY check needs `pyte`. Use a temporary environment, or put a temporary
installation on PYTHONPATH. It starts and kills only a private tmux server;
it never attaches to the personal server.

```bash
uv venv /tmp/agent-dock-test-env
uv pip install --python /tmp/agent-dock-test-env/bin/python pyte
/tmp/agent-dock-test-env/bin/python tests/tmux-agent-dock/integration.py
```

Coverage: mixed working/waiting/idle states, one count per pane across grouped
views, invalid text/status, dead PID and real descendant-process identity,
full-row rename at wide/narrow sizes, actual amber pane-label cells, native
Leader+n binding, another client's shared-window focus, status-job socket
environment, hyphen names and offline clearing. Preview cell dumps stay in
a temporary directory. Native agent hooks/attention transitions require a
live user trial; the PTY fixtures do not establish that native hook behavior.

Presentation: `dot_config/tmux/agent-dock.conf`; adapter:
`private_dot_local/bin/executable_tmux-agent-dock`. The final include in
`personal.conf` enables it. ccmux must already be running; this adapter doesn't
start it or approve/send anything to agents.

## Required trial acceptance

After a native Codex hook actually fires and creates a `codex-<session>.json`
marker, compare that marker's PID, the same session's `/sessions` PID, and
`belongs_to_pane` against the current pane PID. Confirm the dock still shows
that agent while awaiting input. No Codex markers existed at deployment;
only ccmux process discovery has been proven. If the hook path fails the
identity check, fix the filter fallback before accepting it (verify against
the pane's actual tty or display an explicit unverified state). Also exercise
real Claude and Codex permission, plan/question, working and idle transitions.
Do not infer approval detection from the synthetic PTY fixtures.
