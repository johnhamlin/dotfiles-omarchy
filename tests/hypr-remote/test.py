import json, os, pathlib, subprocess, tempfile, unittest, concurrent.futures
ROOT=pathlib.Path(__file__).resolve().parents[2]
SCRIPT=ROOT/'private_dot_local/bin/executable_hypr-remote'
FAKE=r'''#!/usr/bin/env python3
import json,os,pathlib,sys,time,fcntl
p=pathlib.Path(os.environ['FAKE_STATE']); lock=open(str(p)+'.lock','a'); fcntl.flock(lock,fcntl.LOCK_EX); s=json.loads(p.read_text()); a=sys.argv[1:]
if os.environ.get('FAIL_IPC'): sys.exit(1)
if os.environ.get('BAD_JSON'): print('broken'); sys.exit(0)
if a==['instances','-j']:
 rows=[{'instance':os.environ.get('FAKE_INSTANCE','test-instance'),'pid':os.getpid()}]
 if os.environ.get('AMBIGUOUS'): rows.append({'instance':'another','pid':1})
 print(json.dumps(rows)); sys.exit(0)
s['calls'].append(a)
def save(): p.write_text(json.dumps(s))
def dispatch(d,arg):
 if os.environ.get('FAIL_MOVE') and d=='moveworkspacetomonitor': raise ValueError('injected failure')
 if os.environ.get('NOOP_MOVE') and d=='moveworkspacetomonitor': return
 if d=='focusmonitor':
  for m in s['monitors']: m['focused']=m['name']==arg
 elif d=='workspace':
  if os.environ.get('NOOP_SELECT'): return
  if os.environ.get('NOOP_ENTRY_SELECT') and not arg.startswith('name:') and (pathlib.Path(os.environ['HOME'])/'.local/state/hypr-remote/workspaces.conf').exists(): return
  if arg.startswith('name:'):
   n=arg[5:]; w=next((w for w in s['workspaces'] if w['name']==n),None)
   if not w:
    m=next(m for m in s['monitors'] if m['focused']); w={'id':-100-len(s['workspaces']),'name':n,'monitor':m['name'],'windows':0,'ispersistent':False}; s['workspaces'].append(w)
  else: w=next(w for w in s['workspaces'] if w['id']==int(arg))
  m=next(m for m in s['monitors'] if m['name']==w['monitor'])
  m['activeWorkspace']={'id':w['id'],'name':w['name']}
  for x in s['monitors']: x['focused']=x==m
 elif d=='moveworkspacetomonitor':
  wid,mon=arg.split();w=next(w for w in s['workspaces'] if (w['name']==wid[5:] if wid.startswith('name:') else w['id']==int(wid)))
  if w['name']=='agent' and (os.environ.get('FAIL_AGENT_MOVE') or (os.environ.get('FAIL_AGENT_DISPATCH') and a[0]!='reload')): raise ValueError('agent move failed')
  if w['name']=='agent' and os.environ.get('NOOP_AGENT_MOVE'): return
  old=w['monitor']
  if old==mon: return
  w['monitor']=mon
  for m in s['monitors']:
   if m['name']==old and m['activeWorkspace']['id']==w['id']:
    replacement=next((x for x in s['workspaces'] if x['monitor']==old and x!=w),None)
    if replacement: m['activeWorkspace']={'id':replacement['id'],'name':replacement['name']}
 elif d=='focuswindow':
  client=next(c for c in s['clients'] if 'address:'+c['address']==arg);dispatch('workspace',str(client['workspace']['id']))
 elif d=='workspace-noop': pass
 else: raise ValueError('unknown dispatcher '+d)
 # Empty named nonpersistent placeholders disappear when no longer visible.
 active={m['activeWorkspace']['id'] for m in s['monitors']}
 s['workspaces']=[w for w in s['workspaces'] if not(w['id']<0 and not w['ispersistent'] and w['id'] not in active and not w['windows'])]
 s['visible_history'].append([m['activeWorkspace']['name'] for m in s['monitors']])
try:
 if a[0]=='--batch':
  for cmd in a[1].split(';'):
   _,d,arg=cmd.split(' ',2); dispatch(d,arg)
  save(); print('ok\n'*len(a[1].split(';'))); sys.exit(0)
 if a[0]=='dispatch': dispatch(a[1],a[2]); save();print('ok');sys.exit(0)
 if a[0]=='reload':
  time.sleep(float(os.environ.get('RELOAD_DELAY','0')))
  frag=pathlib.Path(os.environ['HOME'])/'.local/state/hypr-remote/workspaces.conf'
  remote=frag.exists()
  if remote and any(m['name'] in ('DP-2','DP-3') and m['activeWorkspace']['name']!='remote-idle-'+m['name'] for m in s['monitors']): s['visible_history'].append(['agent'])
  for w in list(s['workspaces']):
   if 1<=w['id']<=9: dispatch('moveworkspacetomonitor',str(w['id'])+' '+('DP-1' if remote else 'DP-'+str((w['id']-1)//3+1)))
  if any(w['name']=='agent' for w in s['workspaces']): dispatch('moveworkspacetomonitor','name:agent '+('DP-1' if remote and 'workspace = name:agent, monitor:DP-1' in frag.read_text() else 'DP-2'))
  if remote and os.environ.get('REVEAL_AGENT_ON_RELOAD'):
   agent=next(w for w in s['workspaces'] if w['name']=='agent'); next(m for m in s['monitors'] if m['name']=='DP-1')['activeWorkspace']={'id':agent['id'],'name':'agent'}
  save();print('ok');sys.exit(0)
 if a[0]=='configerrors':save();print('');sys.exit(0)
 if a[0] in ('monitors','workspaces','clients'):save();print(json.dumps(s[a[0]]));sys.exit(0)
 if a[0]=='activewindow':save();print(json.dumps({'address':'0x123'}));sys.exit(0)
 raise ValueError('unsupported '+str(a))
except Exception as e: save();print(str(e));sys.exit(1)
'''
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.base=pathlib.Path(self.tmp.name)
  (self.base/'bin').mkdir();(self.base/'bin/hyprctl').write_text(FAKE);(self.base/'bin/hyprctl').chmod(0o755)
  self.data=self.base/'desktop.json'
  self.initial={'monitors':[{'name':f'DP-{i}','focused':i==2,'activeWorkspace':{'id':(i-1)*3+1,'name':str((i-1)*3+1)},'specialWorkspace':{'id':0,'name':''}} for i in (1,2,3)],'workspaces':[{'id':i,'name':str(i),'monitor':f'DP-{(i-1)//3+1}','windows':int(i in (1,4,7)),'ispersistent':True} for i in range(1,10)]+[{'id':-1337,'name':'agent','monitor':'DP-2','windows':1,'ispersistent':True}], 'clients':[{'address':'0x123','workspace':{'id':4}}], 'calls':[], 'visible_history':[]}
  self.data.write_text(json.dumps(self.initial))
  self.env={**os.environ,'HOME':str(self.base),'XDG_RUNTIME_DIR':str(self.base/'run'),'HYPRLAND_INSTANCE_SIGNATURE':'test-instance','PATH':str(self.base/'bin')+':'+os.environ['PATH'],'FAKE_STATE':str(self.data)}
  (self.base/'run').mkdir(mode=0o700)
 def run_cmd(self,cmd,ok=True,**env):
  p=subprocess.run(['bash',str(SCRIPT),cmd],env={**self.env,**env},capture_output=True,text=True,timeout=20)
  self.assertEqual(p.returncode==0,ok,p.stdout+p.stderr);return p
 def desktop(self): return json.loads(self.data.read_text())
 def state(self):return self.base/'run/hypr-remote/state.json'
 def fragment(self):return self.base/'.local/state/hypr-remote/workspaces.conf'
 def assert_normal(self):
  self.assertTrue(all(w['monitor']==f'DP-{(w["id"]-1)//3+1}' for w in self.desktop()['workspaces'] if 1<=w['id']<=9))
  self.assertEqual(next(w['monitor'] for w in self.desktop()['workspaces'] if w['name']=='agent'),'DP-2')
 def test_roundtrip_repeat_snapshot_and_agent(self):
  self.run_cmd('on'); saved=self.state().read_bytes();self.run_cmd('on');self.assertEqual(saved,self.state().read_bytes())
  d=self.desktop();self.assertTrue(all(w['monitor']=='DP-1' for w in d['workspaces'] if 1<=w['id']<=9))
  self.assertTrue(all('agent' not in row for row in d['visible_history']))
  self.assertEqual(next(w['monitor'] for w in d['workspaces'] if w['name']=='agent'),'DP-1')
  self.assertIn('remote',self.run_cmd('status').stdout)
  self.run_cmd('off');self.run_cmd('off');self.assert_normal();self.assertFalse(self.state().exists());self.assertFalse(self.fragment().exists())
  self.assertEqual(self.desktop()['monitors'],self.initial['monitors'])
  self.assertFalse(any(w['name'].startswith('remote-idle-') for w in self.desktop()['workspaces']))
 def test_missing_output_retains_snapshot_then_recovers(self):
  self.run_cmd('on');d=self.desktop();removed=d['monitors'].pop();self.data.write_text(json.dumps(d));self.run_cmd('off',False);self.assertTrue(self.state().exists())
  d=self.desktop();d['monitors'].append(removed);self.data.write_text(json.dumps(d));self.run_cmd('off');self.assert_normal()
 def test_move_failure_and_noop_detected(self):
  for flag in ('FAIL_MOVE','NOOP_MOVE'):
   with self.subTest(flag=flag):
    self.run_cmd('on',False,**{flag:'1'});self.run_cmd('off');self.assert_normal()
 def test_unavailable_and_malformed_ipc_mutate_nothing(self):
  for flag in ('FAIL_IPC','BAD_JSON'):
   self.run_cmd('on',False,**{flag:'1'});self.assertFalse(self.state().exists());self.assertFalse(self.fragment().exists())
 def test_stale_reject_and_canonical_recovery(self):
  self.run_cmd('on');self.run_cmd('off',False,FAKE_INSTANCE='next-instance',HYPRLAND_INSTANCE_SIGNATURE='next-instance');self.assertTrue(self.state().exists())
  self.run_cmd('recover',FAKE_INSTANCE='next-instance',HYPRLAND_INSTANCE_SIGNATURE='next-instance');self.assert_normal();self.assertFalse(self.state().exists())
  self.assertTrue(list((self.base/'run/hypr-remote').glob('stale-*.json')))
 def test_interrupted_exit_retains_state(self):
  self.run_cmd('on');self.run_cmd('off',False,FAIL_MOVE='1');self.assertTrue(self.state().exists());self.run_cmd('off');self.assert_normal()
 def test_status_readonly_partial_stale(self):
  self.run_cmd('on');d=self.desktop();next(w for w in d['workspaces'] if w['id']==5)['monitor']='DP-2';self.data.write_text(json.dumps(d))
  saved=self.state().read_bytes();self.assertIn('partial',self.run_cmd('status').stdout);self.assertEqual(saved,self.state().read_bytes())
  self.assertIn('stale',self.run_cmd('status',FAKE_INSTANCE='other',HYPRLAND_INSTANCE_SIGNATURE='other').stdout)
 def test_concurrent_on_keeps_one_snapshot(self):
  with concurrent.futures.ThreadPoolExecutor(2) as pool:
   results=list(pool.map(lambda _: self.run_cmd('on',RELOAD_DELAY='.1'),range(2)))
  self.run_cmd('off');self.assertEqual(self.desktop()['monitors'],self.initial['monitors'])
 def test_visible_special_and_placeholder_collision_refused(self):
  for kind in ('special','collision'):
   d=json.loads(json.dumps(self.initial))
   if kind=='special':d['monitors'][0]['specialWorkspace']={'id':-99,'name':'special:scratchpad'}
   else:d['workspaces'].append({'id':-200,'name':'remote-idle-DP-2','monitor':'DP-2','windows':0,'ispersistent':False})
   self.data.write_text(json.dumps(d));self.run_cmd('on',False);self.assertFalse(self.state().exists())
 def test_ambiguous_compositor_refused_without_mutation(self):
  self.run_cmd('on',False,AMBIGUOUS='1');self.assertFalse(self.state().exists());self.assertFalse(self.fragment().exists())
 def test_corrupt_snapshot_refused_without_discard(self):
  self.run_cmd('on');self.state().write_text('{broken');self.run_cmd('off',False);self.assertEqual(self.state().read_text(),'{broken');self.assertTrue(self.fragment().exists())
 def test_named_visible_workspace_restored(self):
  d=self.desktop();d['workspaces'].append({'id':-222,'name':'named-personal','monitor':'DP-3','windows':1,'ispersistent':False});d['monitors'][2]['activeWorkspace']={'id':-222,'name':'named-personal'};self.data.write_text(json.dumps(d));self.run_cmd('on');self.run_cmd('off');self.assertEqual(self.desktop()['monitors'][2]['activeWorkspace']['name'],'named-personal')
 def test_saved_window_moved_to_agent_is_not_focused(self):
  self.run_cmd('on');d=self.desktop();d['clients'][0]['workspace']={'id':-1337,'name':'agent'};self.data.write_text(json.dumps(d));self.run_cmd('off')
  self.assertFalse(any(c[:2]==['dispatch','focuswindow'] for c in self.desktop()['calls']))
  self.assertTrue(all('agent' not in row for row in self.desktop()['visible_history']))
 def test_startup_missing_output_removes_stale_fragment_retains_evidence(self):
  self.run_cmd('on');d=self.desktop();d['monitors'].pop();self.data.write_text(json.dumps(d))
  self.run_cmd('startup',False,FAKE_INSTANCE='new',HYPRLAND_INSTANCE_SIGNATURE='new')
  self.assertFalse(self.fragment().exists());self.assertTrue(self.state().exists() or list((self.base/'run/hypr-remote').glob('stale-*.json')))
 def test_vanished_empty_named_workspace_uses_fallback(self):
  d=self.desktop();d['workspaces'].append({'id':-222,'name':'empty-personal','monitor':'DP-3','windows':0,'ispersistent':False});d['monitors'][2]['activeWorkspace']={'id':-222,'name':'empty-personal'};self.data.write_text(json.dumps(d))
  self.run_cmd('on');self.run_cmd('off');self.assert_normal();self.assertEqual(self.desktop()['monitors'][2]['activeWorkspace']['id'],7);self.assertFalse(self.state().exists())
 def test_corrupt_snapshot_recover_preserves_bytes_and_removes_fragment(self):
  self.run_cmd('on');self.state().write_text('{broken');self.run_cmd('recover');self.assert_normal();self.assertFalse(self.fragment().exists());self.assertFalse(self.state().exists())
  backups=list((self.base/'run/hypr-remote').glob('stale-*.json'));self.assertTrue(any(b.read_text()=='{broken' for b in backups))
 def test_invalid_snapshot_semantics_refused_before_mutation(self):
  self.run_cmd('on');original=json.loads(self.state().read_text())
  for key in ('focus','id'):
   saved=json.loads(json.dumps(original))
   if key=='focus': saved['focus']='missing-monitor'
   else: saved['monitors'][0]['activeWorkspace']['id']=1.5
   self.state().write_text(json.dumps(saved));calls=len(self.desktop()['calls']);self.run_cmd('off',False)
   self.assertFalse(any(c[0] in ('dispatch','reload','--batch') for c in self.desktop()['calls'][calls:]));self.assertTrue(self.fragment().exists())
 def test_recover_verifies_selections_before_clearing_state(self):
  self.run_cmd('on');self.run_cmd('recover',False,NOOP_SELECT='1');self.assertTrue(self.state().exists() or list((self.base/'run/hypr-remote').glob('stale-*.json')))
 def test_startup_incomplete_workspace_set_cleans_stale_rules_first(self):
  self.run_cmd('on');d=self.desktop();d['workspaces']=[w for w in d['workspaces'] if w['id']!=5];self.data.write_text(json.dumps(d));self.run_cmd('startup',False,FAKE_INSTANCE='new',HYPRLAND_INSTANCE_SIGNATURE='new');self.assertFalse(self.fragment().exists());self.assertTrue(self.state().exists());self.assertTrue(list((self.base/'run/hypr-remote').glob('stale-*.json')))
 def test_startup_stale_fragment_removes_rules_without_old_focus(self):
  self.run_cmd('on');self.run_cmd('startup',FAKE_INSTANCE='new',HYPRLAND_INSTANCE_SIGNATURE='new');self.assert_normal();self.assertFalse(self.fragment().exists());self.assertFalse(self.state().exists())
  calls=self.desktop()['calls'];self.assertFalse(any(c[:2]==['dispatch','focuswindow'] for c in calls))
 def test_visible_agent_entry_restores_saved_agent_and_window_focus(self):
  d=self.desktop();d['monitors'][1]['activeWorkspace']={'id':-1337,'name':'agent'};d['clients'][0]['workspace']={'id':-1337,'name':'agent'};self.data.write_text(json.dumps(d));original=d['monitors']
  self.run_cmd('on');self.assertTrue(all(m['activeWorkspace']['name']!='agent' for m in self.desktop()['monitors']))
  saved=self.state().read_bytes();self.run_cmd('on');self.assertEqual(saved,self.state().read_bytes())
  self.run_cmd('off');self.assert_normal();self.assertEqual(self.desktop()['monitors'],original)
  self.assertTrue(any(c[:2]==['dispatch','focuswindow'] for c in self.desktop()['calls']))
 def test_agent_can_be_selected_remote_and_survives_reload(self):
  self.run_cmd('on')
  subprocess.run(['hyprctl','dispatch','workspace','name:agent'],env=self.env,check=True,capture_output=True)
  subprocess.run(['hyprctl','reload'],env=self.env,check=True,capture_output=True)
  self.assertEqual(next(m['activeWorkspace']['name'] for m in self.desktop()['monitors'] if m['name']=='DP-1'),'agent')
  self.assertIn('agent → DP-1',self.run_cmd('status').stdout)
  self.run_cmd('off');self.assert_normal();self.assertEqual(self.desktop()['monitors'],self.initial['monitors'])
 def test_wrong_agent_placement_is_partial(self):
  self.run_cmd('on');d=self.desktop();next(w for w in d['workspaces'] if w['name']=='agent')['monitor']='DP-2';self.data.write_text(json.dumps(d))
  self.assertIn('partial',self.run_cmd('status').stdout);self.run_cmd('on',False);self.run_cmd('off');self.assert_normal()
 def test_agent_move_failures_retain_recovery_state(self):
  self.run_cmd('on');self.run_cmd('off',False,FAIL_AGENT_MOVE='1');self.assertTrue(self.state().exists());self.run_cmd('off');self.assert_normal()
  self.run_cmd('on');self.run_cmd('off',False,NOOP_AGENT_MOVE='1');self.assertTrue(self.state().exists());self.run_cmd('off');self.assert_normal()
 def test_missing_agent_rejected_before_entry(self):
  d=self.desktop();d['workspaces']=[w for w in d['workspaces'] if w['name']!='agent'];self.data.write_text(json.dumps(d));self.run_cmd('on',False);self.assertFalse(self.state().exists())
 def test_failed_entry_selection_does_not_report_success_or_leave_agent_visible(self):
  self.run_cmd('on',False,REVEAL_AGENT_ON_RELOAD='1',NOOP_ENTRY_SELECT='1')
  self.assert_normal();self.assertEqual(self.desktop()['monitors'],self.initial['monitors']);self.assertFalse(self.state().exists())
 def test_agent_dispatch_failure_and_ineffective_entry_detected(self):
  self.run_cmd('on',False,FAIL_AGENT_DISPATCH='1');self.assertTrue(self.state().exists());self.run_cmd('off');self.assert_normal()
  self.run_cmd('on',False,NOOP_AGENT_MOVE='1');self.assert_normal();self.assertFalse(self.state().exists())
if __name__=='__main__': unittest.main()
