import importlib.util
from importlib.machinery import SourceFileLoader
import pathlib
import unittest
import os
import subprocess

PATH = pathlib.Path(__file__).resolve().parents[2] / 'private_dot_local/bin/executable_tmux-agent-dock'

class DockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if PATH.exists():
            spec = importlib.util.spec_from_loader('dock', SourceFileLoader('dock', str(PATH)))
            cls.dock = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cls.dock)

    def result(self, agents, available=True):
        self.assertTrue(PATH.exists(), 'agent status adapter has not been implemented')
        return self.dock.indicators(agents, {'%1':'@1', '%2':'@1', '%3':'@2'}, available)

    def test_mixed_window_retains_waiting_and_working_counts(self):
        p,w,total = self.result([
            {'tmuxPane':'%1','status':'waiting','agentType':'claude','attentionType':'permission'},
            {'tmuxPane':'%2','status':'working','agentType':'codex'}])
        self.assertEqual(w['@1'], '!1 ●1')
        self.assertEqual(p['%1'], ('waiting', 'Claude ! approval'))
        self.assertIn('1 need you', total)

    def test_grouped_views_and_duplicate_sessions_count_pane_once(self):
        a={'tmuxPane':'%1','status':'working','agentType':'codex'}
        p,w,total=self.result([a,a])
        self.assertEqual(w['@1'], '●1')
        self.assertIn('1 working',total)

    def test_waiting_wins_over_conflicting_idle_records(self):
        p,w,total=self.result([
            {'tmuxPane':'%1','status':'waiting','agentType':'codex','attentionType':'question'},
            {'tmuxPane':'%1','status':'idle','agentType':'codex'}])
        self.assertEqual(p['%1'], ('waiting','Codex ! question'))

    def test_dead_panes_are_not_counted(self):
        p,w,total=self.result([{'tmuxPane':'%99','status':'waiting','agentType':'codex'}])
        self.assertEqual(total,'')
        self.assertEqual(w['@1'],'')

    def test_offline_clears_old_state_and_is_visible(self):
        p,w,total=self.result([],False)
        self.assertEqual(p['%1'], ('',''))
        self.assertEqual(w['@1'],'')
        self.assertIn('offline',total)

    def test_idle_is_distinct_from_attention(self):
        p,w,total=self.result([{'tmuxPane':'%3','status':'idle','agentType':'codex'}])
        self.assertEqual(w['@2'],'○1')
        self.assertEqual(p['%3'], ('idle','Codex ○ idle'))

    def test_untrusted_labels_and_unknown_status_are_not_rendered(self):
        p,w,total=self.result([{'tmuxPane':'%1','status':'invented','agentType':'#[run=bad]'}])
        self.assertEqual(p['%1'], ('unknown','Agent ? unknown'))
        self.assertEqual(w['@1'],'?1')

    def test_process_identity_rejects_reused_pane_numbers(self):
        self.assertTrue(PATH.exists())
        agent={'tmuxPane':'%1', 'pid':os.getpid()}
        self.assertEqual(self.dock.verified_agents([agent], {'%1':os.getpid()}), [agent])
        self.assertEqual(self.dock.verified_agents([agent], {'%1':999999999}), [])
        self.assertFalse(self.dock.belongs_to_pane(999999999,os.getpid()))
        child=subprocess.Popen(['sleep','10'])
        try:
            self.assertTrue(self.dock.belongs_to_pane(child.pid,os.getpid()))
        finally:
            child.terminate();child.wait(timeout=2)

if __name__=='__main__':
    unittest.main()
