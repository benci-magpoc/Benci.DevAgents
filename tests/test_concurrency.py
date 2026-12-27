"""Run with python -I -B tests/test_concurrency.py <run/Project> [absolute previous gate]."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

GATE = Path(__file__).resolve().parents[1] / "procedures/Test-DevelopmentContinuity.ps1"
ROOT = Path(sys.argv[1]).resolve(strict=True)
if ROOT.name != "Project" or not (ROOT.parent / "ACTIVE.json").is_file():
    raise SystemExit("Use Project under a dedicated validation run")
SUITE = ROOT / ("concurrent-" + uuid.uuid4().hex)
MAIN = SUITE / "main"
MAIN.mkdir(parents=True)
print(SUITE, flush=True)
ENV = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
ENV.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
           GIT_TERMINAL_PROMPT="0", GIT_TEMPLATE_DIR=str(SUITE / "empty"))
(SUITE / "empty").mkdir()
DOC = "Documentation/Development/"
EDS, LDA, THIRD = "EDS-04A", "LDA-BATCH-A", "QA-01"
passed = []


def git(root, *args):
    return subprocess.check_output(["git", "-c", "user.name=Fixture", "-c",
                                    "user.email=fixture@example.invalid", *args],
                                   env=ENV, cwd=root, text=True).strip()


def checkpoint(root, label):
    git(root, "add", "--all")
    git(root, "commit", "-qm", label)
    return git(root, "rev-parse", "HEAD")


def write(root, name, value):
    file = root / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes((value if isinstance(value, str) else json.dumps(value)).encode())
    return hashlib.sha256(file.read_bytes()).hexdigest()


def snapshot():
    return {p: hashlib.sha256(p.read_bytes()).digest() for p in SUITE.rglob("*") if p.is_file()}


def verify(key, label, mode="Preflight", allowed=True, root=None, gate=GATE):
    root = root or SUITE / key
    selection = [] if mode in ("Status", "Audit") else ["-TaskId", key]
    if mode == "Preview":
        selection.extend(["-ProposedTask", str(SUITE / "draft.json")])
    before = snapshot()
    proc = subprocess.run(["pwsh", "-NoProfile", "-File", str(gate), "-Repository",
                           str(root), "-Mode", mode, *selection], env=ENV, capture_output=True,
                          text=True, timeout=90)
    if before != snapshot():
        raise RuntimeError("Gate changed fixture files during " + label)
    if not proc.stdout.strip():
        raise RuntimeError(f"{label} {key}: missing gate result {proc.stderr}")
    record = json.loads(proc.stdout)
    if (proc.returncode == 0) != allowed or record["allowed"] != allowed:
        raise RuntimeError(f"{label} {key}: {proc.returncode} {proc.stdout} {proc.stderr}")
    if gate != GATE and not any("parallel change" in e and EDS + ".json" in e
                                 for e in record["errors"]):
        raise RuntimeError("Prior refusal was unrelated to the EDS registration")
    passed.append(label)
    print("PASS", key, label, flush=True)
    return record


def simultaneous(keys, action):
    with ThreadPoolExecutor(max_workers=len(keys)) as workers:
        list(workers.map(action, keys))


def task(key, branch, baseline):
    return dict(version=1, id=key, owner=key + " owner", objective="Implement " + key,
                criteria="Verify source and integrated destination", branch=branch,
                baseline=baseline, dependsOn=[], requires=[dict(path="shared.txt", blob=pin)],
                paths=[key + ".txt", "Documentation/Changes/" + key + ".md"],
                implementation="planned", preservation="working-copy", commits=[], localFiles={},
                integration=dict(status="pending"), sourceTest=dict(status="not-run"),
                regression=dict(status="not-run"), acceptance=dict(status="pending"),
                pending=["Verify implementation"], next="Recover " + key)


def path(key):
    return DOC + "Tasks/" + key + ".json"


def register(key, **changes):
    write(SUITE / key, path(key), dict(records[key], **changes))


git(MAIN, "init", "-q", "-b", "main")
write(MAIN, "shared.txt", "stable")
for key in (EDS, LDA, THIRD):
    write(MAIN, key + ".txt", "baseline")
anchor = checkpoint(MAIN, "anchor")
pin = git(MAIN, "rev-parse", "HEAD:shared.txt")
project = dict(version=1, name="Concurrent", anchor=anchor, destination="main",
               rejections=[], initiatives=["Preserve prior decisions"])
write(MAIN, DOC + "Project.json", project)
write(MAIN, "Documentation/Development-Log.md", "baseline")
log = "Documentation/Development-Log.md"
prior = dict(task("OLD-01", "main", anchor), implementation="deferred", paths=[log])
write(MAIN, path("OLD-01"), prior)
base = checkpoint(MAIN, "shared ledger")
keys = (EDS, LDA, THIRD)
records = {key: task(key, "work/" + key, base) for key in keys}
for key in keys:
    git(MAIN, "worktree", "add", "-q", "-b", records[key]["branch"], str(SUITE / key), base)

register(EDS)
write(SUITE, "draft.json", records[LDA])
verify(LDA, "read-only independent proposal", "Preview")
verify(LDA, "preview never registers a task", allowed=False)
write(SUITE, "draft.json", dict(records[LDA], paths=records[EDS]["paths"]))
verify(LDA, "read-only conflicting proposal", "Preview", False)
verify(LDA, "status before registration with untracked EDS record", "Status")
# Give the second branch a valid but already reserved ID, then correct its draft.
draft = SUITE / LDA / path(EDS)
write(SUITE / LDA, path(EDS), dict(records[LDA], id=EDS))
verify(EDS, "duplicate ID across two worktrees", allowed=False)
draft.rename(SUITE / LDA / path(LDA))
register(LDA, version=2)
verify(EDS, "invalid foreign task schema", allowed=False)
register(LDA)
if len(sys.argv) > 2:
    previous = Path(sys.argv[2])
    if not previous.is_absolute() or not previous.is_file():
        raise SystemExit("Supply an absolute path to the prior reviewed validator")
    verify(LDA, "prior gate reproduces parallel change on EDS-04A.json",
           allowed=False, gate=previous)
simultaneous(keys[:2], lambda key: verify(key, "two uncommitted registrations"))
for key in keys:
    records[key]["implementation"] = "active"
simultaneous(keys, register)
git(SUITE / EDS, "add", "--", path(EDS))
simultaneous(keys, lambda key: verify(key, "three active owners with shared read-only pin"))

# Exercise reservations before any participant edits a source file.
overlap = records[LDA]["paths"][0]
register(THIRD, paths=[overlap])
verify(LDA, "same implementation path reserved", allowed=False)
register(THIRD, requires=[dict(path=overlap)])
verify(LDA, "writer would change another task's prerequisite", allowed=False)
verify(THIRD, "reader depends on a concurrent writer", allowed=False)
register(THIRD, implementation="planned", dependsOn=[EDS], requires=[dict(path=EDS + ".txt")])
verify(EDS, "waiting consumer cannot block its prerequisite")
verify(THIRD, "producer must integrate before use", allowed=False)
register(THIRD, branch=records[EDS]["branch"])
verify(LDA, "foreign record claims a different branch", allowed=False)
register(THIRD)
write(SUITE / THIRD, overlap, "unexpected")
verify(LDA, "unregistered change to owned input", allowed=False)
write(SUITE / THIRD, overlap, "baseline")
write(SUITE / THIRD, path("OLD-01"), dict(prior, owner="Reassigned"))
verify(LDA, "rewrite of another branch's deferred record", allowed=False)
write(SUITE / THIRD, path("OLD-01"), prior)
verify(LDA, "independent ownership restored")

# Reproduce all three original Status errors together. Bind the working test to raw bytes.
records[EDS]["paths"].append(log)
manifest = {name: write(SUITE / EDS, name, "new " + EDS) for name in records[EDS]["paths"]}
revision = "sha256:" + hashlib.sha256(json.dumps([base, manifest], sort_keys=True,
                                                separators=(",", ":")).encode()).hexdigest()
receipt = DOC + "Evidence/" + EDS + "-sourceTest.json"
digest = write(SUITE / EDS, receipt, dict(task=EDS, kind="sourceTest", revision=revision,
               result="passed", command="fixture", environment="fixture", summary="working tree"))
register(EDS, implementation="implemented", localFiles=manifest,
         sourceTest=dict(status="passed", proof=dict(file=receipt, sha256=digest)))
# Update the staged scope to the same new registration.
git(SUITE / EDS, "add", "--", path(EDS))
if len(sys.argv) > 2:
    old = verify(LDA, "prior gate blocks log, task and receipt", "Status", False, gate=previous)
    assert all(any(e.endswith(p) for e in old["errors"]) for p in (path(EDS), log, receipt))
verify(LDA, "dirty log, task and receipt allow Status", "Status")
verify(LDA, "dirty log, task and receipt allow Preflight")
write(SUITE / EDS, receipt, "corrupt")
verify(LDA, "foreign receipt hash drift", allowed=False)
write(SUITE / EDS, receipt, dict(task=EDS, kind="sourceTest", revision=revision,
      result="passed", command="fixture", environment="fixture", summary="working tree"))
register(LDA, paths=[log])
verify(LDA, "shared log requires a single owner", allowed=False)
register(LDA)
for key in keys:
    root = SUITE / key
    if key != EDS:
        checkpoint(root, "register " + key)
    records[key]["localFiles"] = {name: write(root, name, "new " + key)
                                  for name in records[key]["paths"]}
    if key != EDS:
        register(key)
simultaneous(keys, lambda key: verify(key, "independent source and documentation changes"))
write(SUITE / THIRD, THIRD + ".txt", "newer active bytes")
verify(LDA, "unrelated in-progress edits remain visible")
verify(THIRD, "owner must refresh stale checkpoint", allowed=False)
write(SUITE / THIRD, THIRD + ".txt", "new " + THIRD)
register(THIRD, implementation="interrupted")
recovery = verify(THIRD, "recover from a new process", "Handoff")
saved = next(t for t in recovery["tasks"] if t["id"] == THIRD)
if saved["localFiles"] != records[THIRD]["localFiles"] or saved["next"] != "Recover " + THIRD:
    raise RuntimeError("Incomplete recovery")
verify(LDA, "interrupted owner retains independent scope")
write(SUITE / THIRD, THIRD + ".txt", "drift")
verify(THIRD, "interrupted content drift", allowed=False)
write(SUITE / THIRD, THIRD + ".txt", "new " + THIRD)
verify(THIRD, "verified resume")


def preserve(key):
    root = SUITE / key
    item = records[key]
    if key == EDS:
        git(root, "commit", "-qm", "register EDS working snapshot", "--", path(key))
    git(root, "add", "--", *item["paths"])
    git(root, "commit", "-qm", "implement " + key)
    source = git(root, "rev-parse", "HEAD")
    for name in item["paths"]:
        if git(root, "show", source + ":" + name) != "new " + key:
            raise RuntimeError("Incorrect committed content " + name)
    name = DOC + "Evidence/" + key + "-sourceTest.json"
    digest = write(root, name, dict(task=key, kind="sourceTest", revision=source,
                                   result="passed", command="git show", environment="fixture",
                                   summary="checked each owned source and documentation file"))
    item.update(implementation="implemented", preservation="committed", commits=[source],
                localFiles={}, sourceTest=dict(status="passed", proof=dict(file=name, sha256=digest)))
    register(key)


simultaneous(keys[:2], preserve)
simultaneous(keys[:2], lambda key: verify(key, "local commits with pending source evidence"))
simultaneous(keys[:2], lambda key: checkpoint(SUITE / key, "preserve " + key + " evidence"))
verify(LDA, "separate committed tasks and interrupted third task")
verify(LDA, "no premature destination claim", "Integration", False)


def integrate(key):
    git(MAIN, "merge", "--ff-only", "-q", records[key]["branch"])
    revision = git(MAIN, "rev-parse", "HEAD")
    write(MAIN, path(key), dict(records[key], integration=dict(status="verified", revision=revision)))
    checkpoint(MAIN, "record " + key + " integration")
    verify(key, "verified destination content", "Integration", root=MAIN)


integrate(EDS)
verify(LDA, "destination advanced, reconcile first", allowed=False)
git(SUITE / LDA, "merge", "--no-edit", "-q", "main")
verify(LDA, "reconciled with the advanced destination")
integrate(LDA)
for key in keys[:2]:
    for name in records[key]["paths"]:
        if (MAIN / name).read_text() != "new " + key:
            raise RuntimeError("Lost content " + name)
verify(LDA, "integration cannot imply acceptance", "Closeout", False, MAIN)
write(SUITE / THIRD, DOC + "Evidence/UNKNOWN-01.json", "{}")
verify(LDA, "unregistered foreign evidence", "Integration", False, MAIN)
checkpoint(SUITE / THIRD, "unowned ledger update")
verify(LDA, "unregistered committed evidence", "Integration", False, MAIN)

print(f"{len(passed)} checks passed, all gate snapshots unchanged")
