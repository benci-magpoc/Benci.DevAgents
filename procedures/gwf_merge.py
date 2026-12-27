"""Lead01 serialized integration on this machine. The host guards only the head."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import time
import urllib.request
import uuid


def check(value, why):
    if not value:
        raise ValueError(why)


def read(path):
    return json.loads(Path(path).read_bytes())


def digest(data):
    return hashlib.sha256(data).hexdigest()


def git(repo, *args):
    result = subprocess.run(['git','--no-optional-locks','--no-replace-objects','-C',str(repo),*args],
                            env=dict(os.environ,GCM_INTERACTIVE='never',GIT_TERMINAL_PROMPT='0'),
                            capture_output=True)
    check(not result.returncode, 'Git refused '+args[0])
    return result.stdout.decode('utf8').strip()


def key_for(ticket):
    return ticket['origin']+'#'+ticket['target']


@contextmanager
def transaction(db, action):
    con = sqlite3.connect(Path(db).resolve().as_uri()+'?mode=rw',uri=True,timeout=15)
    try:
        con.execute('BEGIN IMMEDIATE')
        row = con.execute('SELECT snapshot FROM events ORDER BY id DESC LIMIT 1').fetchone()
        check(row,'uninitialized registry')
        state = json.loads(row[0])
        state.setdefault('integrations',{})
        yield state
        con.execute('INSERT INTO events(at,action,snapshot) VALUES(?,?,?)',
                    (time.time(),action,json.dumps(state)))
        con.commit()
    finally:
        con.close()


def verified_inputs(ticket, state):
    for path,expected in ticket['pins'].items():
        check(Path(path).is_absolute() and digest(Path(path).read_bytes())==expected,'input drift')
    for ref,tip in ticket['prerequisites'].items():
        prior=state['integrations'].get(ref,{})
        check(prior.get('state')=='verified' and prior['result']['sha']==tip,'dependency not verified')
    if 'candidate' in ticket:
        item=state['queue'][ticket['candidate']]
        check(item['repository']==ticket['origin'] and
              all(item[k]==ticket[k] for k in ('head','base','source','target','tree')),
              'candidate identity drift')
        check(item['reviewed'] and item['tested'] and item['state']=='reviewed'
              and (not item['source'].startswith('milestone/') or item['accepted'])
              and all(state['queue'][k]['state']=='integrated' for k in item['depends']),
              'candidate not ready')
        required={'verify','review'}
        if item['source'].startswith('milestone/'):
            required.update(('stage','accept'))
        check(required<=item['receipts'].keys(),'missing candidate evidence')
        for path,h in [*item['pins'].items(),*item['receipts'].values()]:
            check(digest(Path(path).read_bytes())==h,'queue evidence drift')
    else:
        raise ValueError('a reviewed queue candidate is required')


def reserve(db,ticket):
    check(ticket['writer']=='Lead01','only Lead01 integrates')
    key=key_for(ticket)
    token='merge-'+uuid.uuid4().hex
    with transaction(db,'reserve destination') as state:
        last=state['integrations'].get(key,{})
        check(last.get('state') not in ('checking','submitted','investigate'),'reconcile prior request')
        check(last.get('state')!='verified' or last['ticket']['number']!=ticket['number'],'already integrated')
        verified_inputs(ticket,state)
        for row in state['workers'].values():
            if row['repository'].casefold()==ticket['origin'].casefold():
                check(not {ticket['source'].casefold(),ticket['target'].casefold()}.intersection(
                    v.casefold() for v in (row['branch'],row.get('integration')) if v),'reserved writer')
        state['workers'][token]=dict(id=token,worker=token,repository=ticket['origin'],
            branch=ticket['source'],integration=ticket['target'],owner='Lead01',
            root=ticket['objects'],paths=[],heartbeat=time.time(),commit=ticket['head'],
            pins=ticket['pins'],next='verify host',base=ticket['base'],remote=ticket['head'],
            recovery=key,attempts=0,changes=[])
        state['integrations'][key]=dict(token=token,state='checking',ticket=ticket)
    return token


def transition(db,ticket,token,stage,info):
    with transaction(db,'integration '+stage) as state:
        current=state['integrations'][key_for(ticket)]
        check(current['token']==token and current['ticket']==ticket and
              token in state['workers'],'reservation changed')
        if stage in ('blocked','refresh','submitted'):
            check(current['state']=='checking','cannot release a submitted request')
        if stage=='submitted':
            check(current['state']=='checking','request already submitted')
            verified_inputs(ticket,state)
        if stage=='refresh':
            check(current['state']=='checking','submission needs reconciliation')
            if 'candidate' in ticket:
                state['queue'][ticket['candidate']].update(state='rebuild',tested=False,
                                                          reviewed=False,accepted=False)
        current.update(state=stage,result=info)
        state['workers'][token].update(next=stage,heartbeat=time.time())
        if stage in ('verified','refresh','blocked'):
            del state['workers'][token]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None


class GitHub:
    def __init__(self,ticket):
        self.t=ticket
        self.repo=Path(ticket['objects'])
        name=ticket['name']
        check(name in ('Benci.DevAgents',)
              and ticket['origin']=='https://github.com/benci-magpoc/'+name+'.git','unknown origin')
        check(type(ticket['number']) is int and ticket['number']>0,'invalid PR')
        check(self.repo.is_absolute() and not git(self.repo,'remote'),'use dedicated verification repository')
        for k in ('head','base','tree'):
            check(re.fullmatch('[a-f0-9]{40}',ticket[k]),'invalid SHA')
        for k in ('source','target'):
            git(self.repo,'check-ref-format','refs/heads/'+ticket[k])
        if 'candidate' in ticket:
            check((ticket['source'].startswith('feature/') and ticket['target'].startswith('milestone/'))
                  or (ticket['source'].startswith(('milestone/','integration/hotfix-'))
                      and ticket['target']=='development'),'unsupported route or release')
        self.name='benci-magpoc/'+name
        self.pull_path='/pulls/'+str(ticket['number'])
        self.opener=urllib.request.build_opener(NoRedirect)
        data=subprocess.check_output(['git','credential','fill'],
             input='url='+ticket['origin']+'\n\n',text=True,
             env=dict(os.environ,GCM_INTERACTIVE='never',GIT_TERMINAL_PROMPT='0'))
        self.secret=dict(v.split('=',1) for v in data.splitlines() if '=' in v)['password']

    def api(self,path,body=None):
        url='https://api.github.com'+('/graphql' if path=='/graphql' else '/repos/'+self.name+path)
        req=urllib.request.Request(url,headers={'Authorization':'Bearer '+self.secret,
            'Content-Type':'application/json','User-Agent':'GWF-01'},method='PUT' if path.endswith('/merge')
            else ('POST' if body else 'GET'),data=json.dumps(body).encode() if body else None)
        with self.opener.open(req,timeout=30) as result:
            return json.load(result)

    def pull(self):
        pr=self.api(self.pull_path)
        for k,ref in [('head','source'),('base','target')]:
            check(pr[k]['repo']['full_name']==self.name and pr[k]['ref']==self.t[ref],'PR retargeted')
        return pr

    def tips(self):
        refs=['refs/heads/'+self.t[k] for k in ('source','target')]
        found={b:h for h,b in (v.split() for v in git(self.repo,'ls-remote','--refs',
               self.t['origin'],*refs).splitlines())}
        return (found.get(refs[0]),found.get(refs[1]))

    def fetch(self):
        t=self.t
        refs=['refs/heads/'+t[k] for k in ('target','source')]
        git(self.repo,'fetch','--no-prune','--no-auto-maintenance','--no-tags',
            '--no-write-fetch-head','--refmap=',t['origin'],*refs)

    def rebuild(self,tips):
        head,base=tips
        check(head and base,'missing branch')
        self.fetch()
        tree=git(self.repo,'merge-tree','--write-tree',base,head).splitlines()[0]
        changed=git(self.repo,'diff','--name-only',self.t['tree'],tree).splitlines()
        paths=git(self.repo,'diff','--name-only',base,tree).splitlines()
        check(paths,'empty change')
        blobs={p:git(self.repo,'rev-parse',tree+':'+p) for p in paths}
        return dict(head=head,base=base,tree=tree,blobs=blobs,changed=changed,
                    scopeMatches=blobs==self.t['blobs'],next='refresh exact review and affected checks')

    def policy(self):
        t=self.t
        meta=self.api('')
        check(meta['permissions']['push'] and meta['allow_merge_commit'] and not meta['archived'],
              'merge unavailable')
        if 'candidate' not in t:
            check(not self.api('/actions/workflows')['total_count'] and not self.api('/hooks')
                  and not self.api('/deployments?per_page=1'),'trigger change')
        query='query($n:String!,$id:Int!){repository(owner:"benci-magpoc",name:$n){pullRequest(number:$id){reviewDecision headRefOid baseRefOid mergeStateStatus}}}'
        pr=self.api('/graphql',dict(query=query,variables=dict(n=t['name'],id=t['number'])))['data']['repository']['pullRequest']
        check(pr['reviewDecision'] in (None,'APPROVED') and pr['mergeStateStatus']=='CLEAN'
              and (pr['headRefOid'],pr['baseRefOid'])==(t['head'],t['base']),'policy or review hold')
        runs=self.api('/commits/'+t['head']+'/check-runs?per_page=100')
        check(len(runs['check_runs'])==runs['total_count'] and all(
            v['conclusion'] in ('success','skipped','neutral') for v in runs['check_runs']),'checks incomplete')
        status=self.api('/commits/'+t['head']+'/status?per_page=100')
        check(status['state']=='success' or ('candidate' in t and not status['total_count']),'status hold')
        if 'candidate' not in t:
            check(any(x['context']=='gwf-01/transfer-integrity' and x['state']=='success'
                      for x in status['statuses']),'transfer check missing')
        pr=self.pull()
        check(pr['state']=='open' and not pr['draft'] and pr['mergeable']
              and pr['mergeable_state']=='clean' and
              (pr['head']['sha'],pr['base']['sha'])==(t['head'],t['base']),'PR changed or unavailable')

    def merge(self):
        return self.api(self.pull_path+'/merge',dict(sha=self.t['head'],merge_method='merge'))

    def reconcile(self,expected):
        pr=self.pull()
        check(pr['merged'] and pr['head']['sha']==self.t['head'],'unconfirmed merge')
        tip=pr['merge_commit_sha']
        check(tip and (not expected or expected==tip),'unexpected host result')
        check(self.tips()==(self.t['head'],tip),'destination or source drift after merge')
        self.fetch()
        check(git(self.repo,'show','-s','--format=%P',tip).split()==[self.t['base'],self.t['head']],
              'unexpected parents')
        check(git(self.repo,'rev-parse',tip+'^{tree}')==self.t['tree'],'unexpected combined tree')
        for path,oid in self.t['blobs'].items():
            check(git(self.repo,'rev-parse',tip+':'+path)==oid,'content mismatch')
        check(self.tips()==(self.t['head'],tip),'branch changed during readback')
        return dict(sha=tip,tree=self.t['tree'],parents=[self.t['base'],self.t['head']],
                    files=self.t['blobs'],verified=time.time())

def run(db,t,host,recover=False):
    if recover:
        with transaction(db,'reconcile only') as state:
            current=state['integrations'][key_for(t)]
            check(current['state'] in ('submitted','investigate') and current['ticket']==t,
                  'no matching uncertain result')
            token=current['token']
            expected=current.get('result',{}).get('expected')
    else:
        token=reserve(db,t)
        pair=(t['head'],t['base'])
        try:
            tips=host.tips()
            built=host.rebuild(tips)
            if tips!=pair:
                transition(db,t,token,'refresh',built)
                return dict(state='refresh',result=built)
            check(built['tree']==t['tree'] and built['scopeMatches'],'untested tree or scope')
            try:
                host.policy()
            except Exception:
                tips=host.tips()
                if tips==pair:
                    raise
            else:
                tips=host.tips()
            if tips!=pair:
                built=host.rebuild(tips)
                transition(db,t,token,'refresh',built)
                return dict(state='refresh',result=built)
            transition(db,t,token,'submitted',dict(at=time.time()))
        except Exception as err:
            transition(db,t,token,'blocked',dict(error=type(err).__name__))
            raise
        expected=None
        try:
            result=host.merge()
            if result.get('merged'):
                expected=result['sha']
        except Exception:
            # A timeout can follow a successful mutation. Only read the provider now.
            pass
    try:
        actual=host.reconcile(expected)
        transition(db,t,token,'verified',actual)
        return dict(state='verified',result=actual)
    except Exception as err:
        transition(db,t,token,'investigate',dict(error=type(err).__name__,expected=expected))
        raise


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['integrate','reconcile'])
    parser.add_argument('ticket',type=Path)
    args=parser.parse_args()
    cfg=read(Path.home()/'.agents/GWF-01/current.json')
    ticket=read(args.ticket)
    print(json.dumps(run(cfg['database'],ticket,GitHub(ticket),args.mode=='reconcile')))
