"""python -I -B -u tests/test_metadata.py <run/Project> [absolute pre-CDA-04 gate] [581-byte sample]"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

project = Path(sys.argv[1]).resolve(strict=True)
if project.name != "Project" or not (project.parent / "ACTIVE.json").is_file():
    raise SystemExit("Use an isolated validation run")
gate = Path(__file__).resolve().parents[1] / "procedures/Test-DevelopmentContinuity.ps1"
suite = project / ("metadata-" + uuid.uuid4().hex)
main, peer, sync = (suite / part for part in ("main", "peer", "sync"))
main.mkdir(parents=True)
print(suite)
env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
name = "ProjectSettings/EditorBuildSettings.asset"
raw = Path(sys.argv[3]).read_bytes() if len(sys.argv) > 3 else b"x" * 563 + b"\n" * 18
crlf = raw.replace(b"\n", b"\r\n")
assert len(raw) == 581 and len(crlf) == 599
ledger = "Documentation/Development/"
passed = []


def git(root, *args):
    return subprocess.check_output(["git", "--no-optional-locks", "-c", "user.name=Fixture",
                                    "-c", "user.email=fixture@example.invalid", *args],
                                   env=env, cwd=root).decode().rstrip("\n")


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode())


def snapshot():
    return {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in suite.rglob("*") if p.is_file()}


def verify(label, allowed, marker="", *, script=gate, mode="Preflight", identical=False,
           mutate=None, locked=False):
    before = snapshot()
    args = ["pwsh", "-NoProfile", "-File", str(script), "-Mode", mode, "-Repository", str(main)]
    if mode != "Status":
        args.extend(["-TaskId", "FIX-01"])
    if locked:
        import msvcrt
        handle = (peer / name).open("rb+")
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    try:
        proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        if mutate:
            # A filter in the last checkout signals that the first proof was already read.
            deadline = time.monotonic() + 90
            while not ready.exists() and proc.poll() is None and time.monotonic() < deadline:
                time.sleep(.05)
            assert ready.exists(), "synchronization failed"
            assert snapshot() == before
            mutate()
            before = snapshot()
            release.touch()
        stdout, stderr = proc.communicate(timeout=180)
    finally:
        if locked:
            handle.close()
    assert snapshot() == before, "gate changed files or indexes during " + label
    result = json.loads(stdout)
    proofs = [p for wt in result.get("worktrees", []) for p in wt["verifiedIdentical"]
              ] if script == gate else []
    if ((proc.returncode == 0) != allowed or result["allowed"] != allowed or
            marker not in str(result["errors"]) or bool(proofs) != identical):
        raise AssertionError((label, proc.returncode, result, stderr))
    for p in proofs:
        assert p["rawSha256"] == hashlib.sha256(raw).hexdigest()
        assert p["indexBlob"] == p["normalized"] == p["headBlob"] == p["destinationBlob"] == pin
        assert p["path"] == name and p["stage"] == 0 and p["size"] == 581
    passed.append(label)
    print("PASS", label, json.dumps(dict(exit=proc.returncode, errors=result["errors"], proofs=proofs)))


git(main, "init", "-q", "-b", "main")
git(main, "config", "core.autocrlf", "true")
write(main / name, crlf)
write(main / "sync.txt", b"ready\n")
git(main, "add", ".")
git(main, "commit", "-qm", "anchor")
base = git(main, "rev-parse", "HEAD")
pin = git(main, "rev-parse", "HEAD:" + name)
write(main / ledger / "Project.json", dict(version=1, name="Fixture", destination="main",
      anchor=base, initiatives=["Preserve other work"], rejections=[]))
task = dict(version=1, id="FIX-01", owner="Primary", objective="Protect input", criteria="Verify",
            baseline=base, branch="main", paths=["output.txt"], requires=[dict(path=name, blob=pin)],
            dependsOn=[], implementation="planned", preservation="working-copy", commits=[],
            localFiles={}, integration=dict(status="pending"), regression=dict(status="not-run"),
            acceptance=dict(status="pending"), sourceTest=dict(status="not-run"),
            pending=["Verify"], next="Run preflight")
write(main / ledger / "Tasks/FIX-01.json", task)
git(main, "add", ledger)
git(main, "commit", "-qm", "registration")
git(main, "worktree", "add", "-qb", "peer", str(peer), base)
target = peer / name
assert target.read_bytes() == crlf
target.write_bytes(raw)
for option in ("--refresh", "--really-refresh"):
    result = subprocess.run(["git", "update-index", option], cwd=peer, capture_output=True, env=env)
    print(option, result.returncode, result.stdout)
debug = git(peer, "ls-files", "--debug", "--", name)
print(debug)
assert "size: 599" in debug and git(peer, "status", "--porcelain") == " M " + name
if len(sys.argv) > 2:
    previous = Path(sys.argv[2])
    assert previous.is_absolute() and previous.is_file()
    verify("original Status fails", False, "parallel change", script=previous, mode="Status")
verify("599 vs 581 historical Status", True, mode="Status", identical=True)
verify("dependency Preflight", True, identical=True)
other = dict(task, id="FIX-02", owner="Other", branch="peer", paths=["other.txt"], requires=[])
registration = peer / ledger / "Tasks/FIX-02.json"
write(registration, other)
verify("independent active checkout", True, identical=True)
write(registration, dict(other, paths=[name]))
verify("writer still conflicts", False, "overlapping owner", identical=True)
write(registration, other)
attrs = main / ".git/info/attributes"
write(attrs, b"*.asset text eol=lf\n")
verify("explicit text", True, identical=True)
write(attrs, b"*.asset binary\n")
verify("unchanged binary rule", True, identical=True)
write(attrs, b"*.asset filter=unknown\n")
verify("filter unsupported", False, "parallel change")
write(attrs, b"*.asset ident\n")
verify("ident unsupported", False, "parallel change")
write(attrs, b"*.asset text\n")
target.write_bytes(b"\r\n".join(raw.split(b"\n", 1)))
assert git(peer, "hash-object", name) == pin
verify("equal normalized, distinct raw", False, "parallel change")
write(attrs, b"*.asset binary\n")
target.write_bytes(b"\x00" + raw[1:])
verify("same size binary change", False, "parallel change")
write(attrs, b"")
target.write_bytes(b"!" + raw[1:])
verify("same size text change", False, "parallel change")
git(peer, "add", name)
target.write_bytes(raw)
verify("staged plus restored working bytes", False, "parallel change")
git(peer, "update-index", "--cacheinfo", "100755", pin, name)
verify("staged mode", False, "parallel change")
git(peer, "update-index", "--cacheinfo", "120000", pin, name)
verify("staged type", False, "parallel change")
git(peer, "restore", "--staged", "--worktree", "--", name)
target.rename(peer / "moved.asset")
verify("missing and renamed", False, "parallel change")
(peer / "moved.asset").rename(target)
target.write_bytes(raw)
if os.name == "nt":
    verify("locked file", False, locked=True)

verify("restored fixture", True, identical=True)
git(main, "worktree", "add", "-qb", "sync", str(sync), base)
ready, release = (project / (suite.name + suffix) for suffix in (".ready", ".release"))
# Signal from the last checkout's status, without modifying a repository in the filter.
helper = suite / "barrier.py"
helper.write_text("""import pathlib, sys, time
ready, release = map(pathlib.Path, sys.argv[1:])
ready.touch()
limit = time.monotonic() + 120
while not release.exists():
    if time.monotonic() > limit:
        raise TimeoutError
    time.sleep(.05)
