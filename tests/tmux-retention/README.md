# Personal tmux failed-pane retention

Run from the chezmoi source tree:

```sh
python3 tests/tmux-retention/verify.py
```

Loads the current source `personal.conf` and common `tmux.conf` on disposable
servers, each addressed only by an absolute socket in a private temporary
directory. It does not connect to default or personal servers, deploy config,
or run clipboard helpers. Cleanup removes only its test session.

Checks that successful exits close, exit 42 and SIGKILL retain terminal contents
and the respective exit status or signal, explicit `kill-pane` closes both live
and retained panes, and common configuration still closes failed panes. SIGKILL
is delivered only by a disposable probe to itself; this characterizes the pane
shell death relevant to OOM kills without invoking an OOM or changing protections.

Retained contents are checked across screen and scrollback: tmux moves prior
output into history when displaying its pane-death status message.
