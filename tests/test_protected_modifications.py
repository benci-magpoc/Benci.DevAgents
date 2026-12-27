"""Run python -I -B tests/test_protected_modifications.py <validation run/Project>."""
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
SUITE = ROOT / ("protected-" + uuid.uuid4().hex)
(SUITE / "empty").mkdir(parents=True)
print(SUITE, flush=True)
ENV = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
ENV.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
           GIT_TERMINAL_PROMPT="0", GIT_TEMPLATE_DIR=str(SUITE / "empty"))
LEDGER = "Documentation/Development/"
KEY = "TEST-01"
FILE = "Local Settings/options.txt"
DATA = b"local\r\n"
passed = []


def git(root, *args):
    return subprocess.check_output(["git", "-c", "user.name=Fixture", "-c",
                                    "user.email=fixture@example.invalid", *args],
                                   env=ENV, cwd=root, text=True).strip()


def commit(root, message, *paths):
    git(root, "add", "--", *paths)
    git(root, "commit", "-qm", message)
    return git(root, "rev-parse", "HEAD")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode())
    return digest(path.read_bytes())


def fixture(label, *, protected=None, wrong_base=False, unbound=False, pending=False, drift=False):
    root = SUITE / label / "main"
    root.mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    for name in (FILE, "shared.txt", "other.txt", "feature.txt"):
        write(root / name, b"initial\n")
    base = commit(root, "anchor", ".")
    write(root / FILE, DATA)
    intake = root.parent / "Evidence Folder/Intake.json"
    pin = write(intake, dict(head=base, baseline=base, source="0"*40 if wrong_base else base,
                             protected={FILE: digest(DATA)} if protected is None else protected))
    write(root / "feature.txt", b"implemented\n")
    write(root / LEDGER / "Project.json", dict(version=1, name="Protection", anchor=base,
          destination="main", rejections=[], initiatives=["Preserve local settings"]))

    paths = ["feature.txt", LEDGER]
    if drift:
        write(root / FILE, b"new tracked content\n")
        paths.append(FILE)
    revision = commit(root, "implementation", *paths)
    write(root / FILE, DATA)
    def proof(kind, result="passed", **extra):
        name = LEDGER + "Evidence/" + kind + ".json"
        sha = write(root / name, dict(task=KEY, kind=kind, revision=revision, result=result,
                    command="fixture", environment="isolated", summary="passed", **extra))
        return dict(status=result, proof=dict(file=name, sha256=sha))

    source = proof("sourceTest", baseline=base, evidenceRoot=intake.parent.as_posix(),
                   sha256={"Intake.json": pin})
    regression = proof("regression", baseline=base, sourceTest=source["proof"])
    evidence = commit(root, "test evidence", LEDGER)
    approval = dict(status="pending") if pending else proof(
        "acceptance", "accepted", authority="fixture user", decision="accept and preserve",
        sourceCommit=revision, evidenceCommit=evidence,
        sourceTest={} if unbound else source["proof"], regression=regression["proof"])
    task = dict(version=1, id=KEY, owner="Tester", objective="Test protection",
                criteria="Match intake", branch="main", baseline=base, dependsOn=[],
                requires=[dict(path="shared.txt")], paths=["feature.txt"],
                implementation="implemented", preservation="committed", commits=[revision],
                localFiles={}, integration=dict(status="verified", revision=revision),
                sourceTest=source, regression=regression, acceptance=approval,
                pending=[], next="Preserve evidence")
    write(root / LEDGER / "Tasks" / (KEY + ".json"), task)
    commit(root, "record task", LEDGER)
    return root, intake


