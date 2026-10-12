import contextlib, fcntl, importlib.util, os, pathlib, pty, select, signal, struct
import subprocess, sys, tempfile, termios, time, json
# Install pyte in a temporary venv or provide it via PYTHONPATH.
import pyte
class Screen(pyte.Screen):
    def report_device_status(self, mode, **kwargs):
        pass
    def report_device_attributes(self, mode=0, **kwargs):
        pass

root = pathlib.Path(tempfile.mkdtemp(prefix='dock-preview-'))
repo = pathlib.Path(__file__).resolve().parents[2]
script = repo/'private_dot_local/bin/executable_tmux-agent-dock'
theme_source = repo/'dot_config/tmux/agent-dock.conf'
from importlib.machinery import SourceFileLoader
spec = importlib.util.spec_from_loader('dock', SourceFileLoader('dock', str(script)))
dock = importlib.util.module_from_spec(spec); spec.loader.exec_module(dock)

with tempfile.TemporaryDirectory(prefix='dock-pty-') as directory:
    socket = directory+'/socket'
    runner=pathlib.Path(directory)/'runner'
    fixture=pathlib.Path(directory)/'agents.json'
    fixture.write_text('[]')
    runner.write_text('#!/usr/bin/env python3\nimport importlib.util,json,sys\nfrom importlib.machinery import SourceFileLoader\ns=importlib.util.spec_from_loader("dock",SourceFileLoader("dock",'+repr(str(script))+'))\nd=importlib.util.module_from_spec(s);s.loader.exec_module(d)\nd.fetch=lambda:(json.load(open('+repr(str(fixture))+')),True)\nif len(sys.argv)>1:d.next_waiting(*sys.argv[2:])\nelse:d.refresh()\n')
    runner.chmod(0o755)
    theme=pathlib.Path(directory)/'theme.conf'
    theme.write_text(theme_source.read_text().replace('~/.local/bin/tmux-agent-dock',str(runner)))
    config = pathlib.Path(directory)/'test.conf'
    config.write_text("set -g default-shell /bin/bash\nset -g status-position bottom\nset -g status-style 'bg=#16161e,fg=#a9b1d6'\nset -g base-index 1\nset -g pane-base-index 1\nsource-file "+str(theme)+"\nset -g status-right ''\n")
    env = dict(os.environ, TERM='xterm-256color'); env.pop('TMUX', None)
    pid, fd = pty.fork()
    if pid == 0:
        os.execvpe('tmux', ['tmux','-S',socket,'-f',str(config),'new-session','-s','demo','-n','herdSKU scrape','sleep 300'],env)
    def tm(*args):
        r=subprocess.run(['tmux','-S',socket,*args],capture_output=True,text=True,timeout=3)
        assert r.returncode==0, r.stderr
        return r.stdout.rstrip('\n')
    screen=Screen(147,26); stream=pyte.Stream(screen)
    def drain(seconds=.25):
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            if select.select([fd],[],[],.02)[0]:
                stream.feed(os.read(fd,65536).decode('utf-8','replace'))
    def resize(width,height):
        screen.resize(height,width)
        fcntl.ioctl(fd,termios.TIOCSWINSZ,struct.pack('HHHH',height,width,0,0))
        drain()
    try:
        resize(147,26)
        session=tm('display-message','-p','#{session_id}')
        first=tm('display-message','-p','#{pane_id}')
        client=tm('display-message','-p','#{client_name}')
        second=tm('split-window','-h','-d','-P','-F','#{pane_id}','sleep 300')
        window2=tm('new-window','-d','-P','-F','#{window_id}','-n','infra pilots','sleep 300')
        tm('new-window','-d','-n','agents','sleep 300')
        os.environ['TMUX']=socket+',0,0'
        dock.fetch=lambda: ([
            {'tmuxPane':first,'pid':int(tm('display-message','-p','-t',first,'#{pane_pid}')),'status':'working','agentType':'codex'},
            {'tmuxPane':second,'pid':int(tm('display-message','-p','-t',second,'#{pane_pid}')),'status':'waiting','agentType':'claude','attentionType':'permission'}],True)
        fixture.write_text(json.dumps(dock.fetch()[0]))
        with contextlib.redirect_stdout(open(os.devnull,'w')): dock.refresh()
        tm('set','-g','status-right','#[fg=#e0af68,bold]! 1 need you  ')
        tm('refresh-client','-S'); drain()
        assert not any('unknown value' in line for line in screen.display)
        assert tm('show','-w','-v','@agent_summary')=='!1 ●1'
        assert tm('show','-p','-t',second,'-v','@agent_label')=='Claude ! approval'
        assert any('Claude ! approval' in line for line in screen.display)
        approval_line=next(y for y,line in enumerate(screen.display) if 'Claude ! approval' in line)
        approval_x=screen.display[approval_line].index('Claude ! approval')
        assert screen.buffer[approval_line][approval_x].fg=='e0af68'
        # A second view must retain its selected window when first client navigates.
        tm('new-session','-d','-t','demo','-s','other-view')
        other=tm('display-message','-p','-t','other-view','#{session_id}')
        tm('select-window','-t',other+':'+window2)
        dock.next_waiting(session,first,client)
        assert tm('display-message','-p','-t',session,'#{pane_id}')==second
        assert tm('display-message','-p','-t',other,'#{window_id}')==window2
        tm('select-pane','-t',first)
        os.write(fd,b'\x02n');drain(.5)
        assert tm('display-message','-p','-t',session,'#{pane_id}')==second,'bound key did not select attention pane'
        tm('select-pane','-t',first)
        # Real second client on the same window: jump must preserve its pane focus.
        tm('select-window','-t',other+':'+tm('display-message','-p','-t',session,'#{window_id}'))
        second_pid,second_fd=pty.fork()
        if second_pid==0:
            os.execvpe('tmux',['tmux','-S',socket,'attach-session','-t','other-view'],env)
        fcntl.ioctl(second_fd,termios.TIOCSWINSZ,struct.pack('HHHH',26,147,0,0))
        deadline=time.monotonic()+3
        while len(tm('list-clients').splitlines())<2 and time.monotonic()<deadline:time.sleep(.03)
        assert len(tm('list-clients').splitlines())==2
        os.write(fd,b'\x02n');drain(.5)
        assert tm('display-message','-p','-t',session,'#{pane_id}')==first,'another client focus changed'
        second_client=next(c for c in tm('list-clients','-F','#{client_name}').splitlines() if c!=client)
        tm('detach-client','-t',second_client);os.close(second_fd);os.waitpid(second_pid,0)
        # Exercise #() execution with the actual helper entry point and socket env.
        tm('set','-g','status-right','#('+str(runner)+')  ');tm('refresh-client','-S');drain(.6)
        assert '1 need you' in screen.display[-1]
        drain(5.2) # let the shared-focus message expire before recording preview
        # Save the actual rendered terminal cells for an image preview.
        def save(name):
            cells=[[{'ch':screen.buffer[y][x].data,'fg':screen.buffer[y][x].fg,
                     'bg':screen.buffer[y][x].bg,'bold':screen.buffer[y][x].bold}
                    for x in range(screen.columns)] for y in range(screen.lines)]
            (root/(name+'.json')).write_text(json.dumps(cells))
        save('preview')
        for width in (147,64):
            resize(width,26)
            os.write(fd,b'\x02,');drain()
            assert 'Rename tab ›' in screen.display[-1],screen.display[-1]
            assert 'infra pilots' not in screen.display[-1],screen.display[-1]
            if width==147: save('rename')
            os.write(fd,b'\x03');drain()
            assert 'Rename tab ›' not in screen.display[-1]
            assert tm('display-message','-p','#{window_name}')=='herdSKU scrape'
        os.write(fd,b'\x02,');drain();os.write(fd,b'\x15-safe\r');drain()
        assert tm('display-message','-p','-t',session,'#{window_name}')=='-safe',(tm('display-message','-p','-t',session,'#{window_name}'),screen.display[-1])
        tm('rename-window','--','herdSKU scrape')
        dock.fetch=lambda:([],False)
        with contextlib.redirect_stdout(open(os.devnull,'w')): dock.refresh()
        assert tm('show','-p','-t',second,'-v','@agent_label')==''
        assert tm('show','-w','-v','@agent_summary')==''
        print('PASS real PTY: mixed states, split labels, client-scoped attention jump, rename at 147/64 columns, cancel retains name, offline clears state')
    finally:
        with contextlib.suppress(Exception): tm('kill-server')
        with contextlib.suppress(ProcessLookupError): os.kill(pid,signal.SIGHUP)
        os.close(fd);os.waitpid(pid,0)
