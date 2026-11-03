import json, os, pathlib, re, subprocess, tempfile, unittest, concurrent.futures
ROOT=pathlib.Path(__file__).resolve().parents[2]
SCRIPT=ROOT/'private_dot_local/bin/executable_hypr-remote'
FAKE=ROOT/'tests/hypr-lua/fake_hyprctl.py'
CAPTURE=pathlib.Path(__file__).resolve().parent/'postboot-0.57.json'
NO_SPECIAL={'address':'','type':'','name':''}
def numbered(i):return {'address':str(i),'id':i,'type':'normal','name':str(i)}
def named(n):return {'address':n,'type':'normal','name':n}
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.base=pathlib.Path(self.tmp.name)
  (self.base/'bin').mkdir();(self.base/'bin/hyprctl').write_text('#!/bin/sh\nexec python3 %s "$@"\n'%FAKE);(self.base/'bin/hyprctl').chmod(0o755)
  self.data=self.base/'desktop.json'
  self.initial={'monitors':[{'name':f'DP-{i}','focused':i==2,'activeWorkspace':numbered((i-1)*3+1),'specialWorkspace':NO_SPECIAL} for i in (1,2,3)],'workspaces':[{**numbered(i),'monitor':f'DP-{(i-1)//3+1}','windows':int(i in (1,4,7)),'ispersistent':True} for i in range(1,10)]+[{**named('agent'),'monitor':'DP-2','windows':1,'ispersistent':True}], 'clients':[{'address':'0x123','workspace':numbered(4)}], 'calls':[], 'visible_history':[]}
  self.data.write_text(json.dumps(self.initial))
  self.env={**os.environ,'HOME':str(self.base),'XDG_RUNTIME_DIR':str(self.base/'run'),'HYPRLAND_INSTANCE_SIGNATURE':'test-instance','PATH':str(self.base/'bin')+':'+os.environ['PATH'],'FAKE_STATE':str(self.data)}
  (self.base/'run').mkdir(mode=0o700)
  self.addCleanup(self.log_requests)
 def log_requests(self):
  # Lua payloads are replayed through the real 0.57 engine by the migration runner.
  log=os.environ.get('HYPR_REQUEST_LOG')
  if log and self.data.exists():
   with open(log,'a') as f:
    for r in self.desktop().get('requests',[]):
     if r and r[0] in ('dispatch','eval'): f.write(json.dumps({'source':'hypr-remote','request':r})+'\n')
 def run_cmd(self,cmd,ok=True,**env):
  p=subprocess.run(['bash',str(SCRIPT),cmd],env={**self.env,**env},capture_output=True,text=True,timeout=20)
  self.assertEqual(p.returncode==0,ok,p.stdout+p.stderr);return p
 def desktop(self): return json.loads(self.data.read_text())
 def state(self):return self.base/'run/hypr-remote/state.json'
 def fragment(self):return self.base/'.local/state/hypr-remote/workspaces.lua'
 def assert_normal(self):
  self.assertTrue(all(w['monitor']==f'DP-{(w["id"]-1)//3+1}' for w in self.desktop()['workspaces'] if 1<=w.get('id',0)<=9))
  self.assertEqual(next(w['monitor'] for w in self.desktop()['workspaces'] if w['name']=='agent'),'DP-2')
 def test_roundtrip_repeat_snapshot_and_agent(self):
  self.run_cmd('on'); saved=self.state().read_bytes();self.run_cmd('on');self.assertEqual(saved,self.state().read_bytes())
  d=self.desktop();self.assertTrue(all(w['monitor']=='DP-1' for w in d['workspaces'] if 1<=w.get('id',0)<=9))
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
  self.run_cmd('on');d=self.desktop();next(w for w in d['workspaces'] if w.get('id')==5)['monitor']='DP-2';self.data.write_text(json.dumps(d))
  saved=self.state().read_bytes();self.assertIn('partial',self.run_cmd('status').stdout);self.assertEqual(saved,self.state().read_bytes())
  self.assertIn('stale',self.run_cmd('status',FAKE_INSTANCE='other',HYPRLAND_INSTANCE_SIGNATURE='other').stdout)
 def test_concurrent_on_keeps_one_snapshot(self):
  with concurrent.futures.ThreadPoolExecutor(2) as pool:
   results=list(pool.map(lambda _: self.run_cmd('on',RELOAD_DELAY='.1'),range(2)))
  self.run_cmd('off');self.assertEqual(self.desktop()['monitors'],self.initial['monitors'])
 def test_visible_special_and_placeholder_collision_refused(self):
  for kind in ('special','collision'):
   d=json.loads(json.dumps(self.initial))
   if kind=='special':d['monitors'][0]['specialWorkspace']={'address':'special:scratchpad','type':'special','name':'special:scratchpad'}
   else:d['workspaces'].append({**named('remote-idle-DP-2'),'monitor':'DP-2','windows':0,'ispersistent':False})
   self.data.write_text(json.dumps(d));self.run_cmd('on',False);self.assertFalse(self.state().exists())
 def test_ambiguous_compositor_refused_without_mutation(self):
  self.run_cmd('on',False,AMBIGUOUS='1');self.assertFalse(self.state().exists());self.assertFalse(self.fragment().exists())
 def test_corrupt_snapshot_refused_without_discard(self):
  self.run_cmd('on');self.state().write_text('{broken');self.run_cmd('off',False);self.assertEqual(self.state().read_text(),'{broken');self.assertTrue(self.fragment().exists())
 def test_named_visible_workspace_restored(self):
  d=self.desktop();d['workspaces'].append({**named('named-personal'),'monitor':'DP-3','windows':1,'ispersistent':False});d['monitors'][2]['activeWorkspace']=named('named-personal');self.data.write_text(json.dumps(d));self.run_cmd('on');self.run_cmd('off');self.assertEqual(self.desktop()['monitors'][2]['activeWorkspace']['name'],'named-personal')
 def test_named_dp1_entry_selects_first_numbered_then_restores(self):
  d=self.desktop();d['workspaces'].append({**named('named-dp1'),'monitor':'DP-1','windows':1,'ispersistent':False});d['monitors'][0]['activeWorkspace']=named('named-dp1');self.data.write_text(json.dumps(d))
  self.run_cmd('on');self.assertEqual(self.desktop()['monitors'][0]['activeWorkspace'],numbered(1))
  self.run_cmd('off');self.assertEqual(self.desktop()['monitors'][0]['activeWorkspace'],named('named-dp1'))
 def test_saved_window_moved_to_agent_is_not_focused(self):
  self.run_cmd('on');d=self.desktop();d['clients'][0]['workspace']=named('agent');self.data.write_text(json.dumps(d));self.run_cmd('off')
  self.assertFalse(any(c[:2]==['dispatch','focuswindow'] for c in self.desktop()['calls']))
  self.assertTrue(all('agent' not in row for row in self.desktop()['visible_history']))
 def test_startup_missing_output_removes_stale_fragment_retains_evidence(self):
  self.run_cmd('on');d=self.desktop();d['monitors'].pop();self.data.write_text(json.dumps(d))
  self.run_cmd('startup',False,FAKE_INSTANCE='new',HYPRLAND_INSTANCE_SIGNATURE='new')
  self.assertFalse(self.fragment().exists());self.assertTrue(self.state().exists() or list((self.base/'run/hypr-remote').glob('stale-*.json')))
 def test_vanished_empty_named_workspace_uses_fallback(self):
  d=self.desktop();d['workspaces'].append({**named('empty-personal'),'monitor':'DP-3','windows':0,'ispersistent':False});d['monitors'][2]['activeWorkspace']=named('empty-personal');self.data.write_text(json.dumps(d))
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
   self.assertFalse(any(c[0] in ('dispatch','eval','reload') for c in self.desktop()['calls'][calls:]));self.assertTrue(self.fragment().exists())
 def test_recover_verifies_selections_before_clearing_state(self):
  self.run_cmd('on');self.run_cmd('recover',False,NOOP_SELECT='1');self.assertTrue(self.state().exists() or list((self.base/'run/hypr-remote').glob('stale-*.json')))
 def test_startup_incomplete_workspace_set_cleans_stale_rules_first(self):
  self.run_cmd('on');d=self.desktop();d['workspaces']=[w for w in d['workspaces'] if w.get('id')!=5];self.data.write_text(json.dumps(d));self.run_cmd('startup',False,FAKE_INSTANCE='new',HYPRLAND_INSTANCE_SIGNATURE='new');self.assertFalse(self.fragment().exists());self.assertTrue(self.state().exists());self.assertTrue(list((self.base/'run/hypr-remote').glob('stale-*.json')))
 def test_startup_stale_fragment_removes_rules_without_old_focus(self):
  self.run_cmd('on');self.run_cmd('startup',FAKE_INSTANCE='new',HYPRLAND_INSTANCE_SIGNATURE='new');self.assert_normal();self.assertFalse(self.fragment().exists());self.assertFalse(self.state().exists())
  calls=self.desktop()['calls'];self.assertFalse(any(c[:2]==['dispatch','focuswindow'] for c in calls))
 def test_visible_agent_entry_restores_saved_agent_and_window_focus(self):
  d=self.desktop();d['monitors'][1]['activeWorkspace']=named('agent');d['clients'][0]['workspace']=named('agent');self.data.write_text(json.dumps(d));original=d['monitors']
  self.run_cmd('on');self.assertTrue(all(m['activeWorkspace']['name']!='agent' for m in self.desktop()['monitors']))
  saved=self.state().read_bytes();self.run_cmd('on');self.assertEqual(saved,self.state().read_bytes())
  self.run_cmd('off');self.assert_normal();self.assertEqual(self.desktop()['monitors'],original)
  self.assertTrue(any(c[:2]==['dispatch','focuswindow'] for c in self.desktop()['calls']))
 def test_agent_can_be_selected_remote_and_survives_reload(self):
  self.run_cmd('on')
  self.assertEqual(subprocess.run(['hyprctl','dispatch','hl.dsp.focus({ workspace = "name:agent" })'],env=self.env,check=True,capture_output=True,text=True).stdout.strip(),'ok')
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
 def test_fragment_is_generated_lua_data(self):
  self.run_cmd('on');text=self.fragment().read_text()
  if os.environ.get('HYPR_REQUEST_LOG'):
   with open(os.environ['HYPR_REQUEST_LOG'],'a') as f: f.write(json.dumps({'source':'hypr-remote','remote_fragment':text})+'\n')
  self.assertTrue(text.startswith('-- Generated by hypr-remote.'))
  p=subprocess.run(['lua',str(ROOT/'tests/hypr-lua/fake_eval.lua'),'data',str(self.fragment())],capture_output=True,text=True,check=True)
  rules=[(a['args']['workspace'],a['args']['monitor'],a['args']['persistent'],a['args']['default']) for a in json.loads(p.stdout)]
  self.assertEqual(rules,[(str(i),'DP-1',True,i==1) for i in range(1,10)]+[('name:agent','DP-1',True,False),('name:remote-idle-DP-2','DP-2',True,True),('name:remote-idle-DP-3','DP-3',True,True)])
 def test_hostile_named_workspace_is_quoted_not_executed(self):
  name='x"); os.execute("touch PWNED") --/--batch;y\\]]'
  d=self.desktop();d['workspaces'].append({**named(name),'monitor':'DP-3','windows':1,'ispersistent':False});d['monitors'][2]['activeWorkspace']=named(name);self.data.write_text(json.dumps(d))
  self.run_cmd('on');self.run_cmd('off')
  self.assertEqual(self.desktop()['monitors'][2]['activeWorkspace']['name'],name)
  self.assertFalse((self.base/'PWNED').exists());self.assertFalse(pathlib.Path('PWNED').exists())
  self.assertIn(['dispatch','workspace','name:'+name],self.desktop()['calls'])
  for r in self.desktop()['requests']:
   if r[0] in ('dispatch','eval'): self.assertNotRegex(r[1],r'/|;|\]\]')
  hostile=[r[1] for r in self.desktop()['requests'] if r[0]=='dispatch' and 'PWNED' in r[1]]
  self.assertTrue(hostile);self.assertTrue(all(h.count('"')==2 and '\\034' in h for h in hostile))
 def test_lua_error_reply_fails_loudly(self):
  p=self.run_cmd('on',False,FAIL_AGENT_DISPATCH='1')
  self.assertIn('IPC rejected: eval',p.stderr);self.assertIn('agent move failed',p.stderr)
  self.run_cmd('off');self.assert_normal()
 def test_broken_foreign_state_file_blocks_entry_until_removed(self):
  broken=self.base/'.local/state/hypr-remote/50-broken.lua';broken.parent.mkdir(parents=True,exist_ok=True);broken.write_text('return {\n')
  p=self.run_cmd('on',False);self.assertIn('configuration errors',p.stderr);self.assertTrue(self.state().exists())
  broken.unlink();self.run_cmd('off');self.assert_normal();self.assertFalse(self.state().exists());self.assertFalse(self.fragment().exists())
 def test_only_lua_requests_are_sent(self):
  self.run_cmd('on');self.run_cmd('status');self.run_cmd('off');self.run_cmd('recover')
  reqs=self.desktop()['requests']
  self.assertFalse(any(r[0] in ('keyword','--batch') for r in reqs))
  self.assertTrue(all(r[1].startswith('hl.dsp.') for r in reqs if r[0]=='dispatch'))
  self.assertTrue(any(r[0]=='eval' for r in reqs))
  self.assertFalse(any('legacy' in str(c) or c[:2]==['dispatch','moveworkspacetomonitor'] and ' ' not in c[2] for c in self.desktop()['calls']))
 def load_capture(self):
  d={**json.loads(CAPTURE.read_text()),'clients':[],'activewindow':{},'calls':[],'visible_history':[]};self.data.write_text(json.dumps(d));return d
 def test_real_057_capture_status_on_off(self):
  real=self.load_capture()
  p=self.run_cmd('status');self.assertEqual(p.stdout.splitlines()[0],'normal');self.assertIn('agent → DP-2',p.stdout)
  self.run_cmd('on');d=self.desktop()
  self.assertTrue(all(w['monitor']=='DP-1' for w in d['workspaces'] if 1<=w.get('id',0)<=9))
  for m in d['monitors'][1:]:self.assertEqual(m['activeWorkspace'],named('remote-idle-'+m['name']))
  p=self.run_cmd('status');self.assertEqual(p.stdout.splitlines()[0],'remote');self.assertIn('agent → DP-1',p.stdout)
  self.run_cmd('off');self.assertEqual(self.desktop()['monitors'],real['monitors'])
  self.assertEqual(self.run_cmd('status').stdout.splitlines()[0],'normal');self.assertFalse(self.state().exists());self.assertFalse(self.fragment().exists())
 def test_visible_special_blocks_on_with_or_without_id(self):
  for special in ({'address':'special:scratchpad','type':'special','name':'special:scratchpad'},{'address':'special:scratchpad','id':3,'type':'special','name':'special:scratchpad'}):
   with self.subTest(special=special):
    d=self.load_capture();d['monitors'][1]['specialWorkspace']=special;self.data.write_text(json.dumps(d))
    self.assertEqual(self.run_cmd('status').stdout.splitlines()[0],'normal')
    p=self.run_cmd('on',False);self.assertIn('close visible special workspace',p.stderr)
    self.assertFalse(self.state().exists());self.assertFalse(self.fragment().exists())
    self.assertFalse(any(r[0] in ('dispatch','eval','reload') for r in self.desktop()['requests']))
 def test_malformed_057_descriptors_rejected_before_mutation(self):
  def special(v):return lambda d:d['monitors'][0].__setitem__('specialWorkspace',v)
  def active(v):return lambda d:d['monitors'][0].__setitem__('activeWorkspace',v)
  def agent(**kw):return lambda d:next(w for w in d['workspaces'] if w['name']=='agent').update(kw)
  cases={
   'legacy special id':(special({'id':0,'name':''}),'monitor'),
   'empty special with id':(special({**NO_SPECIAL,'id':0}),'monitor'),
   'empty special missing type':(special({'address':'','name':''}),'monitor'),
   'special without address':(special({'address':'','type':'special','name':'special:x'}),'monitor'),
   'normal in special slot':(special({**numbered(2)}),'monitor'),
   'special fractional id':(special({'address':'special:x','id':1.5,'type':'special','name':'special:x'}),'monitor'),
   'special missing':(lambda d:d['monitors'][0].pop('specialWorkspace'),'monitor'),
   'active string id':(active({**numbered(1),'id':'1'}),'monitor'),
   'active zero id':(active({**numbered(1),'id':0}),'monitor'),
   'active special type':(active({**numbered(1),'type':'special'}),'monitor'),
   'active missing address':(active({'id':1,'type':'normal','name':'1'}),'monitor'),
   'agent string id':(agent(id='x'),'workspace'),
   'agent missing type':(lambda d:next(w for w in d['workspaces'] if w['name']=='agent').pop('type'),'workspace'),
   'duplicate address':(lambda d:d['workspaces'].append({**named('agent'),'monitor':'DP-3','windows':0,'ispersistent':False}),'workspace'),
  }
  for label,(mutate,kind) in cases.items():
   with self.subTest(label):
    d=self.load_capture();mutate(d);self.data.write_text(json.dumps(d))
    for cmd in ('status','on'):
     p=self.run_cmd(cmd,False);self.assertIn(f'malformed {kind} JSON',p.stderr)
    self.assertFalse(self.state().exists());self.assertFalse(self.fragment().exists())
    self.assertFalse(any(r[0] in ('dispatch','eval','reload') for r in self.desktop()['requests']))
if __name__=='__main__': unittest.main()
