#!/usr/bin/env python3
"""Test-only stand-in for Hyprland 0.57 `hyprctl`. Never talks to a compositor.

Desktop state lives in the JSON file named by FAKE_STATE (locked per call).
Lua payloads (`dispatch`, `eval`) and generated state files are evaluated by
fake_eval.lua with real Lua; this file only applies the resulting actions.

Every request is appended to state["requests"] so tests can inspect exact
payloads and replay them through the real 0.57 engine. Like 0.57, replies are
"ok" or error text with exit status 0; only transport failures exit non-zero.

Fault injection (environment):
  FAIL_IPC, BAD_JSON, AMBIGUOUS, FAKE_INSTANCE, RELOAD_DELAY
  FAIL_EVAL, FAIL_EVAL_DISPATCH, FAIL_RELOAD, CONFIG_ERRORS, FAIL_CLOSE=<address>
  FAIL_MOVE, NOOP_MOVE, NOOP_SELECT, NOOP_ENTRY_SELECT
  FAIL_AGENT_MOVE, FAIL_AGENT_DISPATCH, NOOP_AGENT_MOVE, REVEAL_AGENT_ON_RELOAD
"""
import fcntl, json, os, pathlib, subprocess, sys, time

HERE = pathlib.Path(__file__).resolve().parent
EVAL = HERE / 'fake_eval.lua'
# hyprctl's client checks these substrings anywhere in the request and routes
# the request elsewhere (hyprctl/src/main.cpp at v0.57.0).
ROUTING = ('/--batch', '/instances', '/hyprpaper', '/hyprsunset', '/rollinglog')

env = os.environ
argv = sys.argv[1:]
path = pathlib.Path(env['FAKE_STATE'])
lock = open(str(path) + '.lock', 'a')
fcntl.flock(lock, fcntl.LOCK_EX)
s = json.loads(path.read_text())
if env.get('FAIL_IPC'):
    sys.exit(1)
if env.get('BAD_JSON'):
    print('broken')
    sys.exit(0)
if argv == ['instances', '-j']:
    rows = [{'instance': env.get('FAKE_INSTANCE', 'test-instance'), 'pid': os.getpid()}]
    if env.get('AMBIGUOUS'):
        rows.append({'instance': 'another', 'pid': 1})
    print(json.dumps(rows))
    sys.exit(0)

home = pathlib.Path(env['HOME'])
remote_dir = home / '.local/state/hypr-remote'
s.setdefault('requests', []).append(argv)
s.setdefault('calls', [])
s.setdefault('visible_history', [])
s.setdefault('monitor_rules', {})
s.setdefault('options', {})
s.setdefault('workspace_rules', {})
s.setdefault('devices', {})


def save():
    path.write_text(json.dumps(s))


def lua(mode, payload):
    p = subprocess.run(['lua', str(EVAL), mode, payload], capture_output=True, text=True)
    if p.returncode == 3:
        raise LuaError(p.stdout.strip())
    if p.returncode != 0:
        raise RuntimeError('fake_eval failed: ' + p.stdout + p.stderr)
    return json.loads(p.stdout)


class LuaError(Exception):
    pass


def desc(w):
    """0.57 descriptor: named and special workspaces have no id."""
    return {'address': w['address'], **({'id': w['id']} if 'id' in w else {}), 'type': w['type'], 'name': w['name']}


def sel(d):
    """The selector 0.57 resolves to this workspace: an id, or name: plus address."""
    return str(d['id']) if 'id' in d else 'name:' + d['address']


