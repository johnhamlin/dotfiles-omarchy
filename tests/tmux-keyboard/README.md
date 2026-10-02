# Shared Kitty/tmux regression checks

Run from this directory:

```sh
python test_keyboard.py ~/.config/tmux/personal.conf
kitty +runpy 'import runpy,sys;sys.argv=["test_kitty_mapping.py",str(__import__("pathlib").Path.home()/".config/kitty/custom.conf")];runpy.run_path("test_kitty_mapping.py")'
python test_transition.py
python test_attach.py ~/.config/fish/functions/tmux.fish
```

The first three checks use disposable PTYs/servers or Kitty's native parser. They do not mutate existing sessions. `test_attach.py` substitutes fake native commands to verify Fish routing and return statuses without attaching to live work.

Escape must preserve clean Neovim text and undo history; F1 must zoom via tmux and pass through Kitty only when IS_TMUX is set; F2/F4 must arrive as keys; Shift/CtrlEnter and normal keypad keys must retain their encodings. The transition test checks `detach-client -E` with temporary protection from the per-view `destroy-unattached keep-last` policy and retains TTY/session/pane/process identity. Native F13 remains an explicit known limitation, not a passing supported-key claim.

The full incident, ownership and deployment record is `~/ops/services/kitty-tmux.md`.
