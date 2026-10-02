#!/usr/bin/env python3
"""Disposable PTY regression for Kitty's short CSI-u Escape through tmux."""
import fcntl,json,os,pathlib,pty,select,signal,struct,subprocess,sys,tempfile,termios,threading,time
class Terminal:
 def __init__(self,argv,env,cwd):
  self.pid,self.fd=pty.fork();self.done=False;self.output=bytearray()
  if self.pid==0:os.chdir(cwd);os.execvpe(argv[0],argv,env)
  fcntl.ioctl(self.fd,termios.TIOCSWINSZ,struct.pack('HHHH',30,110,0,0))
  self.reader=threading.Thread(target=self.drain,daemon=True);self.reader.start()
 def drain(self):
  while not self.done:
   try:
    if select.select([self.fd],[],[],.05)[0]:self.output.extend(os.read(self.fd,65536))
   except OSError:return
 def send(self,data):os.write(self.fd,data)
 def close(self):
  self.done=True
  try:os.close(self.fd)
  except OSError:pass
  try:os.kill(self.pid,signal.SIGHUP)
  except ProcessLookupError:pass
  os.waitpid(self.pid,0);self.reader.join(timeout=.2)
def eventually(fn):
 deadline=time.monotonic()+5
 while time.monotonic()<deadline:
  result=fn()
  if result:return result
  time.sleep(.02)
 raise AssertionError('condition timed out')
def main():
 assert len(sys.argv)==2,'usage: test_keyboard.py PERSONAL_CONFIG_UNDER_TEST'
 config=pathlib.Path(sys.argv[1]).resolve();baseconfig=config.with_name('tmux.conf');assert config.is_file() and baseconfig.is_file()
 with tempfile.TemporaryDirectory(prefix='shared-keyboard-test-') as folder:
  base=pathlib.Path(folder);socket=str(base/'tmux');ns=str(base/'nvim');env=dict(os.environ,TERM='xterm-kitty',HOME=folder);env.pop('TMUX',None)
  configs=base/'.config/tmux';configs.mkdir(parents=True);(configs/'tmux.conf').write_bytes(baseconfig.read_bytes())
  lua=base/'keys.lua';lua.write_text('audit_keys={};vim.on_key(function(k,t) table.insert(audit_keys,vim.fn.strtrans(vim.fn.keytrans(k))) end)')
  def cmd(argv):
   r=subprocess.run(argv,env=env,capture_output=True,text=True,timeout=5);assert r.returncode==0,(argv,r.stderr);return r.stdout.strip()
  def tm(*args):return cmd(['tmux','-S',socket,*args])
  def nv(expr):return cmd(['nvim','--server',ns,'--remote-expr',expr])
  def state():return json.loads(nv('json_encode([mode(),getbufline(1,1,"$"),undotree().seq_cur])'))
  def clean(t):tm('kill-session','-t','test');t.close()
  t=Terminal(['tmux','-S',socket,'-f',str(config),'new-session','-s','test','nvim --clean --listen '+ns+' --cmd '+"'lua dofile(\""+str(lua)+'\")'+"'"],env,folder)
  try:
   eventually(lambda:os.path.exists(ns));assert tm('display-message','-p','#{pane_key_mode}')=='Ext 2'
   t.send(b'iTEST');eventually(lambda:state()[1]==['TEST']);before=state()[2];t.send(b'\x1b');eventually(lambda:state()[0]=='n');assert state()==['n',['TEST'],before];print('PASS legacy Escape preserves text and undo sequence')
   tm('split-window','-d','sleep 60')
   before_zoom=tm('display-message','-p','#{window_zoomed_flag}');t.send(b'\x1bOP');eventually(lambda:tm('display-message','-p','#{window_zoomed_flag}')!=before_zoom);assert state()[1]==['TEST'];print('PASS configured F1 toggles zoom and preserves text');tm('unbind-key','-n','F1')
   for name,data in [('F1',b'\x1bOP'),('F2',b'\x1bOQ'),('F4',b'\x1bOS')]:
    nv("execute('lua audit_keys={};vim.api.nvim_set_current_buf(1)')");t.send(data)
    eventually(lambda:'<'+name+'>' in json.loads(nv('json_encode(luaeval("audit_keys"))')))
    assert state()[1]==['TEST'];assert state()[0]=='n';print('PASS legacy',name,'correct key event and text preserved')
  finally:clean(t)
  keys=base/'keys';reader=base/'reader.py';reader.write_text('import os,tty\ntty.setraw(0)\nos.write(1,b"\\x1b[>4;2mREADY")\nf=open('+repr(str(keys))+',"ab",buffering=0)\nwhile True:\n f.write(os.read(0,1000))\n')
  t=Terminal(['tmux','-S',socket,'-f',str(config),'new-session','-s','test',sys.executable+' '+str(reader)],env,folder)
  try:
   eventually(lambda:b'READY' in t.output);assert tm('display-message','-p','#{pane_key_mode}')=='Ext 2'
   def received(data):
    prior=keys.stat().st_size if keys.exists() else 0;t.send(data);eventually(lambda:keys.exists() and keys.stat().st_size>prior);time.sleep(.04);return keys.read_bytes()[prior:]
   for name,data,expected in [('ShiftEnter',b'\x1b[13;2u',b'\x1b[13;2u'),('CtrlEnter',b'\x1b[13;5u',b'\x1b[13;5u'),('KeypadEnter',b'\r',b'\r'),('KeypadLeft',b'\x1bOD',b'\x1b[D'),('LegacyShiftF1/F13Alias',b'\x1b[1;2P',b'\x1b[1;2P')]:
    actual=received(data);assert actual==expected,(name,actual.hex(),expected.hex());print('PASS transport',name,actual.hex())
   actual=received(b'\x1b[57376u');assert actual==b'\x1b[91;3u57376u',actual.hex();print('KNOWN LIMITATION native Kitty F13 short CSI-u remains unsupported:',actual.hex())
  finally:clean(t)

if __name__ == "__main__":
 main()
