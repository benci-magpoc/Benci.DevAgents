"""Disposable D fixtures. No writes to the installed controller, real workers or separate disks."""
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

proc = Path(__file__).resolve().parents[1]/"procedures"
sys.path.insert(0,str(proc))
import validation_storage as storage
import managed_scratch as scratch
import storage_budget as budget
import job_storage

area = storage.plain(Path(sys.argv[1]))
assert __debug__ and area.name == "Project" and area.drive == "D:"
assert storage.identity(area.parent)["Task"] == "GWF-03G-FIN"
home = area/uuid4().hex
base = home/"CodexValidation"
base.mkdir(parents=True)
storage.CONFIG = dict(storage.CONFIG, ValidationRoot=str(base), LegacyRoots=[],OptionalLegacyRoots=[],
                      ManagementRoot=str(home),ArchiveRoot=str(home/"archive"))
Path(storage.CONFIG["ArchiveRoot"]).mkdir()
for name in ("New-ValidationWorkspace.ps1","Resolve-ValidationStorage.ps1","storage_budget.py"):
    shutil.copyfile(proc/name,home/name)
resolver = home/"Resolve-ValidationStorage.ps1"
text = resolver.read_text()
assert text.count("$parent=$base.Parent") == 1
# The fixture owns a simulated volume boundary inside its existing D grant.
resolver.write_text(text.replace("$parent=$base.Parent", "$parent=if ($base.FullName -ne $config.ValidationRoot) {$base.Parent}"))
(home/"ValidationStorage.json").write_text(json.dumps(storage.CONFIG))
owner = "Test-Producer"
head = subprocess.check_output(["git","-C",proc,"rev-parse","HEAD"], text=True).strip()
task = "Synthetic-Job"
managed = home/".agents/GWF-01"
managed.mkdir(parents=True)
db = managed/"copy.db"
state = dict(workers={},lead={},handoffs={},sync={})
with sqlite3.connect(db) as con:
    con.execute("create table events (id integer primary key, snapshot text)")
    con.execute("insert into events(snapshot) values(?)",(json.dumps(state),))
(managed/"current.json").write_text(json.dumps(dict(database=str(db))))
refuse = TestCase().assertRaises
physical = scratch.system_proof


def fixture():
    run = uuid4().hex
    output = subprocess.check_output(["pwsh","-NoProfile","-NonInteractive","-Command",
        "& '"+str(home/"New-ValidationWorkspace.ps1").replace("'","''")+"' -Source '"+
        str(proc.parent).replace("'","''")+"' -TaskId "+task+" -AssignmentOwner "+owner+
        " -EstimatedBytes 1048576 -AdmissionId "+run+" | ConvertTo-Json -Compress"],text=True)
    root = Path(json.loads(output)["Workspace"])
    assert root == base/run and storage.identity(root)["ScratchPolicy"] == scratch.POLICY
    backup = home/"replicas"/run
    backup.mkdir(parents=True)
    names = []
    for i in range(2):
        name = "generated-"+uuid4().hex+".tmp"
        names.append(name)
        payload = bytes([i+1])*8192
        for folder in (root/"Scratch",backup):
            with (folder/name).open("xb") as f:
                f.write(payload)
    for cls in ("Project","Review","Builds","Evidence"):
        (root/cls/"keep").write_bytes(b"protected")
    with refuse(ValueError):
        physical(root,backup,storage.identity(root))
    tag = scratch.classify(run,owner,head,backup,names)
    with sqlite3.connect(db) as con:
        state["handoffs"][task] = dict(gate=dict(mode="Handoff",validator="GWF-01"),
            worker=dict(commit=head),released=dict(owner=owner,commit=head,id=task,
            recovery=str(root/"Evidence"),changes=[]))
        con.execute("insert into events(snapshot) values(?)",(json.dumps(state),))
    return root,backup,names,tag


def finish(root):
    assert root.parent == base and storage.plain(root) == root
    with patch.object(sys,"argv",["validation_storage.py","complete",str(root),
                                  "--revision",head,"--confirm-inactive"]):
        from contextlib import redirect_stdout
        from io import StringIO
        with redirect_stdout(StringIO()):
            storage.main()


def isolated(root, backup, marker):
    assert root.parent == base and backup == home/"replicas"/root.name
    return "simulated-independent-physical-device"


