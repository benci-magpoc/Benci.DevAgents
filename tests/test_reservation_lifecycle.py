"""Windows fixtures only. All state and retained test artifacts live below the supplied D Project."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid

source = Path(__file__).resolve().parents[1]/"procedures"
project = Path(sys.argv[1]).resolve(strict=True)
assert project.drive.upper() == "D:" and project.name == "Project"
folder = project/("capacity-" + uuid.uuid4().hex)
folder.mkdir()
code, base, mgmt = folder/"procedures", folder/"CodexValidation", folder/"Management"
for p in (code, base, mgmt):
    p.mkdir()
for name in ("storage_budget.py", "reservation_lifecycle.py", "validation_storage.py",
             "job_storage.py", "managed_scratch.py", "Sync-ValidationReservations.ps1",
             "New-ValidationWorkspace.ps1", "Invoke-StorageLead.ps1", "Resolve-ValidationStorage.ps1"):
    shutil.copyfile(source/name, code/name)
config = json.loads((source/"ValidationStorage.json").read_bytes())
config.update(ValidationRoot=str(base), ManagementRoot=str(mgmt), ArchiveRoot=str(folder/"Archive"))
(code/"ValidationStorage.json").write_text(json.dumps(config))
sys.path.insert(0, str(code))
import reservation_lifecycle as life
import storage_budget as budget
assert life.BASE == base
account = os.environ["USERDOMAIN"] + "\\" + os.environ["USERNAME"]
state = dict(workers={}, lead={}, handoffs={}, sync={})
life.snapshot = lambda: state
life.storage.processes = lambda: []
owner = "FixtureOwner"
revision = "a"*40


def save(file, data):
    with file.open("x") as stream:
        json.dump(data, stream)


def create(task, stage=b"", legacy=False):
    root = base/uuid.uuid4().hex
    root.mkdir()
    for kind in budget.CLASSES:
        (root/kind).mkdir()
    marker = dict(Task=task, InitialState="Active", Owner=account, Run=root.name,
                  ValidationRoot=str(base), EstimatedBytes=1048576, CleanupAuthorized=False,
                  CreatedUtc=datetime.now(timezone.utc).isoformat(), OutputKind="Project")
    if not legacy:
        marker.update(Layout=2, AssignmentOwner=owner, CapacityPolicy="capacity-v1")
        (root/"stage.lock").write_bytes(stage)
    save(root/"ACTIVE.json", marker)
    (root/"Builds"/"retained.bin").write_bytes(b"r"*8192)
    (root/"Evidence"/"proof.txt").write_bytes(b"proof")
    return root


def deliver(root, task):
    row = dict(root=str(project), branch="feature/fixture", id=task, commit=revision, owner=owner, recovery=str(root/"Evidence"), changes=[])
    state["handoffs"][task] = dict(worker=row, released=row, gate=dict(mode="Handoff", validator="GWF-01"))


def plan(root, reason):
    for attempt in range(6):
        token = life.activity(root)
        time.sleep(1.1)
        if token == life.activity(root):
            break
    else:
        raise AssertionError("unstable test fixture")
    m = life.read(root/"ACTIVE.json")
    return {root.name:dict(run=root.name, marker=life.digest(root/"ACTIVE.json"), owner=account,
                           peak=m["EstimatedBytes"], task=m["Task"], reason=reason,
                           reviewer="FixtureReview", decision="verified fixture", activity=token)}


def held(root, plans=None):
    assert life.sync(plans, apply=True)[root.name].startswith("hold")
    assert budget.reservation(root, set())["Remaining"] > 0


def close(root, plans=None):
    before = {f:life.digest(f) for f in life.storage.files(root)}
    preview = life.sync(plans)[root.name]
    assert preview.startswith("eligible"), (root, preview)
    assert budget.reservation(root, set())
    result = life.sync(plans, apply=True)[root.name]
    assert result.startswith("closed"), (root, result)
    assert life.sync(plans, apply=True)[root.name] == "already closed"
    assert not budget.reservation(root, set())
    assert before == {f:life.digest(f) for f in life.storage.files(root)}


r = create("review", b"finished")
deliver(r, "review")
state["lead"]["review"] = dict(root=str(project), state="review", owner=owner, retained=dict(head=revision))
state["workers"]["other"] = dict(recovery=str(r/"Evidence"/"other"))
held(r)
state["workers"].clear()
state["sync"]["review"] = True
held(r)
state["sync"].clear()
life.storage.processes = lambda: [r.name+" python 111"]
held(r)
life.storage.processes = lambda: []
with (r/"stage.lock").open("rb"):
    held(r)
state["lead"]["review"]["retained"]["head"] = "f"*40
held(r)
state["lead"]["review"]["retained"]["head"] = revision
close(r)
assert budget.inventory(base)["Classes"]["Builds"] == 8192
assert budget.inventory(base)["ReservedBytes"] == 0
print("Released Handoff awaiting review, live references, stage and worker exclusion, retained bytes PASS")

for status in ("queued", "blocked", "withdrawn"):
    r = create(status)
    state["lead"][status] = dict(owner=owner, state=status, at=time.time(), root=str(project) if status == "withdrawn" else None, execution=None)
    invalid = plan(r, "reviewed")
    invalid[r.name]["reviewer"] = ""
    held(r, invalid)
    close(r)
    retry = create(status)
    held(retry)
    state["lead"][status].update(state="running", execution="worker")
    held(retry)
print("Queue, withdrawal, fresh run identity and execution safeguards PASS")

for reason in ("cancelled", "abandoned", "reviewed"):
    r = create(reason, legacy=True)
    rows = plan(r, reason)
    assert r.name not in life.sync(None)
    wrong = {r.name:dict(rows[r.name], marker="0"*64)}
    held(r, wrong)
    (r/"Evidence"/"new").write_bytes(b"additional")
    held(r, rows)
    close(r, plan(r, reason))
print("Three reviewed dispositions, changed activity and stale plans PASS")

r = create("crash", b"starting")
deliver(r, "crash")
held(r)
r = create("torn")
deliver(r, "torn")
budget.capacity_file(r).write_bytes(b"{")
held(r)
assert budget.reservation(r, set())["Uncertain"]
for control in ("PAUSED", "INTERRUPTED", "Evidence/runner", "Evidence/attempts"):
    task = "pause-" + Path(control).name
    r = create(task)
    deliver(r, task)
    (r/control).touch()
    held(r)
r = create("lost")
state["lead"]["lost"] = dict(state="interrupted", owner=owner)
held(r)
r = create("legacy", legacy=True)
lock = r/"Project"/"Temp"/"UnityLockfile"
lock.parent.mkdir()
lock.touch()
rows = plan(r, "reviewed")
with lock.open("rb"):
    held(r, rows)
close(r, plan(r, "reviewed"))
print("Interrupted launch, damaged disposition, unresolved execution and inactive lock PASS")

r = create("parent", legacy=True)
child = r/"Project"/"CodexValidation"/uuid.uuid4().hex
(child/"Project").mkdir(parents=True)
(child/"Evidence").mkdir()
marker = life.read(r/"ACTIVE.json")
marker.update(Run=child.name, ValidationRoot=str(child.parent), EstimatedBytes=4096)
save(child/"ACTIVE.json", marker)
save(r/"Project"/(".validation-part-"+child.name+".json"),
     dict(Root=str(child.parent), Run=child.name, ParentRun=r.name, Bytes=4096))
rows = plan(r, "reviewed")
held(r, rows)
rows[r.name]["fixtures"] = life.fixture_proof(r)
life.storage.processes = lambda: [child.name+" python 222"]
held(r, rows)
life.storage.processes = lambda: []
close(r, rows)
result = subprocess.check_output([sys.executable, "-I", "-B", code/"storage_budget.py", child, "--parent"])
assert json.loads(result) is None
print("Reviewed nested fixture, child liveness and ancestor readmission block PASS")

r = create("saved")
save(r/"COMPLETE.json", dict(task="saved", run=r.name, marker=life.digest(r/"ACTIVE.json"),
     owner=account, evidence={"proof":True}, revision=revision))
assert budget.reservation(r, set()) is None
r = create("isolated")
deliver(r, "isolated")
home = folder/"profile"
pointer = home/".agents"/"GWF-01"
pointer.mkdir(parents=True)
db = folder/"fixture.sqlite"
with sqlite3.connect(db) as con:
    con.execute("create table events(id integer, snapshot text)")
    con.execute("insert into events values(1,?)", (json.dumps(state),))
save(pointer/"current.json", dict(database=str(db)))
env = dict(os.environ, USERPROFILE=str(home))
script = r"""
$ErrorActionPreference='Stop'
foreach ($file in Get-ChildItem -LiteralPath . -Filter *.ps1) {
    $null=[scriptblock]::Create([IO.File]::ReadAllText($file.FullName))
}
$rows=& .\Sync-ValidationReservations.ps1 -Apply
if ($rows[$env:TEST_RUN] -ne 'closed released') { throw ($rows | ConvertTo-Json) }
"""
env["TEST_RUN"] = r.name
subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-Command", script],
               env=env, cwd=code, check=True)
assert not budget.reservation(r, set())
print("Completion and fresh PowerShell process with private SQLite snapshot PASS")
print("Preserved fixtures", folder)

# A synthetic enclosing job receives partition markers. The outer real job is never a test grant.
outer = create("enclosing")
inner = outer/"Project"/"CodexValidation"
inner.mkdir()
newcode = folder/"creator"
newcode.mkdir()
for path in code.iterdir():
    if path.is_file() and path.suffix != ".json":
        shutil.copyfile(path, newcode/path.name)
config.update(ValidationRoot=str(inner))
save(newcode/"ValidationStorage.json", config)
first, second = uuid.uuid4().hex, uuid.uuid4().hex
env.update(FIRST=first, SECOND=second, CHILD=str(inner))
create_script = r"""
$ErrorActionPreference='Stop'
$params=@{TaskId='replay';Source=$PWD.Path;EstimatedBytes=65536;AssignmentOwner='FixtureOwner';Role='ReviewPackage'}
$one=& .\New-ValidationWorkspace.ps1 @params -AdmissionId $env:FIRST
if ($one.Workspace -ne (Join-Path $env:CHILD $env:FIRST)) {throw 'wrong first'}
$again=& .\New-ValidationWorkspace.ps1 @params -AdmissionId $env:FIRST
if ($one.Workspace -ne $again.Workspace) {throw 'duplicated'}
try {
    $null=& .\New-ValidationWorkspace.ps1 @params -AdmissionId $env:SECOND
    throw 'duplicate accepted'
} catch {if ($_ -notmatch 'Task already admitted') {throw}}
Write-Output "Duplicate rejected"
"""
def shell(body):
    subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-Command", body],
                   env=env, cwd=newcode, check=True)


shell(create_script)
state["lead"]["replay"] = dict(state="queued", owner=owner, at=time.time(), execution=None, root=None)
with sqlite3.connect(db) as con:
    con.execute("insert into events values(2,?)", (json.dumps(state),))
shell(r"""
$ErrorActionPreference='Stop'
$params=@{TaskId='replay';Source=$PWD.Path;EstimatedBytes=65536;AssignmentOwner='FixtureOwner';Role='ReviewPackage'}
$two=& .\New-ValidationWorkspace.ps1 @params -AdmissionId $env:SECOND
if ($two.Workspace -ne (Join-Path $env:CHILD $env:SECOND)) {throw 'fresh admission required'}
$inventory=& .\Resolve-ValidationStorage.ps1 -Action Status
if ($inventory.Reservations.Count -ne 1 -or $inventory.Reservations[0].Run -cne $env:SECOND) {throw 'wrong grants'}
try {
    $null=& .\Resolve-ValidationStorage.ps1 -Action Reuse -Run $env:FIRST -TaskId replay -AssignmentOwner FixtureOwner -EstimatedBytes 65536
    throw 'parked run reused'
} catch {if ($_ -match 'parked run reused') {throw}}
Write-Output 'Old run rejected'
""")
print("Duplicate admission, auto-park on next admission, stale Reuse refused, fresh grant PASS")
