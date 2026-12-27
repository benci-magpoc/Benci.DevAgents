"""Run with python -I -B tests/test_gwf.py <fresh validation Project>."""
import concurrent.futures
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time
import unittest

CLI = Path(__file__).resolve().parents[1] / 'procedures/gwf.py'
api = runpy.run_path(str(CLI))
git, sha, State = (api[k] for k in ('git', 'sha', 'State'))
BASE = Path(sys.argv.pop(1)).resolve()


class Trial(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(dir=BASE))
        self.root = self.d/'source'
        self.root.mkdir()
        self.db = self.d/'local.db'
        self.origin = self.d/'remote.git'
        self.pin = self.d/'qa'
        self.pin.write_text('frozen')
        self.pins = {str(self.pin):sha(self.pin)}
        self.g('init','-q','-b','main')
        self.g('config','user.email','fixture@example.invalid')
        self.g('config','user.name','Fixture')
        self.g('remote','add','origin',str(self.origin))
        self.commit(self.root, 'common','one\nmiddle\nlast\n')
        self.base = self.g('rev-parse','HEAD')
        self.g('branch','development')

    def g(self,*args):
        return git(self.root,*args)

    def commit(self,p,file,data):
        (p/file).parent.mkdir(parents=True,exist_ok=True)
        (p/file).write_text(data)
        git(p,'add','--',file)
        git(p,'commit','-qm','fixture','--',file)
        return git(p,'rev-parse','HEAD')

    def call(self,op,key='A',root=None,**req):
        return State(self.db).apply(root or self.root,op,dict(req,id=key))

    def candidate(self,source,target,key='A',deps=None):
        return self.call('candidate',key,source=source,target=target,author='writer',
                         depends=deps or [],inputs='fixture',pins=self.pins)

    def proof(self,item,kind,key='A',**fields):
        receipt=self.d/(key+kind+'.json')
        receipt.write_text(json.dumps(dict(fields,kind=kind,candidate=api['signature'](item))))
        return self.call(kind,key,receipt=str(receipt))

    def approve(self,item,key='A'):
        self.proof(item,'review',key,role='Reviewer01',execution='separate-fixture',
                   findings=[{'severity':'minor'}], result='PASS')
        self.proof(item,'verify',key,result='PASS')

    def merge(self,item):
        # Guard both refs in one local transaction. Never touch a host or a checked-out target.
        self.assertNotIn('branch refs/heads/'+item['target']+'\n',self.g('worktree','list','--porcelain')+'\n')
        tip = self.g('commit-tree',item['tree'],'-p',item['base'],'-p',item['head'],'-m','trial')
        git(self.root,'update-ref','--stdin',data='start\nverify refs/heads/{source} {head}\n'
            'update refs/heads/{target} '.format(**item)+tip+' '+item['base']+'\nprepare\ncommit\n')
        return self.call('readback')['result']

    def acquire(self,p,branch,key,worker):
        return self.call('acquire',key,p,branch=branch,base=self.base,pins=self.pins,
                         owner=key,worker=worker,next='commit',recovery='trial',
                         paths=['common'],parent='development')

    def test_two_writers_shared_file_and_reuse(self):
        a,b = self.d/'developer1',self.d/'developer2'
        for p in (a,b):
            self.g('worktree','add','-q','-b','feature/'+p.name,str(p))
        def start(p):
            return self.acquire(p,'feature/'+p.name,p.name,p.name)
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(start,(a,b))),[[],['common']])
        with self.assertRaises(ValueError):
            self.acquire(a,'feature/'+a.name,'competitor','unused')
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            tips=list(pool.map(lambda p:self.commit(p,'common',
                'two\nmiddle\nlast\n' if p==a else 'one\nmiddle\nend\n'),(a,b)))
        self.assertNotEqual(*tips)
        self.assertEqual(self.pin.read_text(),'frozen')
        self.pin.write_text('changed')
        with self.assertRaises(ValueError):
            self.call('check',a.name,a,owner=a.name,next='wait')
        self.pin.write_text('frozen')
        self.call('release',a.name,a,owner=a.name,next='park',expected=tips[0])
        git(a,'switch','-qc','feature/reuse',self.base)
        self.acquire(a,'feature/reuse','C',a.name)
        item=self.candidate('feature/'+a.name,'development')
        self.approve(item)
        self.merge(item)
        self.assertIn(b.name,self.call('status')['sync'])
        with self.assertRaises(ValueError):
            self.call('checkpoint',b.name,b,owner=b.name,next='verify',expected=tips[1])
        self.call('enqueue','pending',action='sync',input=str(self.pin),sha256=sha(self.pin),limit=3)
        self.assertEqual(self.call('tick','pending')['state'],'waiting')
        git(b,'merge','--no-edit','development')
        self.call('checkpoint',b.name,b,owner=b.name,next='verify',expected=git(b,'rev-parse','HEAD'))
        self.assertEqual(self.call('tick','pending')['state'],'waiting')
        git(a,'merge','--no-edit','development')
        self.call('checkpoint','C',a,owner='C',next='verify',expected=git(a,'rev-parse','HEAD'))
        self.assertEqual(self.call('tick','pending')['state'],'done')

    def test_review_queue_drift_and_conflict(self):
        self.g('switch','-qc','feature/one')
        self.commit(self.root,'common','new\n')
        self.g('branch','feature/blocked',self.base)
        first=self.candidate('feature/blocked','development','blocked',['missing'])
        with self.assertRaisesRegex(ValueError,'existing PR'):
            self.candidate('feature/blocked','development','bypass')
        self.approve(first,'blocked')
        item=self.candidate('feature/one','development')
        with self.assertRaises(ValueError):
            self.proof(item,'review',role='Reviewer01',execution='writer',findings=[],result='PASS')
        self.proof(item,'review',role='Reviewer01',execution='fixture',findings=[{'severity':'major'}],result='FAIL')
        self.assertIsNone(self.call('next',target='development'))
        self.commit(self.root,'fix','corrected')
        with self.assertRaises(ValueError):
            self.approve(item)
        item=self.candidate('feature/one','development')
        self.approve(item)
        self.assertEqual(self.call('next',target='development')['id'],'A')
        self.g('switch','-qc','conflict','development')
        other=self.commit(self.root,'common','conflict\n')
        self.g('update-ref','refs/heads/development',other,self.base)
        self.assertIsNone(self.call('next',target='development'))
        with self.assertRaisesRegex(ValueError, 'expected ref changed'):
            self.merge(item)
        with self.assertRaises(ValueError):
            self.candidate('feature/one','development')
        self.assertEqual(self.g('rev-parse','development'),other)

    def test_stage_and_hotfix(self):
        self.g('switch','-q','development')
        self.commit(self.root,'unreleased','future')
        self.g('branch','release/test')
        self.g('switch','-qc','hotfix/issue','main')
        fix=self.commit(self.root,'fix','production change')
        self.g('branch','hotfix/bad','development')
        with self.assertRaisesRegex(ValueError,'ancestry'):
            self.candidate('hotfix/bad','main','bad')
        prod=self.candidate('hotfix/issue','main')
        self.approve(prod)
        merged=self.merge(prod)
        fixes=self.call('fix-route','issue',production='A')
        self.assertEqual(set(fixes),{'development','release/test'})
        self.assertNotIn('unreleased',self.g('ls-tree','--name-only',merged))
        self.g('switch','-qc','milestone/repair','development')
        self.g('cherry-pick',fix)
        stage=self.candidate('milestone/repair','development','B')
        self.approve(stage,'B')
        self.assertIsNone(self.call('next',target='development'))
        self.proof(stage,'stage','B',build='qa',dependencies=[merged],flags={'frozen':True})
        self.proof(stage,'accept','B',stageHash=sha(self.d/'Bstage.json'),build='qa',authority='fixture',result='accepted')
        self.assertEqual(self.call('next',target='development')['id'],'B')
        self.g('switch','-q','release/test')
        self.g('cherry-pick',fix)
        self.assertEqual(self.g('show','release/test:fix'),'production change')

    def test_outage_reconnect(self):
        self.g('branch','feature/checkpoint')
        args=(self.root,str(self.origin),'feature/checkpoint',self.base)
        with self.assertRaises(ValueError):
            api['publish'](*args,fixture=True)
        self.origin.mkdir()
        git(self.origin,'init','--bare','-q')
        for _ in range(2):
            self.assertEqual(api['publish'](*args,fixture=True),self.base)
        self.assertEqual(len(git(self.origin,'show-ref').splitlines()),1)
        self.g('remote','set-url','--push','origin',str(self.origin))
        self.g('remote','set-url','--push','--add','origin',str(self.d/'other'))
        with self.assertRaisesRegex(ValueError,'unexpected remote'):
            api['publish'](*args,fixture=True)

    def test_watch_restart(self):
        self.pin.unlink()
        req=dict(id='wake',input=str(self.pin),sha256=next(iter(self.pins.values())),limit=10)
        self.call('enqueue','wake',**{k:v for k,v in req.items() if k!='id'})
        self.assertEqual(self.call('tick','wake')['state'],'waiting')
        request=self.d/'request.json'
        request.write_text(json.dumps(req))
        job=subprocess.Popen([sys.executable,'-I','-B',str(CLI),'watch',str(self.root),str(self.db),
                              str(request)],stdout=subprocess.PIPE,text=True)
        time.sleep(1.3)
        self.pin.write_text('frozen')
        result=json.loads(job.communicate(timeout=15)[0])
        self.assertEqual(result['state'],'done')
        self.assertEqual(result,self.call('tick','wake'))

    def test_catalog_evidence(self):
        for i,asset in enumerate(['ScriptableObjects/Skills/Skill_ChainLightning.asset','Scripts/Combat/ChainLightningExecutor.cs',
                      'Scripts/Player/PlayerSkillProgression.cs','Scenes/ForgottenExpanseGameplay.unity']):
            p=self.root/'Assets'/asset
            p.parent.mkdir(parents=True)
            p.write_text('source')
            Path(str(p)+'.meta').write_text('guid: '+'abcd'[i]*32)
        component = '--- !u!114 &1\n  m_Enabled: 1\n  m_Script: {fileID: 11500000, guid: '+'c'*32+', type: 3}\n'
        p.write_text(component+'  skillCatalog:\n  - {fileID: 11400000, guid: '+'a'*32+'}\n')
        (self.root/'ProjectSettings').mkdir()
        (self.root/'ProjectSettings/EditorBuildSettings.asset').write_text(
            'enabled: 1\n path: Assets/Scenes/ForgottenExpanseGameplay.unity\n guid: '+'d'*32)
        inputs=dict(runtime=api['runtime'](self.root),dependencies=['v1'],settings={},tests='unit',
                    toolchain='test',platform='local',flags={},identity='fixture')
        p.write_text(component+'  skillCatalog: []\n  definition: {fileID: 11400000, guid: '+'a'*32+'}\n')
        with self.assertRaises(ValueError):
            api['runtime'](self.root)
        key=self.call('evidence',**inputs)['fingerprint']
        receipt=self.d/'receipt.json'
        receipt.write_text(json.dumps(dict(fingerprint=key,result='PASS')))
        self.call('evidence',receipt=str(receipt),**inputs)
        self.assertTrue(self.call('evidence',**inputs)['reuse'])
        inputs['dependencies']=['v2']
        self.assertFalse(self.call('evidence',**inputs)['reuse'])

    def test_receipt_drift(self):
        self.g('branch','feature/solo')
        item=self.candidate('feature/solo','development')
        self.approve(item)
        (self.d/'Areview.json').write_text('{}')
        self.assertIsNone(self.call('next',target='development'))
        self.assertEqual(self.call('status')['queue']['A']['state'],'proof drift')

    def test_ledger_pin_on_windows(self):
        file='Documentation/Development/Evidence/Trial.json'
        proof=dict(task='Trial',kind='sourceTest',revision=self.base,result='passed')
        self.commit(self.root,file,json.dumps(proof))
        record=dict(id='Trial',commits=[self.base],regression={},acceptance={},
                    sourceTest=dict(status='passed',proof=dict(file=file,sha256=sha(self.root/file))))
        self.commit(self.root,'Documentation/Development/Tasks/Trial.json',json.dumps(record))
        self.assertEqual(api['ledger'](self.root,'Trial'),record)
        (self.root/file).write_text('{}')
        with self.assertRaisesRegex(ValueError,'protected input changed'):
            api['ledger'](self.root,'Trial')

    def test_planning(self):
        card=dict(repository='a',milestone='m',owner='dev',interfaces=['i'],assets=['a'],
                  acceptance='test',tests=['unit'],reuse='existing')
        one,two=dict(card,id='one',depends=[]),dict(card,id='two',depends=['one'])
        self.assertEqual(api['plan']([two,one]),['one','two'])
        with self.assertRaises(ValueError):
            api['plan']([two])
        one['depends']=['two']
        with self.assertRaises(ValueError):
            api['plan']([one,two])



    def test_propagation(self):
        for branch,parent in [('milestone/m','development'),('feature/s','milestone/m')]:
            self.g('branch',branch)
            self.call('follow',branch,branch=branch,parent=parent,expected=self.base,owner='lead')
        self.g('switch','-qc','milestone/a')
        self.commit(self.root,'a.py','a')
        item=self.candidate('milestone/a','development')
        self.approve(item)
        stage=self.proof(item,'stage',build='frozen',flags=[],dependencies=[])
        self.proof(item,'accept',build='frozen',stageHash=stage['receipts']['stage'][1],
                   authority='fixture',result='accepted')
        self.candidate('feature/s','milestone/m','existing')
        tip=self.merge(item)
        self.assertEqual(self.g('rev-parse','feature/s'),tip)
        self.assertEqual(self.call('status')['queue']['existing']['state'],'rebuild')
        self.assertEqual(self.call('sync'),{})
        self.assertIn('targeted',self.call('select-tests',base=self.base,head=tip,mandatory=[]))
        with self.assertRaises(ValueError):
            api['route']('investigation/x','development',None)

    def test_automatic_checkpoint(self):
        self.g('worktree','add','-qb','feature/x',str(self.d/'worker'))
        self.acquire(self.d/'worker','feature/x','W','Developer')
        self.call('enqueue','wait',workerTask='W',input=str(self.pin),sha256=sha(self.pin),
                  action='sync',limit=25)
        req=self.d/'watch.json'
        req.write_text('{"id":"wait"}')
        with subprocess.Popen([sys.executable,'-I','-B',str(CLI),'watch',str(self.root),
                               str(self.db),str(req)],stdout=subprocess.PIPE) as child:
            for i in range(100):
                if self.call('status')['jobs']['wait']['reason']=='worker reserved':
                    break
                time.sleep(.1)
            self.assertLess(i,99)
            self.call('release','W',self.d/'worker',owner='W',next='done',expected=self.base)
            result=json.loads(child.communicate(timeout=30)[0])
        self.assertEqual(result['state'],'done')
        self.assertEqual(self.call('tick','wait'),result)

    def test_scoped_gate(self):
        anchor=self.base
        doc='Documentation/Development/'
        base=self.commit(self.root,doc+'Project.json',json.dumps(dict(version=1,name='Trial',
            anchor=anchor,destination='main',rejections=[],initiatives=['Guard existing work'])))
        for key in ['ONE-01','TWO-02']:
            branch='feature/'+key
            p=self.d/key
            self.g('worktree','add','-qb',branch,str(p),base)
            record=dict(version=1,id=key,owner=key,objective='Branch-local edits',criteria='Targeted checks',
                branch=branch,baseline=base,dependsOn=[],requires=[],paths=['common'],
                implementation='planned',preservation='working-copy',commits=[],localFiles={},
                integration=dict(status='pending'),sourceTest=dict(status='not-run'),
                regression=dict(status='not-run'),acceptance=dict(status='pending'),
                pending=['Verify branch'],next='Write code')
            start=self.commit(p,doc+'Tasks/'+key+'.json',json.dumps(record))
            self.call('acquire',key,p,branch=branch,base=start,pins=self.pins,task=key,worker=key,
                      owner=key,next='implement',paths=['common'],recovery='fixture')
        one,two=self.d/'ONE-01',self.d/'TWO-02'
        (two/'common').write_text('other\n')
        prior=subprocess.run(['pwsh','-NoProfile','-File',str(CLI.with_name('Test-DevelopmentContinuity.ps1')),
            '-Mode','Preflight','-TaskId',one.name,'-Repository',str(one)],capture_output=True)
        self.assertFalse(json.loads(prior.stdout)['allowed'])
        report=api['run_gate'](one,self.db,one.name,'Preflight')
        self.assertTrue(report['risks'])
        self.commit(one,'common','mine\n')
        self.commit(two,'common','other\n')
        for p in [one,two]:
            self.call('check',p.name,p,owner=p.name,next='verify')
            api['run_gate'](p,self.db,p.name,'Preflight')
        with self.assertRaisesRegex(ValueError,'merge-tree'):
            api['candidate'](one,'feature/ONE-01','feature/TWO-02')
        self.pin.write_text('tampered')
        with self.assertRaisesRegex(ValueError,'protected'):
            api['run_gate'](one,self.db,one.name,'Preflight')

    def test_serial_plan(self):
        card=dict(repository='repo',milestone='milestone/a',interfaces=['api'],assets=['data'],
                  owner='team',tests=['unit'],acceptance='review',reuse='fixture')
        cards=[dict(card,id=x,branch='feature/'+x,depends=[]) for x in 'ABC']
        cards[2]['milestone']='milestone/c'
        self.call('plan',cards=cards)
        self.assertEqual(self.call('ready'),['A','C'])
        with self.assertRaisesRegex(ValueError,'already assigned'):
            self.call('plan','second',cards=cards)
        with self.assertRaisesRegex(ValueError,'plan mismatch'):
            self.candidate('feature/A','milestone/a')



if __name__=='__main__':
    unittest.main(verbosity=2)
