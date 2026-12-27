"""Use python -I -B tests/test_gwf_merge.py <admitted validation Project>."""
from pathlib import Path
import json
import sqlite3
import runpy
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

base=Path(sys.argv.pop(1))
api=runpy.run_path(str(Path(__file__).resolve().parents[1]/'procedures/gwf_merge.py'))
run,reserve=api['run'],api['reserve']


class Host:
    puts=0
    refused=False
    drift=False
    lost=False

    def tips(self):
        return ('head','other' if self.drift else 'base')

    def rebuild(self,tips):
        return dict(tree='tested',scopeMatches=True,base=tips[1])

    def policy(self):
        if self.refused:
            raise ValueError('policy')

    def merge(self):
        self.puts+=1
        if self.lost:
            raise TimeoutError()
        return dict(merged=True,sha='result')

    def reconcile(self,expected):
        if self.refused:
            raise ValueError('unexpected result')
        return dict(sha='result')


class Trial(unittest.TestCase):
    def setUp(self):
        self.db=Path(tempfile.mkdtemp(dir=base))/'registry.db'
        self.host=Host()
        self.ticket=dict(writer='Lead01',name='Trial',origin='url',number=1,head='head',
                       base='base',source='feature/x',target='milestone/x',tree='tested',
                       objects='verification',pins={},candidate='x',prerequisites={})
        proof=self.db.parent/'proof'
        proof.write_bytes(b'fixture')
        pin=[str(proof),api['digest'](proof.read_bytes())]
        item=dict(self.ticket,repository='url',state='reviewed',reviewed=True,tested=True,
                  depends=[],receipts=dict(review=pin,verify=pin))
        self.con=sqlite3.connect(self.db)
        self.con.execute('create table events(id integer primary key,at real,action text,snapshot text)')
        self.con.execute('insert into events(snapshot) values(?)',
                         (json.dumps(dict(queue=dict(x=item),workers={})),))
        self.con.commit()

    def latest(self):
        return json.loads(self.con.execute('select snapshot from events order by id desc limit 1').fetchone()[0])

    def tearDown(self):
        self.con.close()

    def test_serialized(self):
        def writer(_):
            try:
                return bool(reserve(self.db,self.ticket))
            except ValueError:
                return False
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(writer,range(2))),1)

    def test_drift(self):
        self.host.policy=lambda: setattr(self.host,'drift',True)
        self.assertEqual(run(self.db,self.ticket,self.host)['state'],'refresh')
        self.assertFalse(self.latest()['queue']['x']['reviewed'])
        self.assertEqual(self.host.puts,0)

    def test_lost_response(self):
        self.host.lost=True
        self.assertEqual(run(self.db,self.ticket,self.host)['state'],'verified')
        self.assertFalse(self.latest()['workers'])
        self.assertEqual(self.host.puts,1)

    def test_hold_and_read_only_recovery(self):
        self.host.policy=lambda: setattr(self.host,'refused',True)
        with self.assertRaises(ValueError):
            run(self.db,self.ticket,self.host)
        self.assertTrue(self.latest()['workers'])
        with self.assertRaises(ValueError):
            run(self.db,self.ticket,self.host)
        self.host.refused=False
        self.assertEqual(run(self.db,self.ticket,self.host,True)['state'],'verified')
        self.assertEqual(self.host.puts,1)


    def test_github_adapter(self):
        from unittest.mock import patch
        ticket=dict(self.ticket,name='Benci.DevAgents',head='a'*40,base='b'*40,tree='c'*40,
                    origin='https://github.com/benci-magpoc/Benci.DevAgents.git',
                    objects=str(self.db.parent),blobs={'tested':'d'*40})
        remote='benci-magpoc/Benci.DevAgents'
        def fake_git(repo,*args):
            if args[0]=='show':
                return ticket['base']+' '+ticket['head']
            if args[0]=='rev-parse':
                return ticket['tree'] if args[1].endswith('^{tree}') else 'd'*40
            return ''
        tip='e'*40
        sent=[]
        def provider(path,body=None):
            if path=='':return dict(permissions={'push':True},allow_merge_commit=True,archived=False)
            if path=='/graphql':
                return dict(data=dict(repository=dict(pullRequest=dict(reviewDecision=None,
                    mergeStateStatus='CLEAN',headRefOid=ticket['head'],baseRefOid=ticket['base']))))
            if '/check-runs?' in path:return dict(total_count=0,check_runs=[])
            if '/status?' in path:return dict(state='success',statuses=[])
            if path=='/pulls/1':
                return dict(state='closed' if sent else 'open',merged=bool(sent),merge_commit_sha=tip,
                            draft=False,mergeable=True,mergeable_state='clean',
                            head=dict(repo=dict(full_name=remote),ref=ticket['source'],sha=ticket['head']),
                            base=dict(repo=dict(full_name=remote),ref=ticket['target'],sha=ticket['base']))
            self.assertEqual(path,'/pulls/1/merge')
            self.assertEqual(body,dict(sha=ticket['head'],merge_method='merge'))
            sent.append(body)
            return dict(merged=True,sha=tip)
        cls=api['GitHub']
        with patch.dict(cls.__init__.__globals__,git=fake_git), patch('subprocess.check_output',
                return_value='password=fixture\n'):
            adapter=cls(ticket)
            adapter.api=provider
            adapter.tips=lambda:(ticket['head'],tip)
            adapter.policy()
            response=adapter.merge()
            self.assertEqual(adapter.reconcile(response['sha'])['sha'],tip)
            self.assertEqual(len(sent),1)
            adapter.tips=lambda:(ticket['head'],'unexpected')
            with self.assertRaisesRegex(ValueError,'drift'):
                adapter.reconcile(tip)

    def test_policy_hold(self):
        self.host.refused=True
        with self.assertRaises(ValueError):
            run(self.db,self.ticket,self.host)
        self.assertFalse(self.latest()['workers'])
        self.assertEqual(self.host.puts,0)


if __name__=='__main__':
    unittest.main(verbosity=2)
