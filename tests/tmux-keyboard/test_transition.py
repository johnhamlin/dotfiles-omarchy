"""Verify safe in-place client reconnection without touching live sockets."""
import os,pathlib,shlex,subprocess,sys,tempfile,time
from test_keyboard import Terminal,eventually
with tempfile.TemporaryDirectory(prefix='kitty-transition-') as folder:
 base=pathlib.Path(folder);sock=str(base/'tmux');env=dict(os.environ,TERM='xterm-kitty');env.pop('TMUX',None)
 reader=base/'reader.py';reader.write_text('import os,tty\ntty.setraw(0)\nos.write(1,b"\\x1b[>4;2mREADY")\nwhile True:os.read(0,1000)\n')
 conf=base/'conf';conf.write_text("set -s extended-keys on\nset -as terminal-features 'xterm*:extkeys'\nset -as terminal-overrides ',xterm-kitty:Eneks=\\E[>1u:Dseks=\\E[<u'\n")
 def tm(*args):
  r=subprocess.run(['tmux','-S',sock,*args],env=env,capture_output=True,text=True,timeout=5);assert r.returncode==0,(args,r.stderr);return r.stdout.strip()
 t=Terminal(['tmux','-S',sock,'-f',str(conf),'new-session','-s','test',sys.executable+' '+str(reader)],env,folder)
 try:
  eventually(lambda:b'READY' in t.output);eventually(lambda:b'\x1b[>1u' in t.output)
  client=tm('list-clients','-F','#{client_tty}');before=tm('display-message','-p','-t','test','#{session_id}|#{pane_id}|#{pane_pid}');session=before.split('|')[0]
  tm('set-option','-t',session,'destroy-unattached','keep-last');assert tm('show-options','-v','-t',session,'destroy-unattached')=='keep-last'
  prior=len(t.output);tm('set-option','-s','extended-keys','off');tm('refresh-client','-t',client);time.sleep(.1);assert b'\x1b[<u' not in t.output[prior:];print('PASS off+refresh does not pop old Kitty mode')
  override=tm('show-options','-s','-v','terminal-overrides');parts=[item for line in override.splitlines() for item in line.split(',')];cleaned=','.join(x for x in parts if not x.startswith('xterm-kitty:Eneks='));tm('set-option','-s','terminal-overrides',cleaned)
  tm('set-option','-s','extended-keys','on');tm('set-option','-t',session,'destroy-unattached','off')
  command='exec '+shlex.join(['tmux','-S',sock,'attach-session','-t',session]);prior=len(t.output);tm('detach-client','-t',client,'-E',command)
  eventually(lambda:b'\x1b[<u' in t.output[prior:]);eventually(lambda:tm('list-clients','-F','#{client_tty}')==client)
  time.sleep(.1);output=bytes(t.output[prior:]);assert b'\x1b[>1u' not in output
  after=tm('display-message','-p','-t',session,'#{session_id}|#{pane_id}|#{pane_pid}');assert before==after,(before,after)
  tm('set-option','-t',session,'destroy-unattached','keep-last');assert tm('show-options','-v','-t',session,'destroy-unattached')=='keep-last'
  assert 'Eneks=' not in tm('show-options','-s','-v','terminal-overrides')
  print('PASS protected detach-client -E reconnect: old mode popped, no new forced mode, same TTY/session/pane/process, keep-last restored')
 finally:tm('kill-session','-t','test');t.close()
