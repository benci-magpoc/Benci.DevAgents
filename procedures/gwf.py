"""GWF-01: local coordination. No background service, credentials or implicit merges."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import time


def require(ok, why):
    if not ok:
        raise ValueError(why)


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def git(root, *args, data=None):
    result = subprocess.run(['git', '--no-optional-locks', '-C', str(root), *args],
                            input=data.encode('utf8') if data else None, capture_output=True,
                            env=dict(os.environ, GIT_TERMINAL_PROMPT='0', GCM_INTERACTIVE='never',
                                     GIT_NO_LAZY_FETCH='1'))
    if result.returncode and args[0]=='update-ref' and b'expected' in result.stderr:
        raise ValueError('expected ref changed')
    require(result.returncode == 0, 'Git refused ' + args[0])
    return result.stdout.decode('utf8').strip()


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def ref(root, name):
    full = 'refs/heads/' + name
    git(root, 'check-ref-format', full)
    return git(root, 'rev-parse', '--verify', full + '^{commit}')


def plan(cards):
    by_id = {c['id']: c for c in cards}
    require(len(by_id) == len(cards) and cards, 'empty or duplicate plan')
    order = []
    pending = set()

    def visit(key):
        require(key in by_id and key not in pending, 'missing prerequisite or cycle ' + key)
        if key in order:
            return
        pending.add(key)
        for dep in by_id[key]['depends']:
            visit(dep)
        pending.remove(key)
        order.append(key)

    for card in cards:
        require(all(card[k] for k in ('repository', 'milestone', 'owner', 'interfaces',
                                      'assets', 'acceptance', 'tests', 'reuse')), 'incomplete plan')
        visit(card['id'])
    return order


def check_pins(pins):
    for path, expected in pins.items():
        require(sha(path) == expected, 'protected input changed ' + str(path))


def ledger(root, key):
    """Check selected records against committed identities and actual proof bytes."""
    base = 'Documentation/Development/'
    path = base + 'Tasks/' + key + '.json'
    require(re.fullmatch(r'[\w.-]+', key), 'bad task')
    task = read(root / path)
    require(task == json.loads(git(root, 'show', 'HEAD:' + path)), 'divergent task ' + key)
    require(task['id'] == key, 'task mismatch')
    for field in ('regression', 'acceptance', 'sourceTest'):
        proof = task[field].get('proof')
        if proof:
            p = (root / proof['file']).resolve()
            require(p.is_relative_to((root / base / 'Evidence').resolve()), 'outside ledger')
            check_pins({p: proof['sha256']})
            receipt = read(p)
            expected = task['commits'][-1] if field == 'sourceTest' else task['integration']['revision']
            require((receipt['task'], receipt['kind'], receipt['result'], receipt['revision']) ==
                    (key, field, task[field]['status'], expected), 'stale proof')
    return task


def included(root, key, target):
    record = ledger(root, key)
    seen = set()
    while record['implementation'] == 'superseded':
        require(record['id'] not in seen, 'successor cycle')
        seen.add(record['id'])
        old = record
        record = ledger(root, old['supersededBy'])
        require(record['acceptance']['status'] == 'accepted', 'unaccepted successor')
        git(root, 'merge-base', '--is-ancestor', old['integration']['revision'],
            record['integration']['revision'])
    require(record['integration']['status'] == 'verified', 'unintegrated prerequisite')
    revision = record['integration']['revision']
    git(root, 'merge-base', '--is-ancestor', revision, target)
    for path in record['paths']:
        git(root, 'diff', '--quiet', revision, target, '--', path)


def runtime(root):
    skill = root / 'Assets/ScriptableObjects/Skills/Skill_ChainLightning.asset'
    scene = root / 'Assets/Scenes/ForgottenExpanseGameplay.unity'
    script = root / 'Assets/Scripts/Combat/ChainLightningExecutor.cs'

    def guid(p):
        require(p.is_file(), 'missing runtime asset')
        match = re.search(r'^guid: ([0-9a-f]{32})$', Path(str(p)+'.meta').read_text(), re.M)
        require(match, 'invalid metadata')
        return match[1]

    controller = root / 'Assets/Scripts/Player/PlayerSkillProgression.cs'
    controller_id = guid(controller)
    script_id = guid(script)
    skill_id = guid(skill)
    scene_id = guid(scene)
    require(len({controller_id, script_id, skill_id, scene_id}) == 4, 'duplicate GUID')
    settings = root / 'ProjectSettings/EditorBuildSettings.asset'
    route = settings.read_text()
    require(re.search(r'enabled: 1\s+path: Assets/Scenes/ForgottenExpanseGameplay\.unity\s+guid: '
                      + scene_id, route), 'build routing missing')
    data = scene.read_text(encoding='utf8')
    components = [c for c in data.split('--- !u!114 &') if
                  'm_Script: {fileID: 11500000, guid: ' + controller_id + ',' in c
                  and '\n  m_Enabled: 1\n' in c.split('--- !u!')[0]]
    require(len(components)==1, 'ambiguous or disabled progression component')
    data = components[0].split('--- !u!')[0]
    catalogs = re.findall(r'^  skillCatalog:\n((?:  - .+\n)+)', data, re.M)
    require(any('fileID: 11400000, guid: ' + skill_id in c for c in catalogs),
            'Chain Lightning absent from skillCatalog')
    files = [skill, script, scene, controller]
    files += [Path(str(p)+'.meta') for p in files]
    return {str(p.relative_to(root)): sha(p) for p in files+[settings]}


def candidate(root, source, target):
    a, b = ref(root, source), ref(root, target)
    tree = git(root, 'merge-tree', '--write-tree', b, a).splitlines()[0]
    return dict(source=source, target=target, head=a, base=b, tree=tree)


def fresh(root, item):
    try:
        return (ref(root, item['source']) == item['head'] and
                ref(root, item['target']) == item['base'])
    except ValueError:
        return False


def signature(item):
    return {k: item[k] for k in ('repository','source','target','head','base','tree','inputs','pins','depends')}


def changed(item, state):
    item.update(state=state, reviewed=False, tested=False, accepted=False)


def proofs_valid(item):
    try:
        for path, expected in item['receipts'].values():
            require(sha(path) == expected, 'receipt changed')
        return True
    except (OSError, ValueError):
        return False


def publish(root, origin, branch, expected, *, fixture=False):
    """Publish an explicitly reviewed new checkpoint. Refuse overwrites."""
    require(git(root,'remote','get-url','--all','origin').splitlines() == [origin] ==
            git(root,'remote','get-url','--push','--all','origin').splitlines(), 'unexpected remote')
    require(not git(root, 'config','--default=false','--bool','remote.origin.mirror') == 'true',
            'mirror prohibited')
    if fixture:
        require(Path(origin).is_absolute() and Path(origin).parent == root.parent, 'fixture only')
    else:
        name = root.name
        require(name in ('Benci.DevAgents','GameAssetStudio','RogueAndExile') and
                origin == 'https://github.com/benci-magpoc/' + name + '.git', 'repository mismatch')
    require(branch.startswith(('feature/', 'archive/', 'milestone/', 'investigation/'))
            and ref(root, branch) == expected, 'unreviewed branch or drift')
    dest = 'refs/heads/' + branch
    for attempt in range(3):
        try:
            old = git(root, 'ls-remote', '--refs', 'origin', dest)
            if not old:
                git(root, 'push', '--no-follow-tags', 'origin', expected + ':' + dest)
                old = git(root, 'ls-remote', '--refs', 'origin', dest)
            require(old.split() == [expected, dest], 'remote collision')
            return expected
        except ValueError:
            if attempt == 2:
                raise
            time.sleep(.25 * 2**attempt)


class State:
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=10)
        self.db.execute('CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, '
                        'at REAL, action TEXT, snapshot TEXT)')

    def apply(self, root, op, request):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            row = self.db.execute('SELECT snapshot FROM events ORDER BY id DESC LIMIT 1').fetchone()
            state = json.loads(row[0]) if row else dict(workers={}, queue={}, jobs={}, sync={},
                                                       evidence={}, plans={}, metrics=[])
            if op == 'status':
                return state
            result = dispatch(root, state, op, request)
            self.db.execute('INSERT INTO events(at,action,snapshot) VALUES(?,?,?)',
                            (time.time(), op, json.dumps(state)))
            return result



def run_gate(root, database, key, mode):
    """Use the paired trusted schema and semantic checker, with an external reservation."""
    gate = Path(__file__).with_name('Test-DevelopmentContinuity.ps1')
    peer=gate.with_name('foundation-peer.txt')
    extra=['-Peer','Benci.DevAgents='+peer.read_text(encoding='utf8').strip()] if (
        peer.exists() and root.name in ('GameAssetStudio','RogueAndExile')) else []
    result = subprocess.run(['pwsh','-NoProfile','-File',str(gate),'-Repository',str(root),
                             '-TaskId',key,'-Mode',mode,*extra], capture_output=True,encoding='utf8',
                            env=dict(os.environ, BENCI_GWF_DATABASE=str(database.resolve())))
    report = json.loads(result.stdout)
    require(not result.returncode and report.get('allowed') and report.get('validator')=='GWF-01',
            str(report.get('errors','scoped gate unavailable')))
    return dict(mode=mode, destination=report['destination'], risks=report['risks'],
                validator=report['validator'])


def route(source, target, production, parent=None):
    if source.startswith('feature/'):
        require(parent and target==parent and target.startswith('milestone/'), 'wrong milestone')
    elif source.startswith('milestone/'):
        require(target=='development','wrong development destination')
    elif source.startswith(('hotfix/', 'release/')):
        require(production in ('main','master') and target==production, 'production authority required')
    elif source.startswith('integration/hotfix-'):
        require(target=='development' or target.startswith('release/'), 'wrong fix destination')
    else:
        raise ValueError('investigation, archive or unclassified source cannot integrate')


def prerequisites(cards):
    """Preserve explicit edges, default to one writer and serial cards in each milestone."""
    last, owners = {}, {}
    for card in cards:
        group = (card['repository'], card['milestone'])
        prior = last.get(group)
        if card.get('parallel'):
            require(card.get('boundary') and prior, 'missing independent boundary')
        else:
            require(owners.setdefault(group,card['owner']) == card['owner'], 'milestone owner changed')
            for dependency in prior or []:
                if dependency not in card['depends']:
                    card['depends'].append(dependency)
        last[group] = (prior if card.get('parallel') else []) + [card['id']]
    return plan(cards)


def select_tests(paths, mandatory, release=False):
    suites = set(mandatory)
    for path in paths:
        if path.startswith(('Documentation/', 'docs/')) or path.endswith('.md'):
            suites.add('documentation')
        elif path.startswith(('Assets/','ProjectSettings/','Packages/')):
            suites.update(('serialized-assets','runtime-registration','impacted-playmode'))
            if path.startswith(('ProjectSettings/','Packages/')) or path.endswith(('.unity','.prefab')):
                suites.add('full-regression')
        elif path.endswith(('.py','.ps1','.cs','.xaml')):
            suites.update(('targeted','impacted-dependencies'))
        else:
            suites.add('full-regression')
    if release:
        suites.add('full-regression')
    return sorted(suites)


def guarded_update(root, parent, parent_tip, child, before, after):
    """Atomic local transaction only. No checked-out destination and no remote writes."""
    require(parent != child and child.startswith(('milestone/','feature/','integration/')),
            'unsafe propagation target')
    require('branch refs/heads/'+child not in git(root,'worktree','list','--porcelain').splitlines(),
            'checked-out branch requires its owner')
    git(root,'merge-base','--is-ancestor',before,after)
    git(root,'merge-base','--is-ancestor',parent_tip,after)
    git(root,'update-ref','--stdin',
        data=f'start\nverify refs/heads/{parent} {parent_tip}\n'
             f'update refs/heads/{child} {after} {before}\nprepare\ncommit\n')


def downstream(state, repo, branch, tip):
    for key, row in state.get('followers',{}).items():
        if (row['repository']!=repo or row['parent']!=branch or row['frozen']
                or row.get('completed') or row['branch'].startswith('archive/')):
            continue
        state['sync'][key]=dict(parent=branch,tip=tip,owner=row['owner'],next='synchronize')


def synchronize(root, state, repo):
    """Drain a bounded dependency chain. Owners handle checked-out or conflicting branches."""
    result = {}
    followers = state.get('followers',{})
    pending = sorted(followers,key=lambda k: followers[k]['parent']!='development')
    for key in pending:
        if key not in state['sync']:
            continue
        row = followers[key]
        if repo != row['repository'] or row['frozen'] or row.get('completed'):
            continue
        if any(k in state['sync'] and f['repository']==repo and f['branch']==row['parent']
               for k,f in followers.items()):
            continue
        child, parent = row['branch'],row['parent']
        job = state['sync'][key]
        try:
            require(not any(w['repository']==repo and child in (w['branch'],w.get('integration'))
                            for w in state['workers'].values()), 'owner checkpoint required')
            require(not any(q['repository']==repo and q['source']==child and
                            q['state']!='integrated' and q.get('stage') for q in state['queue'].values()),
                    'frozen QA candidate')
            before, incoming = ref(root,child),ref(root,parent)
            require(job['tip']==incoming,'parent advanced without verified readback')
            require(before == row['expected'], 'child advanced outside registration')
            fork = git(root,'merge-base',before,incoming)
            if fork != incoming:
                if fork != before:
                    tree = git(root,'merge-tree','--write-tree',before,incoming)
                    after = git(root,'commit-tree',tree,'-p',before,'-p',incoming,
                                '-m','Synchronize '+parent+' into '+child)
                else:
                    after = incoming
                guarded_update(root,parent,incoming,child,before,after)
                row['expected']=after
                for qid,q in state['queue'].items():
                    if q['repository']==repo and q['state']!='integrated' and child in (q['source'],q['target']):
                        changed(q,'rebuild')
                        state.setdefault('refresh',{})[qid]=dict(branch=child,tip=after,
                            next='refresh existing PR, review and combined checks')
                downstream(state,repo,child,after)
                result[key]=after
            else:
                result[key]='current'
            del state['sync'][key]
        except (ValueError, OSError) as exc:
            job.update(next=str(exc),attempts=job.get('attempts',0)+1)
            result[key]=job['next']
    return result


def workflow(root, state, repo, op, req):
    key = req['id']
    if op == 'select-tests':
        git(root,'merge-base','--is-ancestor',req['base'],req['head'])
        paths = git(root,'diff','--name-only',req['base'],req['head']).splitlines()
        return select_tests(paths,req['mandatory'],req.get('release'))
    if op == 'ready':
        cards = state['plans'][key]['cards']
        done = set()
        for card in cards:
            item=state['queue'].get(card['id'],{})
            if (item.get('state')=='integrated' and
                (item['repository'],item['source'],item['target'])==
                (card['repository'],card['branch'],card['milestone'])):
                done.add(card['id'])
        return [c['id'] for c in cards if c['id'] not in done and set(c['depends'])<=done]
    if op == 'follow':
        child,parent=req['branch'],req['parent']
        require((child.startswith('milestone/') and parent=='development') or
                (child.startswith('feature/') and parent.startswith('milestone/')), 'unsafe parent')
        followers = state.setdefault('followers',{})
        require(key not in state['workers'] and key not in followers and not any(f['branch']==child and f['repository']==repo
                                                for f in followers.values()),'already registered')
        require(ref(root,child)==req['expected'] and req['owner'], 'unverified follower')
        ref(root,parent)
        followers[key]=dict(req,repository=repo,frozen=bool(req.get('frozen')))
        if not req.get('frozen'):
            state['sync'][key]=dict(parent=parent,tip=ref(root,parent),owner=req['owner'],
                                    next='initial synchronization')
        return followers[key]
    if op == 'sync':
        return synchronize(root,state,repo)
    if op == 'fix-route':
        fix=state['queue'][req['production']]
        require(fix['repository']==repo and fix['source'].startswith('hotfix/')
                and fix['state']=='integrated', 'production first')
        git(root,'merge-base','--is-ancestor',fix['result'],ref(root,fix['target']))
        targets=['development']+git(root,'branch','--list','--format=%(refname:short)','release/*').splitlines()
        routes = state.setdefault('fixes',{}).setdefault(key,{})
        for target in targets:
            routes.setdefault(target,dict(fix=fix['head'],baseline=ref(root,target),
                                      next='apply accepted fix on separate branch and revalidate'))
        return routes
    raise ValueError('unknown workflow operation')



def dispatch(root, state, op, req):
    root = root.resolve()
    repo = git(root, 'remote', 'get-url', 'origin')
    require('://' not in repo or re.fullmatch(r'https://github.com/[\w.-]+/[\w.-]+', repo),
            'use a credential-free origin')
    workers, queue = state['workers'], state['queue']
    key = req['id']
    if op in ('follow','select-tests','fix-route','ready','sync'):
        return workflow(root,state,repo,op,req)
    if op == 'plan':
        order = prerequisites(req['cards'])
        for c in req['cards']:
            require(c['branch'].startswith('feature/') and c['milestone'].startswith('milestone/'),
                    'invalid plan route')
        if key not in state['plans']:
            taken=set(queue)|set(workers)|{c['id'] for plan in state['plans'].values() for c in plan['cards']}
            require(not taken.intersection(order),'task already assigned')
        require(key not in state['plans'] or state['plans'][key]['cards']==req['cards'], 'plan changed')
        state['plans'][key] = dict(cards=req['cards'], order=order)
        return order
    if op == 'acquire':
        branch = git(root, 'symbolic-ref', '--short', 'HEAD')
        head = ref(root, branch)
        require(head == req['base'] and branch == req['branch'], 'unexpected checkout')
        require(not git(root, 'status', '--porcelain'), 'working changes need handoff')
        require(key not in workers and key not in state.get('followers',{}), 'reserved task')
        require(not req.get('frozen') and req['owner'] and req['worker'], 'missing live writer')
        if req.get('integration'):
            git(root,'check-ref-format','refs/heads/'+req['integration'])
        check_pins(req['pins'])
        if (root/'Documentation/Development/Project.json').exists():
            require(req.get('task') == key, 'registered task required')
        if req.get('task'):
            record = ledger(root, req['task'])
            require(record['branch'] == branch and record['owner'] == req['owner'], 'ledger owner')
            require(record['implementation'] in ('planned','active','interrupted')
                    and record['integration']['status'] == 'pending'
                    and set(req['paths']) == set(record['paths']), 'inactive or changed scope')
            for dep in record['dependsOn']:
                included(root, dep, head)
        if req.get('plan'):
            plan_id=req['plan']
            require(key in workflow(root,state,repo,'ready',dict(id=plan_id)), 'unmet prerequisites')
            card=next(c for c in state['plans'][plan_id]['cards'] if c['id']==key)
            require((card['repository'],card['owner'],card['milestone'],card['branch'])==
                    (repo,req['owner'],req['parent'],branch), 'wrong plan')
        warnings = []
        for other in workers.values():
            require(other['worker'].casefold() != req['worker'].casefold()
                    and Path(other['root']) != root, 'reserved worker')
            if other['repository'].casefold() == repo.casefold():
                require(other['branch'].casefold() != branch.casefold(), 'reserved branch')
                require(not ({v.casefold() for v in (branch,req.get('integration')) if v} &
                             {v.casefold() for v in (other['branch'],other.get('integration')) if v}),
                        'integration reserved')
                warnings.extend(set(req['paths']) & set(other['paths']))
        workers[key] = dict(req, root=str(root), repository=repo, commit=head, heartbeat=time.time(),
                            changes=[], attempts=0, remote=req.get('remote'), recovery=req['recovery'])
        return sorted(warnings)
    if op in ('heartbeat', 'release', 'check','checkpoint'):
        w = workers[key]
        require(Path(w['root']) == root and repo == w['repository'] and w['owner'] == req['owner']
                and git(root, 'symbolic-ref','--short','HEAD') == w['branch'], 'owner mismatch')
        check_pins(w['pins'])
        w.update(commit=ref(root, w['branch']), heartbeat=time.time(),
                 changes=git(root, 'status', '--porcelain').splitlines(), next=req['next'])
        if op == 'checkpoint':
            pending=state['sync'][key]
            require(not w.get('frozen') and not w['changes'] and w['commit']==req['expected']
                    and w['parent']==pending['parent'] and pending['tip']==ref(root,w['parent']),
                    'checkpoint drift')
            git(root,'merge-base','--is-ancestor',pending['tip'],w['commit'])
            del state['sync'][key]
        if op == 'release':
            require(key not in state['sync'],'checkpoint required')
            require(not w['changes'] and w['commit'] == req['expected'], 'handoff changed')
            del workers[key]
        return w
    if op == 'candidate':
        require(key not in queue or queue[key]['state'] != 'integrated', 'completed entry')
        for other_id, other in queue.items():
            if other_id != key and other['state'] != 'integrated':
                require((repo,req['source'],req['target']) !=
                        (other['repository'],other['source'],other['target']), 'existing PR identity')
        entries=[c for plan in state['plans'].values() for c in plan['cards'] if c['id']==key]
        if entries:
            require(len(entries)==1 and entries[0]['repository']==repo
                    and entries[0]['branch']==req['source']
                    and entries[0]['milestone']==req['target']
                    and set(entries[0]['depends'])<=set(req['depends']), 'plan mismatch')
        if (root/'Documentation/Development/Project.json').exists() or req.get('parent'):
            route(req['source'],req['target'],req.get('production'),req.get('parent'))
        c = candidate(root, req['source'], req['target'])
        if req['source'].startswith('hotfix/'):
            require(req['target'] in ('main','master'), 'hotfix must target production')
            require(git(root,'show','-s','--format=%P',c['head']) == c['base'],
                    'hotfix must be a single clean commit on fresh production')
            if git(root, 'branch', '--list', 'development'):
                require(git(root,'merge-base', c['head'], ref(root,'development')) ==
                        git(root,'merge-base', c['base'], ref(root,'development')),
                        'unreleased ancestry')
        check_pins(req['pins'])
        require(req['author'] and req['inputs'] and isinstance(req['depends'], list)
                and key not in req['depends'], 'invalid candidate')
        new = {k: req[k] for k in ('depends','author','pins','inputs')}
        new.update(c, repository=repo)
        if key in queue:
            old = queue[key]
            require(all(old[k] == new[k] for k in ('repository','source','target','author')),
                    'queue identity changed')
            if signature(old) == signature(new) and old['pins'] == new['pins'] and old['depends'] == new['depends']:
                return old
        changed(new, 'review')
        queue[key] = new
        return new
    if op in ('review','verify','stage','accept'):
        item = queue[key]
        require(item['repository'] == repo and item['state'] != 'integrated', 'wrong queue')
        require(fresh(root, item), 'candidate drift')
        check_pins(item['pins'])
        path = Path(req['receipt']).resolve()
        raw = path.read_bytes()
        proof = json.loads(raw.decode('utf-8-sig'))
        require(proof['candidate'] == signature(item) and proof['kind'] == op, 'wrong review inputs')
        item.setdefault('receipts', {})[op] = [str(path),hashlib.sha256(raw).hexdigest()]
        if op == 'review':
            require(proof['role'] == 'Reviewer01' and proof['execution'] != item['author']
                    and proof['execution'] and proof['result'] in ('PASS','FAIL'), 'independent review')
            require(all(f['severity'] in ('critical','major','minor','suggestion')
                        for f in proof['findings']), 'unknown severity')
            bad = [f for f in proof['findings'] if f['severity'] in ('critical','major')]
            item.update(reviewed=proof['result']=='PASS' and not bad, findings=proof['findings'])
            item['state'] = 'reviewed' if item['reviewed'] else 'correct'
            item['next'] = 'verify' if item['reviewed'] else 'author correction and targeted re-review'
        elif op == 'verify':
            item['tested'] = proof['result']=='PASS'
        elif op == 'stage':
            require(proof['build'] and proof['flags'] is not None and proof['dependencies'] is not None,
                    'missing build configuration')
            item.update(stage=proof, accepted=False)
            item['receipts'].pop('accept', None)
        elif op == 'accept':
            require(item['stage']['build'] == proof['build'] and proof['authority']
                    and proof['stageHash'] == item['receipts']['stage'][1], 'staging mismatch')
            item['accepted'] = proof['result']=='accepted'
        return item
    if op == 'next':
        for qid, item in sorted(queue.items(),key=lambda pair: not pair[1]['source'].startswith('hotfix/')):
            if item['repository'] != repo or item['target'] != req['target'] or item['state']=='integrated':
                continue
            if not fresh(root, item):
                changed(item, 'rebuild')
                continue
            if not (item['reviewed'] and item['tested'] and
                    (not item['source'].startswith('milestone/') or item['accepted'])):
                continue
            if not proofs_valid(item):
                changed(item, 'proof drift')
                continue
            if any(queue.get(d, {}).get('state') != 'integrated' for d in item['depends']):
                continue
            try:
                check_pins(item['pins'])
            except (ValueError, OSError):
                changed(item, 'input drift')
                continue
            return dict(id=qid, candidate=signature(item), action='Lead01 host policy and guarded merge')
        return None
    if op == 'readback':
        item = queue[key]
        require(item['repository']==repo and item['tested'] and item['reviewed']
                and (not item['source'].startswith('milestone/') or item['accepted'])
                and all(queue.get(d, {}).get('state') == 'integrated' for d in item['depends']),
                'unverified')
        check_pins(item['pins'])
        require(proofs_valid(item), 'proof drift')
        tip = ref(root, item['target'])
        require(git(root,'show','-s','--format=%P',tip).split()==[item['base'],item['head']]
                and git(root,'rev-parse',tip+'^{tree}')==item['tree'], 'unexpected merge result')
        require(ref(root,item['source'])==item['head'], 'unexpected source')
        require(item['state']!='integrated','duplicate readback')
        item.update(state='integrated', result=tip)
        for fid,row in state.get('followers',{}).items():
            if row['repository']==repo and row['branch']==item['source']:
                row['completed']=True
                state['sync'].pop(fid,None)
            if row['repository']==repo and row['branch']==item['target'] and row['expected']==item['base']:
                row['expected']=tip
        downstream(state,repo,item['target'],tip)
        for other in queue.values():
            if other['repository']==repo and other['state']!='integrated' and not fresh(root,other):
                changed(other,'rebuild')
        for w in workers.values():
            if w['repository']==repo and w.get('parent')==item['target'] and not w.get('frozen') \
                    and not w['branch'].startswith('archive/') and w['commit']!=tip and w['branch']!=item['source']:
                state['sync'][w['id']] = dict(parent=item['target'], tip=tip, owner=w['owner'],
                                               next='synchronize at safe checkpoint')
        item['propagated']=synchronize(root,state,repo)
        return item
    if op == 'evidence':
        fields = ('runtime','dependencies','settings','tests','toolchain','platform','flags','identity')
        fingerprint = digest([repo]+[req[k] for k in fields])
        previous = state['evidence'].get(fingerprint)
        reuse = bool(previous and sha(previous['receipt']) == previous['hash'])
        if not reuse and req.get('receipt'):
            proof = read(req['receipt'])
            require(proof['result']=='PASS' and proof['fingerprint']==fingerprint, 'wrong evidence')
            state['evidence'][fingerprint] = dict(receipt=req['receipt'], hash=sha(req['receipt']))
        result = dict(fingerprint=fingerprint, reuse=reuse,
                      reason='matching verified inputs' if reuse else 'new inputs or absent proof')
        state['metrics'].append(dict(result, seconds=req.get('seconds'), task=key))
        return result
    if op == 'enqueue':
        jobs = state['jobs']
        if key in jobs:
            require(jobs[key].get('repository')==repo, 'wrong job repository')
            require(jobs[key]['request']==req, 'job identity changed')
        else:
            jobs[key] = dict(repository=repo,request=req, state='waiting', reason='awaiting input', attempts=0)
        return jobs[key]
    if op == 'tick':
        job = state['jobs'][key]
        require(job.get('repository')==repo,'wrong job repository')
        task = job['request']
        if job['state'] == 'waiting':
            job['attempts'] += 1
            p = Path(task['input'])
            if task.get('workerTask') in workers:
                job.update(reason='worker reserved')
            elif p.is_file():
                ok = sha(p) == task['sha256']
                job.update(state='done' if ok else 'blocked',
                           reason='verified input' if ok else 'identity changed',
                           finished=time.time())
                if ok and task.get('action')=='sync':
                    job['result']=synchronize(root,state,repo)
                    blocked=[k for k in state['sync'] if
                             (workers.get(k) or state.get('followers',{}).get(k,{})).get('repository')==repo]
                    if blocked:
                        job.pop('finished',None)
                        job.update(state='waiting',reason='pending checkpoints '+','.join(blocked))
            if job['state']=='waiting' and job['attempts'] >= task['limit']:
                job.update(state='blocked', reason='retry limit')
        return job
    raise ValueError('unknown operation')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('operation')
    parser.add_argument('root', type=Path)
    parser.add_argument('database', type=Path)
    parser.add_argument('request', type=Path, nargs='?')
    a = parser.parse_args()
    require(Path(git(a.root, 'rev-parse', '--show-toplevel')).resolve() == a.root.resolve(),
            'expected checkout root')
    require(not a.database.resolve().is_relative_to(a.root.resolve()), 'external state required')
    req = read(a.request) if a.request else {}
    if a.operation not in ('runtime','status'):
        origin=git(a.root,'remote','get-url','origin')
        local_trial=(Path(origin).is_absolute() and Path(origin).parent==a.root.parent
                     and not (a.root/'Documentation/Development/Project.json').exists())
        if not local_trial:
            config=read(Path.home()/'.agents/GWF-01/current.json')
            trusted=Path(config['foundation'])/'procedures'
            require(Path(__file__).resolve()==(trusted/'gwf.py').resolve()
                    and a.root.resolve() in [Path(p) for p in config['workers']]
                    and a.database.resolve()==Path(config['database']) and a.database.is_file()
                    and origin=='https://github.com/benci-magpoc/'+a.root.name+'.git',
                    'use trusted installation and shared database')
            check_pins({trusted/k:h.lower() for k,h in config['pins'].items()})
            require(a.operation!='acquire','use begin')
            if a.operation=='begin':
                require(req['worker']==a.root.resolve().parent.name,'wrong worker')
    if a.operation == 'runtime':
        result = runtime(a.root)
    elif a.operation == 'publish':
        result = publish(a.root,req['origin'],req['branch'],req['expected'])
    else:
        state = State(a.database)
        if a.operation in ('begin','resume','handoff'):
            key=req['id']
            require((a.root/'Documentation/Development/Project.json').is_file(), 'missing contract')
            if a.operation in ('begin','resume'):
                origin=git(a.root,'remote','get-url','origin')
                require(origin=='https://github.com/benci-magpoc/'+a.root.name+'.git',
                        'unverified project origin')
                upstream=req['upstream']
                git(a.root,'check-ref-format','refs/heads/'+upstream)
                snapshot=state.apply(a.root,'status',{})
                branch=git(a.root,'symbolic-ref','--short','HEAD')
                if a.operation=='resume':
                    row=snapshot['workers'][key]
                    require(row['owner']==req['owner'] and Path(row['root'])==a.root.resolve()
                            and row['repository']==origin and row['branch']==branch
                            and row['upstream']==upstream,'wrong resume identity')
                    check_pins(row['pins'])
                else:
                    row=req
                    require(row.get('task')==key and key not in snapshot['workers'] and row['branch']==branch
                            and row['owner']==ledger(a.root,key)['owner']
                            and not any(Path(w['root'])==a.root.resolve() for w in snapshot['workers'].values()),
                            'wrong assignment')
                require(upstream in (row['branch'],row.get('parent'),row.get('production')),
                        'unbound upstream')
                private='refs/gwf/fetch/'+digest([str(a.root.resolve()),key,upstream,req['remote']])
                git(a.root,'fetch','--no-prune','--no-auto-maintenance','--no-tags',
                    '--no-write-fetch-head','--refmap=','origin','refs/heads/'+upstream+':'+private)
                head=git(a.root,'rev-parse','--verify',private)
                require(head==req['remote'], 'refresh assignment from fetched upstream')
                git(a.root,'merge-base','--is-ancestor',head,'HEAD')
            if a.operation=='begin':
                require(req.get('plan') or req['branch'].startswith(('investigation/','hotfix/')),
                        'plan required')
                if req.get('plan'):
                    route(req['branch'],req['parent'],None,req['parent'])
                elif req['branch'].startswith('hotfix/'):
                    require(upstream in ('main','master') and req.get('production')==upstream,
                            'unverified production upstream')
                state.apply(a.root,'acquire',req)
            else:
                state.apply(a.root,'check',req)
            result=run_gate(a.root,a.database,key,'Handoff' if a.operation=='handoff' else 'Preflight')
        elif a.operation == 'watch':
            for _ in range(60):
                result = state.apply(a.root,'tick',req)
                if result['state'] != 'waiting':
                    break
                time.sleep(1)
        else:
            result = state.apply(a.root,a.operation,req)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
