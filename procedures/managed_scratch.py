"""One completed, producer-classified run. No traversal or user-selected deletion root."""
import ctypes as c
from ctypes import wintypes as w
from contextlib import ExitStack
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import validation_storage as storage
from job_storage import only_stream
from storage_budget import UNSAFE

check = storage.check
POLICY = "reproducible-scratch-v1"
NAME = re.compile(r"generated-[a-f0-9]{32}\.tmp")
kernel = c.WinDLL("kernel32", use_last_error=True)
openfile = kernel.CreateFileW
openfile.argtypes = [w.LPCWSTR,w.DWORD,w.DWORD,w.LPVOID,w.DWORD,w.DWORD,w.HANDLE]
openfile.restype = w.HANDLE
dispose = kernel.SetFileInformationByHandle
dispose.argtypes = [w.HANDLE,c.c_int,w.LPVOID,w.DWORD]
dispose.restype = w.BOOL


def root_for(run, owner):
    check(re.fullmatch("[a-f0-9]{32}", run), "run identity")
    root = storage.plain(Path(storage.CONFIG["ValidationRoot"])/run)
    marker = storage.identity(root)
    check(root.drive.upper() == "D:" and marker.get("Layout") == 2
          and marker.get("ScratchPolicy") == POLICY and marker.get("AssignmentOwner") == owner
          and owner and marker["OutputKind"] == "Project"
          and Path(marker["ValidationRoot"]) == root.parent, "unmanaged or unowned")
    return root, marker


def system_proof(root, backup, marker):
    """A pre-existing private recovery copy. Never select a fallback or create a replica."""
    check(re.fullmatch("[A-Z]:", backup.drive) and backup.drive not in ("C:", "D:", "E:")
          and backup == Path(backup.anchor)/"ScratchRecovery"/root.name, "backup location")
    script = r"""
$ErrorActionPreference='Stop'
$me=[Security.Principal.WindowsIdentity]::GetCurrent()
$ids=@($me.User.Value,'S-1-5-18','S-1-5-32-544')
$disk=@()
foreach($letter in 'D',$env:GWF_RECOVERY[0]){
    $volume=Get-Volume -DriveLetter $letter
    $device=Get-Partition -DriveLetter $letter|Get-Disk
    if ($volume.FileSystem -ne 'NTFS' -or $volume.HealthStatus -ne 'Healthy' -or
        $device.HealthStatus -ne 'Healthy' -or !$device.UniqueId -or
        $device.BusType -notin 'NVMe','SATA','USB','SAS','ATA') {throw 'unverified storage'}
    $disk+=@($device)
}
if ($disk.Count -ne 2 -or $disk[0].Number -eq $disk[1].Number -or
    $disk[0].UniqueId -eq $disk[1].UniqueId) {throw 'physical separation required'}
foreach($folder in $env:GWF_RECOVERY,$env:GWF_SCRATCH) {
    foreach($file in @($folder)+@(Get-ChildItem -Force -LiteralPath $folder|ForEach-Object FullName)){
        $acl=Get-Acl -LiteralPath $file
        if($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $me.User.Value){throw 'foreign owner'}
        foreach($rule in $acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])){
            if($rule.AccessControlType -eq 'Allow' -and $rule.IdentityReference.Value -notin $ids -and
               ($folder -eq $env:GWF_RECOVERY -or ($rule.FileSystemRights -band 0xD0156))) {
                throw 'untrusted access'
            }
        }
    }
}
@{owner=$me.Name;disk=$disk[1].UniqueId;volume=(Get-Volume -DriveLetter $env:GWF_RECOVERY[0]).UniqueId}|ConvertTo-Json -Compress
"""
    result = subprocess.run(["pwsh","-NoProfile","-NonInteractive","-Command",script],
                            env=dict(os.environ,GWF_RECOVERY=str(backup),GWF_SCRATCH=str(root/"Scratch")),
                            capture_output=True, text=True, timeout=45, check=True)
    data = json.loads(result.stdout)
    check(data["owner"] == marker["Owner"] and data["volume"], "account or volume changed")
    return hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()