sys.stdout.buffer.write(sys.stdin.buffer.read())
""")
write(sync / ".gitattributes", b"sync.txt filter=barrier\n")
write(sync / "sync.txt", b"other\r\n")
command = f'python -I -B "{helper.as_posix()}" "{ready.as_posix()}" "{release.as_posix()}"'
git(main, "config", "filter.barrier.clean", command)
git(main, "config", "filter.barrier.required", "true")
verify("same porcelain during concurrent write", False, "changed during inspection",
       mutate=lambda: target.write_bytes(b"!" + raw[1:]))
target.write_bytes(raw)
ready, release = (project / (suite.name + suffix) for suffix in (".ready2", ".release2"))
git(main, "config", "filter.barrier.clean",
    f'python -I -B "{helper.as_posix()}" "{ready.as_posix()}" "{release.as_posix()}"')
verify("index changed during validation", False, "changed during inspection",
       mutate=lambda: git(peer, "update-index", "--chmod=+x", "--", "sync.txt"))

# A normal accepted implementation on the destination. Keep both peers present.
git(peer, "restore", "--staged", "--", "sync.txt")
target.write_bytes(crlf)
write(main / "output.txt", b"verified\r\n")
git(main, "add", "output.txt")
git(main, "commit", "-qm", "implementation")
revision = git(main, "rev-parse", "HEAD")
task.update(implementation="implemented", preservation="committed", commits=[revision],
            integration=dict(status="verified", revision=revision), pending=[])
for kind, result in (("sourceTest", "passed"), ("regression", "passed"), ("acceptance", "accepted")):
    path = ledger + "Evidence/FIX-01-" + kind + ".json"
    write(main / path, dict(task="FIX-01", revision=revision, kind=kind, result=result,
                            command="fixture", environment="isolated", summary="passed",
                            authority="fixture owner", decision="accept fixture"))
    task[kind] = dict(status=result, proof=dict(file=path, sha256=hashlib.sha256((main / path).read_bytes()).hexdigest()))
write(main / ledger / "Tasks/FIX-01.json", task)
git(main, "add", ledger)
git(main, "commit", "-qm", "fixture receipts")
write(main / name, raw)
verify("destination Integration", True, mode="Integration", identical=True)
verify("destination Closeout", True, mode="Closeout", identical=True)
write(main / name, b"!" + raw[1:])
verify("real destination edit", False, "dirty regression input", mode="Closeout")

# A matching local branch blob cannot clear a different destination identity.
target.write_bytes(raw)
write(main / name, b"changed destination\r\n")
git(main, "add", name)
git(main, "commit", "-qm", "change dependency")
verify("different destination blob", False, "parallel change", mode="Status")
print(len(passed), "checks passed, all gate snapshots unchanged")
