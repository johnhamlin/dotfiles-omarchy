#!/usr/bin/env python3
import json,os,pathlib,subprocess,tempfile,sys
function=pathlib.Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory(prefix='tmux-attach-test-') as folder:
    root=pathlib.Path(folder);log=root/'argv';bin=root/'bin';bin.mkdir()
    fake='#!/usr/bin/python3\nimport os,sys,json\nopen(os.environ["ARGV_LOG"],"a").write(json.dumps([os.path.basename(sys.argv[0]),*sys.argv[1:]])+"\\n")\nsys.exit(int(os.environ.get("FAKE_STATUS","0")))\n'
    for name in ['tmux','tmux-view']:
        p=bin/name;p.write_text(fake);p.chmod(0o755)
    cases=[('tmux a',{},['tmux-view','--recover']),('tmux attach',{},['tmux-view','--recover']),('tmux',{},['tmux-view']),('tmux ls',{},['tmux','-L','personal','ls']),('tmux a',{'TMUX':'/tmp/other,1,1'},['tmux','a']),('tmux -L other a',{},['tmux','-L','other','a']),('tmux -S /tmp/other a',{},['tmux','-S','/tmp/other','a']),('tmux a -t "name with spaces"',{},['tmux','a','-t','name with spaces']),('tmux new -s foo',{},['tmux','new','-s','foo']),('tmux resize-pane -L 5',{},['tmux','resize-pane','-L','5']),('tmux capture-pane -S -100',{},['tmux','capture-pane','-S','-100']),('tmux -u',{},['tmux','-u'])]
    for command,extra,expected in cases:
        log.unlink(missing_ok=True);env=dict(os.environ,PATH=str(bin)+':'+os.environ['PATH'],ARGV_LOG=str(log),TERM='xterm-kitty',FAKE_STATUS='7');env.pop('TMUX',None);env.update(extra)
        run=subprocess.run(['fish','--no-config','-c',f'source {function}; {command}'],env=env,capture_output=True)
        assert run.returncode==7,(command,run.returncode,run.stderr)
        assert json.loads(log.read_text())==expected,(command,log.read_text())
        assert run.stdout==b'',(command,run.stdout)
        print('PASS',command)