def check(pair, label, error=None, *, mode="Closeout", opt=True):
    root, intake = pair
    args = ["pwsh", "-NoProfile", "-File", str(GATE), "-Repository", str(root),
            "-Mode", mode, "-TaskId", KEY]
    if opt:
        args.extend(["-ProtectedIntake", str(intake)])

    def snapshot():
        return {p: digest(p.read_bytes()) for p in root.parent.rglob("*") if p.is_file()}

    before = snapshot()
    proc = subprocess.run(args, env=ENV, capture_output=True, text=True, timeout=90)
    if before != snapshot():
        raise RuntimeError("Gate changed inputs during " + label)
    result = json.loads(proc.stdout or "{}")
    expected = json.loads(intake.read_bytes())["protected"] if opt and not error else {}
    if ((proc.returncode == 0) != (error is None) or result.get("allowed") != (error is None)
            or (error and not any(error in msg for msg in result["errors"]))
            or (not error and result["protectedModifications"] != expected)):
        raise RuntimeError(f"{label}: {proc.returncode} {proc.stdout} {proc.stderr}")
    passed.append(label)
    print("PASS", label, flush=True)


pair = root, intake = fixture("preserved")
check(pair, "default stays strict", "dirty regression input", opt=False)
check(pair, "accepted intake preserves exact bytes")
check(pair, "restricted to Closeout", "only allowed at Closeout", mode="Integration")
write(root / FILE, b"local\n")
check(pair, "newline drift", "changed protected file")
write(root / FILE, b"initial\n")
check(pair, "missing modification", "expected unstaged")
check(pair, "clean default", opt=False)
write(root / FILE, DATA)
original = intake.read_bytes()
write(intake, original + b" ")
check(pair, "modified intake", "intake hash mismatch")
write(intake, original)
copy = root.parent / "alternate/Intake.json"
write(copy, original)
check((root, copy), "substitute evidence path", "unexpected protected intake path")
write(root / "other.txt", b"unrelated\n")
check(pair, "unregistered tracked input", "dirty regression input other.txt")
write(root / "other.txt", b"initial\n")
write(root / "extra.txt", b"extraneous")
check(pair, "untracked input", "dirty regression input extra.txt")
commit(root, "later unrelated work", "extra.txt")
check(pair, "stale regression still blocks", "stale regression revision")
staged = fixture("staged")
git(staged[0], "add", "--", FILE)
check(staged, "staged protected file", "expected unstaged")
check(fixture("unapproved", pending=True), "no acceptance", "requires accepted tests")
check(fixture("unbound", unbound=True), "unapproved exclusion", "unapproved protected evidence")
check(fixture("base", wrong_base=True), "different task baseline", "wrong protected intake baseline")
check(fixture("drift", drift=True), "tracked baseline changed", "unexpected protected path")
for key, name, error in (("case", FILE.upper(), "unexpected protected path"),
                         ("escape", "../options.txt", "unsafe relative path"),
                         ("ledger", LEDGER + "Project.json", "unexpected protected path"),
                         ("pattern", "*.txt", "unexpected protected path"),
                         ("read", "shared.txt", "overlaps task input")):
    check(fixture(key, protected={name: digest(DATA)}), key, error)
reserved = fixture("reserved")
owner = json.loads((reserved[0] / LEDGER / "Tasks" / (KEY + ".json")).read_bytes())
owner.update(id="OTHER-01", owner="Another owner", branch="other", paths=[FILE], requires=[],
             implementation="planned", preservation="working-copy", commits=[],
             integration=dict(status="pending"), sourceTest=dict(status="not-run"),
             regression=dict(status="not-run"), acceptance=dict(status="pending"))
write(reserved[0] / LEDGER / "Tasks/OTHER-01.json", owner)
commit(reserved[0], "reserve local settings", LEDGER)
check(reserved, "pending owner reservation", "overlaps task input")
check(fixture("duplicate", protected={FILE: digest(DATA), FILE.upper(): digest(DATA)}),
      "case-folded duplicates", "invalid protected map")
check(fixture("empty", protected={}), "empty protection", "invalid protected map")
multiple = fixture("multiple", protected={FILE: digest(DATA), "other.txt": digest(DATA)})
check(multiple, "all declared files required", "expected unstaged tracked modification other.txt")
write(multiple[0] / "other.txt", DATA)
check(multiple, "multiple preserved modifications")
write(multiple[0] / "other.txt", b"later\n")
check(multiple, "second protected file drift", "changed protected file other.txt")
print(f"{len(passed)} checks passed, all gate snapshots unchanged")