def members(folder):
    return {item.name for item in storage.plain(folder).iterdir()}


def identity(path):
    st = storage.plain(path).lstat()
    check(st.st_ino and st.st_nlink == 1 and path.is_file()
          and not st.st_file_attributes & (UNSAFE | 1), "linked, sparse or compressed")
    only_stream(path)
    return [st.st_ino,st.st_size,st.st_mtime_ns,storage.digest(path)]


def inspect(root, marker, backup, names):
    scratch = storage.plain(root/"Scratch")
    storage.plain(backup)
    check(names and len(names) <= 128 and len(set(names)) == len(names)
          and all(NAME.fullmatch(name) for name in names)
          and members(scratch) == members(backup) == set(names), "unexpected membership")
    proof = system_proof(root, backup, marker)
    files, copies = {}, {}
    birth = max(scratch.stat().st_birthtime_ns, (root/"ACTIVE.json").stat().st_birthtime_ns)
    for name in sorted(names):
        item = scratch/name
        files[name], copies[name] = identity(item), identity(backup/name)
        check(item.stat().st_birthtime_ns >= birth and files[name][1] > 0 and
              files[name][1::2] == copies[name][1::2], "age, size or recovery mismatch")
    return dict(files=files, copies=copies, volume=proof, recovery=str(backup),
                container=scratch.stat().st_ino, replica=backup.stat().st_ino)


def classify(run, owner, producer, recovery, generated):
    """Producer attests only its exact new reproducible intermediates, never inferred names."""
    root, marker = root_for(run, owner)
    check(not (root/"COMPLETE.json").exists() and re.fullmatch("[0-9a-f]{40}",producer),
          "completed or unversioned")
    plan = inspect(root,marker,Path(recovery),generated)
    plan.update(run=run, owner=owner, producer=producer, marker=storage.digest(root/"ACTIVE.json"),
                reproducible=True, policy=POLICY)
    tag = root/"Evidence/scratch.json"
    storage.write(tag,plan)
    return storage.digest(tag)


def handle(path, access, share, flags):
    h = openfile(str(path),access,share,None,3,0x00200000 | flags,None)
    if h == c.c_void_p(-1).value:
        raise c.WinError(c.get_last_error())
    return h


def pin(stack, folder):
    h = handle(storage.plain(folder),0x80,3,0x02000000)
    stack.callback(kernel.CloseHandle, w.HANDLE(h))


def locked(stack, path, facts, delete=False):
    h = handle(path,0x80010000 if delete else 0x80000000,0 if delete else 1,0)
    try:
        fd = msvcrt.open_osfhandle(h,os.O_RDONLY | os.O_BINARY)
    except Exception:
        kernel.CloseHandle(w.HANDLE(h))
        raise
    stream = stack.enter_context(os.fdopen(fd,"rb"))
    st = os.fstat(fd)
    check(st.st_nlink == 1 and [st.st_ino,st.st_size,st.st_mtime_ns,
          hashlib.file_digest(stream,"sha256").hexdigest()] == facts, "exclusive readback drift")
    return h


def released_owner(root, owner, task, revision):
    """Use the existing managed registry read-only. Completion cannot release an execution."""
    import sqlite3
    pointer = storage.plain(Path.home()/".agents/GWF-01/current.json")
    db = storage.plain(Path(json.loads(pointer.read_bytes())["database"]))
    with sqlite3.connect(db.as_uri()+"?mode=ro",uri=True) as con:
        state = json.loads(con.execute("select snapshot from events order by id desc limit 1").fetchone()[0])
    for key, row in state["workers"].items():
        check(key != task and not Path(row["recovery"]).is_relative_to(root), "execution still reserved")
    lead = state["lead"].get(task)
    if lead:
        check(lead["owner"] == owner and lead["state"] == "completed", "pending assignment")
    prior = state["handoffs"].get(task)
    check(prior and prior["gate"]["mode"] == "Handoff"
          and prior["gate"]["validator"] == "GWF-01", "verified Handoff required")
    released = prior["released"]
    check(released["owner"] == owner and Path(released["recovery"]) == root/"Evidence"
          and released["commit"] == revision == prior["worker"]["commit"]
          and released["id"] == task and not released["changes"], "different delivery owner")
    check(task not in state["sync"], "pending synchronization")