with patch.object(Path,"home",return_value=home), patch.object(storage,"processes",return_value=[]), \
        patch.object(scratch,"system_proof",side_effect=isolated):
    for cycle in range(2):
        root,backup,names,tag = fixture()
        target = root/"Scratch"/names[0]
        before = storage.manifest(backup)
        with refuse(FileNotFoundError):
            job_storage.preview(root.name,owner,tag)
        with patch.object(storage,"processes",return_value=[root.name+" writer"]):
            with refuse(ValueError):
                finish(root)
        assert not (root/"COMPLETE.json").exists()
        (root/"stage.lock").write_bytes(b"starting")
        with refuse(ValueError):
            finish(root)
        (root/"stage.lock").write_bytes(b"finished")
        with sqlite3.connect(db) as con:
            state["workers"][task] = dict(recovery=str(root/"Evidence"))
            con.execute("insert into events(snapshot) values(?)",(json.dumps(state),))
        with refuse(ValueError):
            finish(root)
        assert not (root/"COMPLETE.json").exists() and budget.inventory(base)["ReservedBytes"] > 0
        with sqlite3.connect(db) as con:
            state["workers"].clear()
            con.execute("insert into events(snapshot) values(?)",(json.dumps(state),))
        with patch.object(scratch,"system_proof",side_effect=physical), refuse(ValueError):
            finish(root)
        assert set(job_storage.preview(root.name,owner,tag)["files"]) == set(names)
        with refuse(ValueError):
            job_storage.preview(root.name,"stranger",tag)
        with refuse(ValueError):
            scratch.root_for("../"+root.name,owner)
        # Recovery controls and non-scratch classes never become targets.
        extra = root/"Scratch"/"important.cs"
        extra.write_bytes(b"preserve")
        with refuse(ValueError):
            finish(root)
        extra.rename(root/"Project/important.cs")
        with target.open("rb"), refuse(OSError):
            finish(root)
        assert storage.manifest(backup) == before and all((root/"Scratch"/n).exists() for n in names)
        with patch.object(scratch,"system_proof",side_effect=physical), refuse(ValueError):
            finish(root)
        if cycle:
            with patch.object(scratch,"dispose",side_effect=OSError("simulated crash")), refuse(OSError):
                finish(root)
            with refuse(ValueError):
                finish(root)
            assert (root/"scratch-release.pending").exists() and target.exists()
            print("PASS interruption holds original set and journal")
            break
        finish(root)
        finish(root)
        assert not list((root/"Scratch").iterdir()) and storage.manifest(backup)==before
        assert all((root/cls/"keep").read_bytes()==b"protected" for cls in ("Project","Review","Builds","Evidence"))
        assert (root/"Project/important.cs").read_bytes()==b"preserve"
        assert json.loads((root/"scratch-release.json").read_bytes())["bytes"]==16384
        print("PASS automatic complete, two exclusive handles, 16384 to zero, retained replica and protected files")
    root,backup,names,tag = fixture()
    (backup/names[0]).write_bytes(b"wrong recovery")
    with refuse(ValueError):
        finish(root)
    assert len(list((root/"Scratch").iterdir()))==2
    root,backup,names,tag = fixture()
    os.link(root/"Scratch"/names[1],root/"Project"/"linked")
    with refuse(ValueError):
        finish(root)
    assert len(list((root/"Scratch").iterdir()))==2
    root,backup,names,tag = fixture()
    (root/"Scratch"/names[0]).write_bytes(b"other")
    with refuse(ValueError):
        finish(root)
    assert len(list((root/"Scratch").iterdir()))==2
    root,backup,names,tag = fixture()
    real = scratch.dispose
    calls = []
    def fail_second(*args):
        calls.append(args[0])
        if len(calls)==2:
            raise OSError("second disposition")
        return real(*args)
    with patch.object(scratch,"dispose",side_effect=fail_second), refuse(OSError):
        finish(root)
    assert len(calls)==3 and calls[0]==calls[2] and len(list((root/"Scratch").iterdir()))==2
    root,backup,names,tag = fixture()
    late = root/"Scratch"/names[0]
    actual = scratch.locked
    def inject(*args,**kwargs):
        if args[1] == late:
            Path(str(late)+":unexpected").write_bytes(b"unique")
        return actual(*args,**kwargs)
    with patch.object(scratch,"locked",side_effect=inject), refuse(ValueError):
        finish(root)
    assert len(list((root/"Scratch").iterdir()))==2
    print("PASS second disposition rollback and late alternate stream")
    root,backup,names,tag = fixture()
    with sqlite3.connect(db) as con:
        state["handoffs"].clear()
        con.execute("insert into events(snapshot) values(?)",(json.dumps(state),))
    with refuse(ValueError):
        finish(root)
    assert not (root/"COMPLETE.json").exists()
    with sqlite3.connect(db) as con:
        state["handoffs"][task] = dict(gate=dict(mode="Handoff",validator="GWF-01"),
            worker=dict(commit=head),released=dict(owner=owner,commit=head,id=task,
            recovery=str(root/"Evidence"),changes=[]))
        con.execute("insert into events(snapshot) values(?)",(json.dumps(state),))
    with patch.object(scratch,"system_proof",side_effect=physical), refuse(ValueError):
        finish(root)
    assert budget.inventory(base)["ReservedBytes"] == 0
    print("PASS wrong owner/root, same drive, registry, writer, stage, lock, extra content, recovery, links, drift")
    print("Simulated physical separation and liveness. Real NTFS payloads, admission, seals, SHA-256 and dispositions.")
