import sys
from kitty.config import load_config
from kitty.key_encoding import KeyEvent
from kitty.keys import Mappings,get_shortcut
assert len(sys.argv)==2
bad=[];options=load_config(sys.argv[1],accumulate_bad_lines=bad);assert not bad,bad
class Context:
 def __init__(self,inside):self.inside=inside;self.window=object()
 def get_active_window(self):return self.window
 def match_windows(self,expr):
  assert expr=='var:IS_TMUX',expr
  return [self.window] if self.inside else []
for name,mod in [('shift',dict(shift=True)),('ctrl',dict(ctrl=True))]:
 ev=KeyEvent(key='ENTER',mods=1,**mod).as_window_system_event();candidates=get_shortcut(options.keyboard_modes[''].keymap,ev)
 inside=Mappings.matching_key_actions(Context(True),candidates);outside=Mappings.matching_key_actions(Context(False),candidates)
 assert len(inside)==1 and inside[0].definition==f'send_text all \\x1b[13;{2 if name=="shift" else 5}u',inside
 assert outside==[],outside
 print('PASS installed Kitty parser/resolver:',name+'+Enter sends qualified CSI-u only when IS_TMUX is present')
ev=KeyEvent(key='F1').as_window_system_event();candidates=get_shortcut(options.keyboard_modes[''].keymap,ev)
inside=Mappings.matching_key_actions(Context(True),candidates);outside=Mappings.matching_key_actions(Context(False),candidates)
assert len(inside)==1 and inside[0].definition=='',inside
assert len(outside)==1 and outside[0].definition=='toggle_layout stack',outside
print('PASS installed Kitty parser/resolver: F1 passes to tmux inside, toggles Kitty layout outside')
