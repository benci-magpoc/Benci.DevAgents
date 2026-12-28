"""Local Windows validation inventory and guarded, copy-first maintenance."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import uuid

CONFIG = json.loads(Path(__file__).with_name("ValidationStorage.json").read_bytes())
KERNEL = ctypes.WinDLL("kernel32", use_last_error=True)
KERNEL.GetCompressedFileSizeW.restype = ctypes.c_uint32


def check(ok, why):
    if not ok:
        raise ValueError(str(why))


def plain(path):
    check(path.is_absolute() and ".." not in path.parts and re.fullmatch("[A-Za-z]:", path.drive), path)
    for p in (*reversed(path.parents), path):
        check(not p.lstat().st_file_attributes & 1024, f"Redirected {p}")
    check(path.resolve(strict=True) == path, path)
    return path


def files(root, skipped=None):
    pending = [plain(root)]
    while pending:
        parent = pending.pop()
        with os.scandir(parent) as entries:
            for item in entries:
                if item.stat(follow_symlinks=False).st_file_attributes & 1024:
                    if skipped is None:
                        raise ValueError(f"Link {item.path}")
                    skipped.append(item.path)
                elif item.is_dir(follow_symlinks=False):
                    pending.append(Path(item.path))
                else:
                    yield Path(item.path)


def allocated(path):
    high = ctypes.c_uint32()
    ctypes.set_last_error(0)
    low = KERNEL.GetCompressedFileSizeW(str(path), ctypes.byref(high))
    if low == 0xffffffff and ctypes.get_last_error():
        raise ctypes.WinError(ctypes.get_last_error())
    return (high.value << 32) + low


def processes():
    cmd = r"""$ErrorActionPreference='Stop'
    Get-CimInstance Win32_Process | Where-Object {$_.ProcessId -ne $PID -and $_.ProcessId -ne __SELF__} |
    ForEach-Object {
        $ids=[regex]::Matches($_.CommandLine,'(?i)CodexValidation[\\/][a-f0-9]{32}')
        foreach ($id in $ids) {"$($id.Value.Substring(16)) $($_.Name) $($_.ProcessId)"}
        if ($_.Name -match '^(Unity|pythonw?|dotnet|UnityShaderCompiler)\.exe$' -and !$_.CommandLine) {
            $again=Get-CimInstance Win32_Process -Filter "ProcessId=$($_.ProcessId)"
            if ($again -and $again.CreationDate -eq $_.CreationDate) {
                if (!$again.CommandLine) {
                    $process=Get-Process -Id $again.ProcessId -ErrorAction SilentlyContinue
                    if ($again.ThreadCount -eq 0 -and $process -and $process.HasExited) {return}
                    throw "Unidentified $($_.Name) $($_.ProcessId)"
                }
                foreach ($match in [regex]::Matches($again.CommandLine,'(?i)CodexValidation[\\/][a-f0-9]{32}')) {
                    "$($match.Value.Substring(16)) $($_.Name) $($_.ProcessId)"
                }
            }
        }
    }"""
    return subprocess.check_output(["powershell", "-NoProfile", "-Command", cmd.replace("__SELF__", str(os.getpid()))], text=True).splitlines()


def inventory_roots(archive):
    """Only an explicitly optional legacy directory may be absent."""
    active = Path(CONFIG["ValidationRoot"])
    optional = set(map(Path, CONFIG.get("OptionalLegacyRoots", [])))
    roots = [plain(active)]
    for legacy in map(Path, CONFIG["LegacyRoots"]):
        try:
            roots.append(plain(legacy))
        except FileNotFoundError:
            if legacy not in optional:
                raise
    roots.append(plain(archive))
    return roots


def inventory(roots, repos):
    seen, rows, totals = set(), [], {}
    classes = dict.fromkeys(("Project", "Scratch", "Review", "Evidence", "Builds", "Archives", "Other"), 0)
    live = processes()
    refs = {}
    for repo in repos:
        output = subprocess.run(["git", "-C", repo, "grep", "-I", "-o", "-E", "[0-9a-f]{32}",
                                 "--", "Documentation"], capture_output=True, text=True, encoding="utf8")
        check(output.returncode in (0, 1), output.stderr)
        for line in output.stdout.splitlines():
            name, _, key = line.rpartition(":")
            refs.setdefault(key, set()).add(str(repo / name))
    for base in roots:
        for root in sorted(plain(base).iterdir()):
            row = dict(path=str(root), run=root.name, logical=0, allocated=0, files=0, shared=0,
                       skipped=[], task="unknown", project="unknown", state="D uncertain", cleanup=False,
                       references=sorted(refs.get(root.name, [])), recovery="unverified", candidateBytes=0,
                       processes=[line for line in live if root.name.lower() in line.lower()])
            rows.append(row)
            try:
                st = plain(root).stat()
                row.update(created=st.st_birthtime, last=st.st_mtime)
                if base.name == "CodexValidation":
                    record = json.loads(plain(root / "ACTIVE.json").read_bytes())
                    check(record["Run"] == root.name, root)
                    if (root / "COMPLETE.json").exists():
                        row.update(completionReceipt=str(root / "COMPLETE.json"))
                    row.update(task=record["Task"], project=Path(record["Source"]).name,
                               owner=record["Owner"], source=record["Source"], state="B protected pending owner review",
                               recovery="marker only", evidence=str(root / "Evidence"))
                    control = root / "Evidence/control.json"
                    plain(root / "Evidence")
                    if control.exists():
                        row["state"] = ("B paused" if json.loads(plain(control).read_bytes())["paused"]
                                        else "B experiment")
                    elif "completionReceipt" in row:
                        row.update(state="Recorded completion, recheck before release", recovery="evidence receipt")
                    if row["processes"]:
                        row["state"] = "B process reference"
                else:
                    row.update(state="A archive", task=root.name, recovery="retain originals")
                for p in ([root] if root.is_file() else files(root, row["skipped"])):
                    info = p.stat(follow_symlinks=False)
                    row["last"] = max(row["last"], info.st_mtime)
                    if info.st_nlink > 1:
                        ident = (info.st_dev, info.st_ino)
                        if ident in seen:
                            row["shared"] += 1
                            continue
                        seen.add(ident)
                    row["logical"] += info.st_size
                    size = (allocated(p) + 4095) // 4096 * 4096
                    row["allocated"] += size
                    kind = p.relative_to(root).parts[0] if base.name == "CodexValidation" else "Archives"
                    classes[kind if kind in classes else "Other"] += size
                    row["files"] += 1
                    if p.relative_to(root).as_posix().removeprefix("Project/Library/") in SIGNATURES:
                        row["candidateBytes"] += info.st_size
            except (OSError, ValueError, KeyError) as exc:
                row.update(error=str(exc), state="D incomplete inventory")
            totals[row["task"]] = totals.get(row["task"], 0) + row["allocated"]
            print(root.name, row["task"], row["allocated"], row.get("error", ""), flush=True, file=sys.stderr)
    warnings = [name for name, threshold in (("Archives","ArchiveWarningGiB"),("Builds","BuildWarningGiB"))
                if classes[name] >= CONFIG[threshold] * 2**30]
    for name in warnings:
        print(f"Review retained {name}: {classes[name]} bytes", file=sys.stderr)
    return dict(classes=classes, totalBytes=sum(classes.values()), warnings=warnings,
                incomplete=any(row["skipped"] or row.get("error") for row in rows),
                allocation="Estimated 4 KiB clusters, compressed size rounded up. Excludes directory overhead. Resident data may overcount.", workspaces=sorted(rows, key=lambda x: -x["allocated"]), byTask=totals)


def digest(path):
    with plain(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path, data):
    plain(path.parent)
    with path.open("x", encoding="utf8") as stream:
        json.dump(data, stream, indent=2)


def manifest(path):
    result = {}
    for p in sorted(files(path)):
        info = p.lstat()
        check(info.st_nlink == 1 and ".git" not in p.parts, f"Shared/repository file {p}")
        result[p.relative_to(path).as_posix()] = [info.st_size, digest(p)]
    return result


def identity(root):
    check(root.parent.name == "CodexValidation" and re.fullmatch("[a-f0-9]{32}", root.name), root)
    marker = plain(root / "ACTIVE.json")
    record = json.loads(marker.read_bytes())
    check(record["Run"] == root.name and record["InitialState"] == "Active"
          and record["CleanupAuthorized"] is False and record["Owner"]
          and Path(record.get("ValidationRoot", root.parent)) == root.parent, root)
    for p in [root, *root.parents, plain(root / "Project")]:
        check(not (p / ".git").exists(), "Repository boundary")
    plain(root / "Evidence")
    for name in ("Assets", "Library"):
        p = root / "Project" / name
        if p.exists():
            check(not (plain(p) / ".git").exists(), "Nested checkout")
    return record


def inactive(root):
    record = identity(root)
    evidence = root / "Evidence"
    check(not any((evidence / item).exists() for item in
                  ("definition.json", "control.json", "heartbeat.json", "attempts", "scheduler.lock", "runner")),
          "Experiment protected")
    if (root / "Project/Temp").exists():
        plain(root / "Project/Temp")
    check(not any((root / item).exists() for item in
                  ("Project/Temp/UnityLockfile", "Project/Temp/UnityLockFile", "PAUSED", "INTERRUPTED",
                   "Project/W1", "Project/W2")), "Live or interrupted")
    check(not any(root.name in line.lower() for line in processes()), "Process reference")
    return record


def completion(root, revision=None):
    record = inactive(root)
    if record.get("Layout") == 2:
        import runpy
        budget = runpy.run_path(str(Path(__file__).with_name("storage_budget.py")))
        current = budget["reservation"](root, set())
        if current:
            check(not current["Uncertain"] and not current["LiveChildren"], "Unverified allocation or active child")
    source = plain(Path(record["Source"]))
    receipt = root / "COMPLETE.json"
    if not revision:
        revision = json.loads(plain(receipt).read_bytes())["revision"]
    check(re.fullmatch("[a-f0-9]{40}", revision), "Require committed inputs")
    subprocess.run(["git", "--no-lazy-fetch", "-C", source, "cat-file", "-e", revision + "^{commit}"], check=True)
    evidence = manifest(root / "Evidence")
    check(evidence and any(v[0] for v in evidence.values()), "Missing evidence")
    result = dict(run=root.name, marker=digest(root / "ACTIVE.json"), task=record["Task"],
                  owner=record["Owner"], revision=revision, evidence=evidence)
    if receipt.exists():
        check(json.loads(plain(receipt).read_bytes()) == result, "Completion drift")
    return result


# Only binary Unity importer and Bee graph caches with known formats.
# Never select a package, log, source, evidence tree, or arbitrary user-supplied filename.
SIGNATURES = {
    "ArtifactDB": (16, bytes.fromhex("dec0efbe01000000")),
    "SourceAssetDB": (16, bytes.fromhex("dec0efbe01000000")),
    "Bee/1900b0aE.dag": (0, bytes.fromhex("e3e3333f")),
    "Bee/1900b0aE.dag_derived": (0, bytes.fromhex("a4f2eaea")),
    "Bee/1900b0aE.dag.payloads": (0, b'Payload for "WriteText Library/Bee'),
}


def cache_plan(root, revision=None):
    receipt = completion(root, revision)
    proof = hashlib.sha256(json.dumps(receipt, indent=2).replace("\n", os.linesep).encode()).hexdigest()
    if (root / "COMPLETE.json").exists():
        proof = digest(root / "COMPLETE.json")
    check(root.parent in map(Path, [CONFIG["ValidationRoot"], *CONFIG["LegacyRoots"]]), "Unmanaged cleanup root")
    project = plain(root / "Project")
    check("6000.6.6f1" in plain(project / "ProjectSettings/ProjectVersion.txt").read_text(), "Unknown Unity")
    library = plain(project / "Library")
    check(not (plain(library / "Bee") / ".git").exists(), "Nested repository")
    entries = {}
    for name, (offset, magic) in SIGNATURES.items():
        p = plain(library / name)
        st = p.lstat()
        check(st.st_nlink == 1 and not st.st_file_attributes & (1 | 1024 | 512 | 2048 | 16384), p)
        with p.open("rb") as stream:
            stream.seek(offset)
            check(stream.read(len(magic)) == magic, f"Unexpected cache {p}")
        entries[name] = dict(size=st.st_size, sha256=digest(p), mtime=st.st_mtime_ns, inode=st.st_ino)
    subprocess.check_output(["powershell", "-NoProfile", "-Command",
        "$ErrorActionPreference='Stop';foreach ($p in ($env:CHECK_UNITY_PATHS | ConvertFrom-Json)) {"
        "if (@(Get-Item -LiteralPath $p -Stream *).Count -ne 1) {throw 'Alternate streams'}}"],
        env={**os.environ, "CHECK_UNITY_PATHS":json.dumps([str(library / key) for key in entries])})
    return dict(source=str(root), run=root.name, task=receipt["task"], owner=receipt["owner"],
                proof=proof, revision=receipt["revision"],
                reason="Unity 6000.6.6f1 importer indexes and Bee compilation graph. Regenerate in a fresh isolated import.",
                files=entries)


def migration_plan(root):
    receipt = completion(root)
    return dict(source=str(root), run=root.name, task=receipt["task"], owner=receipt["owner"],
                proof=digest(root / "COMPLETE.json"), revision=receipt["revision"],
                reason="Recovery replica only. Retain original path.", files=manifest(root))


def verify_copy(dest, plan):
    expected = {k: ([v["size"], v["sha256"]] if isinstance(v, dict) else v)
                for k, v in plan["files"].items()}
    check(manifest(dest / "data") == expected, "Recovery verification failed")
    return len(expected)


def replicate(plan, archive, cache):
    root = Path(plan["source"])
    source = root / "Project/Library" if cache else root
    plain(archive)
    check(not any((p / ".git").exists() for p in (archive, *archive.parents)), "Archive inside repository")
    check(not archive.is_relative_to(root) and not root.is_relative_to(archive), "Overlapping archive")
    size = sum(v["size"] if cache else v[0] for v in plan["files"].values())
    check(shutil.disk_usage(archive).free >= max(CONFIG["StopGiB"] << 30, size + (CONFIG["ReserveGiB"] << 30)),
          "Insufficient recovery space")
    dest = archive / (root.name + "-" + uuid.uuid4().hex)
    dest.mkdir()
    write(dest / "manifest.json", plan)
    for name in plan["files"]:
        src = plain(source / name)
        check(src.is_relative_to(source), src)
        target = dest / "data" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        plain(target.parent)
        with src.open("rb") as reader, target.open("xb") as writer:
            shutil.copyfileobj(reader, writer)
    count = verify_copy(dest, plan)
    check((cache_plan if cache else migration_plan)(root) == plan, "Source changed")
    write(dest / "verified.json", dict(count=count, manifest=digest(dest / "manifest.json")))
    return dest


def recovery(dest):
    proof = json.loads(plain(dest / "verified.json").read_bytes())
    check(proof["manifest"] == digest(dest / "manifest.json"), "Manifest changed")
    plan = json.loads((dest / "manifest.json").read_bytes())
    check(verify_copy(dest, plan) == proof["count"], "Count changed")
    return plan


def retire(plan, dest):
    """Delete by verified exclusive handles only, never by a supplied directory."""
    import msvcrt
    from contextlib import ExitStack
    from ctypes import wintypes as w
    root = Path(plan["source"])
    check(root.drive != dest.drive, "Require separate recovery drive")
    disks = subprocess.check_output(["powershell", "-NoProfile", "-Command",
        f"$ErrorActionPreference='Stop';(Get-Partition -DriveLetter {root.drive[0]},{dest.drive[0]}).DiskNumber"],
        text=True).split()
    check(len(disks) == len(set(disks)) == 2, "Require separate physical recovery")
    check(recovery(dest) == plan and cache_plan(root) == plan, "Review changed")
    openfile = KERNEL.CreateFileW
    openfile.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
    openfile.restype = w.HANDLE
    disposition = KERNEL.SetFileInformationByHandle
    disposition.argtypes = [w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD]
    handles = []
    with ExitStack() as stack:
        for key, item in plan["files"].items():
            path = plain(root / "Project/Library" / key)
            handle = openfile(str(path), 0x80010000, 0, None, 3, 0x00200000, None)
            if handle == ctypes.c_void_p(-1).value:
                raise ctypes.WinError(ctypes.get_last_error())
            fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
            stream = stack.enter_context(os.fdopen(fd, "rb"))
            info = os.fstat(fd)
            check(info.st_ino == item["inode"] and info.st_nlink == 1 and info.st_mtime_ns == item["mtime"]
                  and hashlib.file_digest(stream, "sha256").hexdigest() == item["sha256"], path)
            handles.append(handle)
        completion(root)
        check(digest(root / "COMPLETE.json") == plan["proof"] and recovery(dest) == plan, "Drift")
        flag = w.BOOL(True)
        for handle in handles:
            if not disposition(handle, 4, ctypes.byref(flag), ctypes.sizeof(flag)):
                raise ctypes.WinError(ctypes.get_last_error())
    for key in plan["files"]:
        check(not (root / "Project/Library" / key).exists(), "Removal incomplete")
    completion(root)
    check(recovery(dest) == plan, "Retain archive and investigate")
    write(dest / "released.json", dict(bytes=sum(row["size"] for row in plan["files"].values())))


def execute(path, cache, args):
    check(args.confirm_inactive and digest(path) == args.approved_sha256, "Confirm exact reviewed manifest")
    plan = json.loads(plain(path).read_bytes())
    check((cache_plan if cache else migration_plan)(Path(plan["source"])) == plan, "Manifest drift")
    if cache:
        check(args.archive.drive != Path(plan["source"]).drive, "Select an authorized separate recovery drive")
    dest = replicate(plan, args.archive, cache)
    print("Verified recovery", dest, flush=True, file=sys.stderr)
    if cache:
        retire(plan, dest)
    return dict(archive=str(dest), original=plan["source"], cleanup=cache)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("inventory", "complete", "preview", "cleanup", "migration-preview",
                                          "migrate", "verify"))
    parser.add_argument("path", type=Path, nargs="?")
    parser.add_argument("--repository", type=Path, action="append", default=[])
    parser.add_argument("--archive", type=Path, default=Path(CONFIG["ArchiveRoot"]))
    parser.add_argument("--out", type=Path)
    parser.add_argument("--revision")
    parser.add_argument("--confirm-inactive", action="store_true")
    parser.add_argument("--approved-sha256")
    parser.add_argument("--release-plan", type=Path)
    args = parser.parse_args()
    if args.action != "inventory" and not args.path:
        parser.error("Provide the run, archive or exact plan path")
    if args.release_plan and args.action != "complete":
        parser.error("--release-plan requires complete")
    if args.action == "inventory":
        roots = [args.path] if args.path else inventory_roots(args.archive)
        result = inventory(roots, args.repository)
    elif args.action == "complete":
        check(args.revision and args.confirm_inactive, "Require reviewed handoff and exact revision")
        # Share the stage lock through sealing. A managed child can outlive its parent.
        marker = identity(args.path)
        if marker.get("Layout") == 2:
            guard = plain(args.path/"stage.lock").open("rb")
            check(guard.read() in (b"", b"finished"), "Interrupted stage needs verified recovery")
        result = completion(args.path, args.revision)
        if args.release_plan:
            check(digest(args.release_plan) == args.approved_sha256, "Require exact reviewed manifest")
            plan = json.loads(plain(args.release_plan).read_bytes())
            check(cache_plan(args.path, args.revision) == plan, "Completion preview changed")
        managed = (not args.release_plan and marker.get("ScratchPolicy") == "reproducible-scratch-v1"
                   and marker.get("Layout") == 2 and "scratch.json" in result["evidence"])
        if managed:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            try:
                import managed_scratch
            finally:
                sys.path.pop(0)
            managed_scratch.released_owner(args.path, marker.get("AssignmentOwner"), marker["Task"], args.revision)
        target = args.path / "COMPLETE.json"
        if target.exists():
            check(result == json.loads(plain(target).read_bytes()), "Completion drift")
        else:
            pending = args.path / ("completion-" + uuid.uuid4().hex + ".pending")
            write(pending, result)
            pending.rename(target)  # Windows refuses replacement. Partial files never release space.
        if args.release_plan:
            execute(args.release_plan, True, args)
        if managed:
            # Keep the stage guard through release, even on an idempotent completion.
            try:
                state = managed_scratch.release(args.path, result)
            except Exception as exc:
                print(f"Scratch held or incomplete. Inspect recovery journal. {exc}", file=sys.stderr)
                raise
            print("Managed scratch " + state, file=sys.stderr)
    elif args.action == "verify":
        result = recovery(args.path)
    elif args.action in ("preview", "migration-preview"):
        result = cache_plan(args.path, args.revision) if args.action == "preview" else migration_plan(args.path)
    else:
        result = execute(args.path, args.action == "cleanup", args)
    if args.out:
        write(args.out, result)
    else:
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