def legacy_dispatch(d, arg):
    """Old text dispatcher semantics, shared by the Lua actions below."""
    if os.environ.get('FAIL_MOVE') and d == 'moveworkspacetomonitor':
        raise ValueError('injected failure')
    if os.environ.get('NOOP_MOVE') and d == 'moveworkspacetomonitor':
        return
    if d == 'focusmonitor':
        if not any(m['name'] == arg for m in s['monitors']):
            raise ValueError('hl.focus.monitor: monitor not found')
        for m in s['monitors']:
            m['focused'] = m['name'] == arg
    elif d == 'workspace':
        if os.environ.get('NOOP_SELECT'):
            return
        if os.environ.get('NOOP_ENTRY_SELECT') and not arg.startswith('name:') and (remote_dir / 'workspaces.lua').exists():
            return
        w = next((w for w in s['workspaces'] if sel(w) == arg), None)
        if not w and arg.startswith('name:'):
            m = next(m for m in s['monitors'] if m['focused'])
            w = {'address': arg[5:], 'type': 'normal', 'name': arg[5:], 'monitor': m['name'], 'windows': 0, 'ispersistent': False}
            s['workspaces'].append(w)
        if not w:
            raise ValueError('hl.focus: workspace not found')
        m = next(m for m in s['monitors'] if m['name'] == w['monitor'])
        m['activeWorkspace'] = desc(w)
        for x in s['monitors']:
            x['focused'] = x == m
    elif d == 'moveworkspacetomonitor':
        wid, mon = arg.split(' ', 1)
        w = next(w for w in s['workspaces'] if sel(w) == wid)
        if w['name'] == 'agent' and (os.environ.get('FAIL_AGENT_MOVE') or (os.environ.get('FAIL_AGENT_DISPATCH') and argv[0] != 'reload')):
            raise ValueError('agent move failed')
        if w['name'] == 'agent' and os.environ.get('NOOP_AGENT_MOVE'):
            return
        old = w['monitor']
        if old == mon:
            return
        w['monitor'] = mon
        for m in s['monitors']:
            if m['name'] == old and sel(m['activeWorkspace']) == sel(w):
                replacement = next((x for x in s['workspaces'] if x['monitor'] == old and x != w), None)
                if replacement:
                    m['activeWorkspace'] = desc(replacement)
    elif d == 'focuswindow':
        client = next((c for c in s['clients'] if 'address:' + c['address'] == arg), None)
        if client is None:
            raise ValueError('hl.focus: window not found')
        legacy_dispatch('workspace', sel(client['workspace']))
    else:
        raise ValueError('unknown dispatcher ' + d)
    # Empty named nonpersistent placeholders disappear when no longer visible.
    active = {sel(m['activeWorkspace']) for m in s['monitors']}
    s['workspaces'] = [w for w in s['workspaces'] if not ('id' not in w and not w['ispersistent'] and sel(w) not in active and not w['windows'])]
    s['visible_history'].append([m['activeWorkspace']['name'] for m in s['monitors']])


def merge(dst, src):
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            merge(dst[k], v)
        else:
            dst[k] = v


def apply(action):
    kind, args = action['kind'], action.get('args') or {}
    if args == []:
        args = {}
    if kind == 'dispatch':
        name = action['name']
        if name == 'focus' and 'monitor' in args:
            s['calls'].append(['dispatch', 'focusmonitor', args['monitor']])
            legacy_dispatch('focusmonitor', args['monitor'])
        elif name == 'focus' and 'workspace' in args:
            s['calls'].append(['dispatch', 'workspace', args['workspace']])
            legacy_dispatch('workspace', args['workspace'])
        elif name == 'focus' and 'window' in args:
            s['calls'].append(['dispatch', 'focuswindow', args['window']])
            legacy_dispatch('focuswindow', args['window'])
        elif name == 'workspace.move':
            arg = args.get('workspace', '') + ' ' + args['monitor']
            s['calls'].append(['dispatch', 'moveworkspacetomonitor', arg])
            legacy_dispatch('moveworkspacetomonitor', arg)
        else:
            s['calls'].append(['dispatch', name, args])
            if name == 'window.close' and env.get('FAIL_CLOSE') and args.get('window') == 'address:' + env['FAIL_CLOSE']:
                raise ValueError('injected close failure')
            if name == 'window.close':
                addr = args.get('window', '')
                if not any('address:' + c['address'] == addr for c in s['clients']):
                    raise ValueError('hl.window.close: window not found')
                s['clients'] = [c for c in s['clients'] if 'address:' + c['address'] != addr]
    elif kind == 'monitor':
        rule = s['monitor_rules'].setdefault(args['output'], {})
        rule.update(args)  # 0.57 merges into the existing rule for the output
        for m in s['monitors']:
            if m['name'] == args['output'] and 'cm' in args:
                m['colorManagementPreset'] = args['cm']
        s['calls'].append(['eval', 'monitor', args])
    elif kind == 'workspace_rule':
        rule = s['workspace_rules'].setdefault(args['workspace'], {})
        rule.update(args)  # replaceOrAdd + mergeLeft by workspace string
        s['calls'].append(['eval', 'workspace_rule', args])
    elif kind == 'device':
        s['devices'].setdefault(args['name'], {}).update(args)
        s['calls'].append(['eval', 'device', args])
    elif kind == 'config':
        merge(s['options'], args)
        s['calls'].append(['eval', 'config', args])


def run_lua(mode, payload):
    """Apply every action; like 0.57, a failing action does not stop the rest."""
    actions = lua(mode, payload)
    errors = []
    for action in actions:
        try:
            apply(action)
        except (ValueError, StopIteration) as e:
            errors.append(str(e) or 'not found')
    if errors:
        return 'error: ' + '\nerror: '.join(errors)
    return 'ok'