def release(root, seal):
    """The completion command holds the stage guard and has published the seal."""
    check(storage.plain(root/"COMPLETE.json").is_file(), "missing completion")
    owner = storage.identity(root).get("AssignmentOwner")
    target, marker = root_for(root.name,owner)
    released_owner(root,owner,marker["Task"],seal["revision"])
    check(root == target and storage.completion(root) == seal, "unverified completion")
    tag = storage.plain(root/"Evidence/scratch.json")
    expected = seal["evidence"]["scratch.json"][1]
    check(storage.digest(tag) == expected and tag.stat().st_nlink == 1, "unsealed tag")
    plan = json.loads(tag.read_bytes())
    check(plan["policy"] == POLICY and plan["owner"] == owner and plan["run"] == root.name
          and plan["marker"] == seal["marker"] and plan["producer"] == seal["revision"]
          and plan["reproducible"] is True, "provenance drift")
    scratch, backup = root/"Scratch",Path(plan["recovery"])
    names = sorted(plan["files"])
    log = root/"scratch-release.json"
    pending = root/"scratch-release.pending"
    if log.exists():
        proof = json.loads(storage.plain(log).read_bytes())
        check(proof["tag"] == expected and not members(scratch), "changed after release")
        return "already released"
    check(not pending.exists(), "interrupted disposal needs recovery")
    free = shutil.disk_usage(root).free
    retained = {k:storage.manifest(root/k) for k in ("Builds","Review")}
    with ExitStack() as stack:
        for folder in (root.parent,root,scratch,root/"Evidence",backup.parent,backup):
            pin(stack,folder)
        proof = inspect(root, marker, backup, names)
        check(all(plan[k] == v for k,v in proof.items()), "manifest drift")
        for control in (root/"ACTIVE.json",root/"COMPLETE.json",tag):
            locked(stack,control,identity(control))
        for name in names:
            locked(stack,backup/name,plan["copies"][name])
        with ExitStack() as targets:
            handles = [locked(targets,scratch/name,plan["files"][name],True) for name in names]
            released_owner(root,owner,marker["Task"],seal["revision"])
            check(storage.completion(root) == seal and storage.digest(tag) == expected
                  and members(scratch) == members(backup) == set(names), "late drift")
            # Persist the exact recovery pointer before any disposition. Never retry a partial set.
            receipt = dict(run=root.name,tag=expected,backup=str(backup),before=free,
                           bytes=sum(row[1] for row in plan["files"].values()), names=names)
            with pending.open("xb") as journal:
                journal.write(json.dumps(receipt).encode())
                journal.flush()
                os.fsync(journal.fileno())
            flag = w.BOOL(True)
            # Named streams have independent sharing rules. Recheck after acquiring all handles.
            for name in names:
                path = scratch/name
                st = path.lstat()
                check(st.st_nlink == 1 and not st.st_file_attributes & (UNSAFE | 1)
                      and [st.st_ino,st.st_size,st.st_mtime_ns] == plan["files"][name][:3],
                      "late file drift")
                only_stream(path)
            check(members(scratch) == members(backup) == set(names), "membership drift")
            marked = []
            try:
                for h in handles:
                    if not dispose(h,4,c.byref(flag),c.sizeof(flag)):
                        raise c.WinError(c.get_last_error())
                    marked.append(h)
            except BaseException:
                cancel = w.BOOL(False)
                rollback = [dispose(h,4,c.byref(cancel),c.sizeof(cancel)) for h in marked]
                check(all(rollback), "partial disposition, preserve journal and replica")
                raise
        check(not members(scratch) and storage.completion(root) == seal
              and members(backup) == set(names)
              and all(identity(backup/n) == plan["copies"][n] for n in names)
              and retained == {k:storage.manifest(root/k) for k in retained}, "verify recovery")
        storage.write(log,dict(receipt,after=shutil.disk_usage(root).free))
    return "released"
