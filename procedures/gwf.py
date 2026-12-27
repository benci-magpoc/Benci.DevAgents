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


def dispatch(root, state, op, req):
    root = root.resolve()
    repo = git(root, 'remote', 'get-url', 'origin')
    require('://' not in repo or re.fullmatch(r'https://github.com/[\w.-]+/[\w.-]+', repo),
            'use a credential-free origin')
    workers, queue = state['workers'], state['queue']
    key = req['id']
    if op == 'plan':
        order = plan(req['cards'])
        state['plans'][key] = dict(cards=req['cards'], order=order)
        return order
    if op == 'acquire':
        branch = git(root, 'symbolic-ref', '--short', 'HEAD')
        head = ref(root, branch)
        require(head == req['base'] and branch == req['branch'], 'unexpected checkout')
        require(not git(root, 'status', '--porcelain'), 'working changes need handoff')
        require(key not in workers, 'reserved task')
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
        warnings = []
        for other in workers.values():
            require(other['worker'].casefold() != req['worker'].casefold()
                    and Path(other['root']) != root, 'reserved worker')
            if other['repository'].casefold() == repo.casefold():
                require(other['branch'].casefold() != branch.casefold(), 'reserved branch')
                if req.get('integration'):
                    require(other.get('integration') != req['integration'], 'integration reserved')
                warnings.extend(set(req['paths']) & set(other['paths']))
        workers[key] = dict(req, root=str(root), repository=repo, commit=head, heartbeat=time.time(),
                            changes=[], attempts=0, remote=req.get('remote'), recovery=req['recovery'])
        return sorted(warnings)
    if op in ('heartbeat', 'release', 'check'):
        w = workers[key]
        require(Path(w['root']) == root and repo == w['repository'] and w['owner'] == req['owner']
                and git(root, 'symbolic-ref','--short','HEAD') == w['branch'], 'owner mismatch')
        check_pins(w['pins'])
        w.update(commit=ref(root, w['branch']), heartbeat=time.time(),
                 changes=git(root, 'status', '--porcelain').splitlines(), next=req['next'])
        if op == 'release':
            require(not w['changes'] and w['commit'] == req['expected'], 'handoff changed')
            del workers[key]
        return w
    if op == 'candidate':
        require(key not in queue or queue[key]['state'] != 'integrated', 'completed entry')
        for other_id, other in queue.items():
            if other_id != key and other['state'] != 'integrated':
                require((repo,req['source'],req['target']) !=
                        (other['repository'],other['source'],other['target']), 'existing PR identity')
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
        for qid, item in queue.items():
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
        item.update(state='integrated', result=tip)
        for w in workers.values():
            if w['repository']==repo and w.get('parent')==item['target'] and not w.get('frozen') \
                    and not w['branch'].startswith('archive/') and w['commit']!=tip:
                state['sync'][w['id']] = dict(parent=item['target'], tip=tip, owner=w['owner'],
                                               next='synchronize at safe checkpoint')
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
            require(jobs[key]['request']==req, 'job identity changed')
        else:
            jobs[key] = dict(request=req, state='waiting', reason='awaiting input', attempts=0)
        return jobs[key]
    if op == 'tick':
        job = state['jobs'][key]
        task = job['request']
        if job['state'] == 'waiting':
            job['attempts'] += 1
            p = Path(task['input'])
            if p.is_file():
                ok = sha(p) == task['sha256']
                job.update(state='done' if ok else 'blocked',
                           reason='verified input' if ok else 'identity changed',
                           finished=time.time())
            elif job['attempts'] >= task['limit']:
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
    if a.operation == 'runtime':
        result = runtime(a.root)
    elif a.operation == 'publish':
        result = publish(a.root,req['origin'],req['branch'],req['expected'])
    else:
        state = State(a.database)
        if a.operation == 'watch':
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