def reload():
    time.sleep(float(env.get('RELOAD_DELAY', '0')))
    # A reload rebuilds every runtime rule and option from the config.
    s['monitor_rules'] = {}
    s['options'] = {}
    s['workspace_rules'] = {}
    s['devices'] = {}
    for m in s['monitors']:
        if 'colorManagementPreset' in m:
            m['colorManagementPreset'] = 'srgb'
    s['config_errors'] = ''
    # Like the glob require in generated.lua: every *.lua file in path order;
    # a broken file is reported and skipped, the others still apply.
    rules, errors = {}, []
    for frag in sorted(remote_dir.glob('*.lua')) if remote_dir.is_dir() else []:
        try:
            for action in lua('data', str(frag)):
                if action['kind'] == 'workspace_rule':
                    rules.setdefault(action['args']['workspace'], {}).update(action['args'])
        except LuaError as e:
            errors.append(str(e))
    s['config_errors'] = '\n'.join(errors)
    remote = (remote_dir / 'workspaces.lua').exists() and bool(rules)
    if remote and any(m['name'] in ('DP-2', 'DP-3') and m['activeWorkspace']['name'] != 'remote-idle-' + m['name'] for m in s['monitors']):
        s['visible_history'].append(['agent'])
    for w in list(s['workspaces']):
        if 1 <= w.get('id', 0) <= 9:
            mon = rules.get(str(w['id']), {}).get('monitor', 'DP-' + str((w['id'] - 1) // 3 + 1))
            legacy_dispatch('moveworkspacetomonitor', str(w['id']) + ' ' + mon)
    if any(w['name'] == 'agent' for w in s['workspaces']):
        legacy_dispatch('moveworkspacetomonitor', 'name:agent ' + rules.get('name:agent', {}).get('monitor', 'DP-2'))
    if remote and env.get('REVEAL_AGENT_ON_RELOAD'):
        agent = next(w for w in s['workspaces'] if w['name'] == 'agent')
        next(m for m in s['monitors'] if m['name'] == 'DP-1')['activeWorkspace'] = desc(agent)


try:
    request = ' '.join(argv)
    if any(r in '/' + request for r in ROUTING):
        save()
        print('client routing hazard: ' + request)
        sys.exit(0)
    if argv[0] in ('dispatch', 'eval'):
        if (argv[0] == 'eval' and env.get('FAIL_EVAL')) or (argv[0] == 'dispatch' and env.get('FAIL_EVAL_DISPATCH')):
            save()
            print('error: injected ' + argv[0] + ' failure')
            sys.exit(0)
        if len(argv) != 2:
            raise ValueError('expected exactly one payload argument, got %d' % (len(argv) - 1))
        if argv[1].startswith('-'):
            raise ValueError('usage: hyprctl [flags] <command>')  # hyprctl parses it as a flag, exit 1
        try:
            reply = run_lua(argv[0], argv[1])
        except LuaError as e:
            reply = str(e)
        save()
        print(reply)
        sys.exit(0)
    if argv[0] == 'keyword' or argv[0] == '--batch':
        save()
        print('unknown request')  # keyword is gone in 0.57; no port may use --batch
        sys.exit(0)
    if argv == ['reload']:
        s['calls'].append(['reload'])
        if env.get('FAIL_RELOAD'):
            save()
            print('error: injected reload failure')
            sys.exit(0)
        reload()
        if env.get('CONFIG_ERRORS'):
            s['config_errors'] = env['CONFIG_ERRORS']
        save()
        print('ok')
        sys.exit(0)
    if argv == ['configerrors']:
        save()
        print(s.get('config_errors', ''))
        sys.exit(0)
    if argv in (['monitors', '-j'], ['monitors', 'all', '-j']):
        # `all` also lists outputs a rule disabled; the plain form leaves them out.
        rows = [{**m, 'disabled': bool(s['monitor_rules'].get(m['name'], {}).get('disabled'))} for m in s['monitors']]
        save()
        print(json.dumps([m for m in rows if 'all' in argv or not m['disabled']]))
        sys.exit(0)
    if argv[0] in ('workspaces', 'clients', 'binds') and argv[1:] == ['-j']:
        save()
        print(json.dumps(s[argv[0]]))
        sys.exit(0)
    if argv == ['activewindow', '-j']:
        save()
        print(json.dumps(s.get('activewindow', {'address': '0x123'})))
        sys.exit(0)
    if argv == ['activeworkspace', '-j']:
        save()
        if 'activeworkspace' in s:  # a verbatim descriptor, valid or not
            print(json.dumps(s['activeworkspace']))
            sys.exit(0)
        m = next(m for m in s['monitors'] if m['focused'])
        w = next((w for w in s['workspaces'] if sel(w) == sel(m['activeWorkspace'])), m['activeWorkspace'])
        print(json.dumps({**w, 'tiledLayout': s.get('tiled_layout', 'dwindle')}))
        sys.exit(0)
    raise ValueError('unsupported ' + str(argv))
except Exception as e:
    save()
    print(str(e))
    sys.exit(1)
