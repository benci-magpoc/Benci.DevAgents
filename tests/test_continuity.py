"""Run with python -I -B tests/test_continuity.py <new validation workspace Project directory>."""
import base64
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
SUITE = ROOT / ("continuity-" + uuid.uuid4().hex)
SUITE.mkdir()
print(SUITE, flush=True)
REPO = SUITE / "sample"
REPO.mkdir()
ID = "FIX-01"
DOC = "Documentation/Development/"
TASK = DOC + "Tasks/" + ID + ".json"
ENV = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
ENV.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
           GIT_TERMINAL_PROMPT="0", GIT_TEMPLATE_DIR=str(SUITE / "empty"))
(SUITE / "empty").mkdir()


def git(*args, cwd=None):
    cwd = cwd or REPO
    return subprocess.check_output(["git", "-c", "user.name=Fixture", "-c",
                                    "user.email=fixture@example.invalid", *args],
                                   env=ENV, cwd=cwd, text=True).strip()


def write(path, value, root=None):
    root = root or REPO
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes((value if isinstance(value, str) else json.dumps(value)).encode())
    return digest(target)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checkpoint(message, cwd=None):
    git("add", "--all", cwd=cwd)
    git("commit", "-qm", message, cwd=cwd)
    return git("rev-parse", "HEAD", cwd=cwd)


def snapshot():
    return {p: digest(p) for p in SUITE.rglob("*") if p.is_file()}


passed = []
peer_args = []


def verify(label, mode, success, marker):
    selection = [] if mode in ("Audit", "Status") else ["-TaskId", ID]
    before = snapshot()
    proc = subprocess.run(["pwsh", "-NoProfile", "-File", str(GATE), "-Repository",
                           str(REPO), "-Mode", mode, *selection, *peer_args], env=ENV,
                          capture_output=True, text=True, timeout=60)
    output = proc.stdout + proc.stderr
    if before != snapshot():
        raise RuntimeError("Read-only gate changed fixture files during " + label)
    if (proc.returncode == 0) != success or marker not in output:
        raise RuntimeError(f"{label}: {proc.returncode} {output}")
    passed.append(label)
    print("PASS", label, flush=True)
    return output


git("init", "-q", "-b", "main")
write("asset.meta", "guid: expected")
base = checkpoint("baseline")
project = dict(version=1, name="Fixture", anchor=base, destination="main",
               rejections=[dict(id="OLD-01", path="obsolete.txt", reason="Retired")],
               initiatives=["Keep the deferred audit"])
task = dict(version=1, id=ID, owner="Fixture owner", objective="Change module",
            criteria="Regression and user review", branch="main", baseline=base,
            dependsOn=[], requires=[dict(path="asset.meta")], paths=["module.txt"],
            implementation="active", preservation="working-copy", commits=[], localFiles={},
            integration=dict(status="pending"), sourceTest=dict(status="not-run"),
            regression=dict(status="not-run"), acceptance=dict(status="pending"),
            pending=["Verify module"], next="Resume module review")
write(DOC + "Project.json", project)
write(TASK, task)
verify("initial preflight", "Preflight", True, '"allowed": true')
verify("uncommitted ledger", "Closeout", False, "ledger absent from destination")
write(TASK, dict(task, version=2))
verify("unknown schema version", "Preflight", False, "Continuity input blocked")
write(TASK, dict(task, branch="other"))
verify("wrong work branch", "Preflight", False, "wrong implementation branch")
write(TASK, dict(task, paths=["../outside"]))
verify("traversal", "Preflight", False, "unsafe relative path")
write(TASK, dict(task, requires=[dict(path="asset.meta", blob="a"*40)]))
verify("incorrect asset identity", "Preflight", False, "changed dependency")
write(TASK, dict(task, requires=[dict(path="missing.png")]))
verify("missing asset", "Preflight", False, "missing or changed dependency")
write(TASK, dict(task, dependsOn=[ID]))
verify("dependency cycle", "Preflight", False, "cyclic dependency")
write(TASK, dict(task, dependsOn=["FIX-02"]))
verify("missing prerequisite", "Preflight", False, "unknown dependency")
write(TASK, task)
file_hash = write("module.txt", "new")
verify("unregistered local overlap", "Preflight", False, "unrecorded working changes")
task.update(implementation="implemented", localFiles={"module.txt": file_hash})
write(TASK, task)
verify("untracked implementation", "Audit", False, "untracked module.txt")
write(TASK, dict(task, preservation="committed", localFiles={}))
verify("false preservation", "Handoff", False, "preservation without commit")
task.update(implementation="interrupted")
write(TASK, task)
state = json.loads(verify("fresh process recovers interruption", "Handoff", True, "interrupted"))
recovered = state["tasks"][0]
if recovered["next"] != task["next"] or recovered["localFiles"] != task["localFiles"]:
    raise RuntimeError("incomplete recovery")
verify("safe resume", "Preflight", True, "working-copy only")
write("module.txt", "changed")
verify("interrupted file drift", "Handoff", False, "local drift")
write("module.txt", "new")
write(TASK, dict(task, acceptance=dict(status="accepted")))
verify("unsupported acceptance", "Handoff", False, "acceptance proof inconsistent")
write(TASK, task)

# A separate synthetic worktree retains its implementation. No real branch is touched.
other = SUITE / "source"
git("worktree", "add", "-q", "-b", "feature", str(other), base)
write("module.txt", "competing", other)
verify("parallel uncommitted work", "Preflight", False, "parallel change")
write("module.txt", "new", other)
source = checkpoint("source change", other)
verify("parallel committed work", "Preflight", False, "parallel branch changes")
task.update(implementation="implemented", preservation="committed", branch="feature",
            commits=[source], localFiles={})
write(TASK, task)
verify("stranded branch", "Audit", False, "stranded implementation")
write(TASK, dict(task, integration=dict(status="verified", revision=base)))
verify("false integration", "Handoff", False, "destination mismatch")
write(TASK, task)
dest = checkpoint("independent transfer")
task["integration"] = dict(status="verified", revision=dest)


def proof(field, status, revision):
    path = DOC + "Evidence/" + field + ".json"
    checksum = write(path, dict(task=ID, kind=field, result=status, revision=revision,
                                command="fixture check", environment="fixture", summary="1/1",
                                authority="synthetic user", decision="synthetic reviewed change"))
    task[field] = dict(status=status, proof=dict(file=path, sha256=checksum))
    write(TASK, task)


proof("regression", "passed", source)
verify("wrong regression revision", "Handoff", False, "stale or inconsistent regression")
proof("regression", "passed", dest)
write(DOC + "Evidence/regression.json", "tampered")
verify("receipt tampering", "Handoff", False, "regression evidence hash mismatch")
proof("regression", "passed", dest)
proof("acceptance", "accepted", source)
verify("acceptance for other revision", "Handoff", False, "stale or inconsistent acceptance")
task.update(pending=[], acceptance=dict(status="pending"))
write(TASK, task)
checkpoint("integration evidence")
verify("equivalent integration", "Integration", True, "equivalent-content")
verify("pending acceptance", "Closeout", False, "user acceptance pending")
proof("acceptance", "accepted", dest)
checkpoint("user receipt")
verify("complete technical and acceptance record", "Closeout", True, "equivalent-content")
write(DOC + "Project.json", dict(project, rejections=[]))
verify("removed rejection", "Status", False, "removed rejection")
write(DOC + "Project.json", project)
write("unrelated.txt", "new inputs")
checkpoint("later revision")
verify("stale integrated regression", "Closeout", False, "stale regression revision")
write("module.txt", "old")
checkpoint("revert file content")
verify("reverted implementation", "Integration", False, "destination mismatch")
write("obsolete.txt", "retired")
checkpoint("reintroduced rejected file")
verify("rejected reintroduction", "Audit", False, "rejected destination content")
write(DOC + "Tasks/SECOND-01.json", dict(task, owner="Other"))
verify("duplicate task ID", "Audit", False, "duplicate task")
REPO = SUITE / "documentation"
REPO.mkdir()
git("init", "-q", "-b", "main")
write("asset.meta", "guid: expected")
# A historical README edit has a separately committed recovery copy.
# The live branch stays at its ancestor with a tracked, unstaged edit.
write("README.md", "old")
start = checkpoint("documentation baseline")
history = SUITE / "history"
git("worktree", "add", "-q", "-b", "historical", str(history), start)
raw = write("README.md", "preserved", history)
recovery = git("stash", "create", cwd=history)
review_path = DOC + "Evidence/" + ID + "-overlap.json"
write(DOC + "Project.json", dict(project, anchor=start))
doc_base = checkpoint("adopt documentation project")
review = dict(task=ID, baseline=doc_base, destination="main", path="README.md",
              branch="historical", head=start, recovery=recovery, worktree=str(history),
              sha256=raw, authority="fixture owner", decision="Preserve historical documentation")
doc_task = dict(task, baseline=doc_base, branch="main", paths=["README.md"],
                implementation="active", commits=[], preservation="working-copy",
                integration=dict(status="pending"), acceptance=dict(status="pending"),
                regression=dict(status="not-run"))
write(TASK, doc_task)
verify("ordinary README overlap", "Preflight", False, "parallel change")


def register_review(record, target=doc_task):
    checksum = write(review_path, record)
    write(TASK, dict(target, historicalOverlap=dict(file=review_path, sha256=checksum)))


register_review(review)
verify("uncommitted review", "Preflight", False, "missing or irregular file")
checkpoint("register exact historical overlap")
verify("pinned historical README", "Preflight", True, '"reviewedHistory": "FIX-01"')
verify("pinned audit", "Audit", False, "working-copy only")
write("README.md", "drift", history)
verify("historical drift", "Preflight", False, "historical README or recovery changed")
write("README.md", "preserved", history)
write("asset.meta", "competing", history)
verify("no dependency waiver", "Preflight", False, "parallel change")
write("asset.meta", "guid: expected", history)
register_review(dict(review, decision="tampered"))
verify("review tampering", "Preflight", False, "historical review not committed")
register_review(dict(review, branch="different"))
checkpoint("different branch")
verify("wrong historical branch", "Preflight", False, "reviewed historical overlap not found")
register_review(dict(review, decision=""))
checkpoint("missing decision")
verify("approval required", "Preflight", False, "missing historical review decision")
register_review(dict(review, recovery=start))
checkpoint("recovery mismatch")
verify("wrong recovery content", "Preflight", False, "historical README or recovery changed")
register_review(review, dict(doc_task, paths=["README.md", "code.cs"]))
checkpoint("invalid scope")
verify("production scope blocked", "Preflight", False, "outside documentation scope")
register_review(review)
checkpoint("restore fixture registration")
write("README.md", "reviewed update")
dest = checkpoint("implement reviewed update")
task = json.loads((REPO / TASK).read_bytes())
task.update(implementation="implemented", commits=[dest], preservation="committed",
            integration=dict(status="verified", revision=dest), pending=[])
proof("regression", "passed", dest)
proof("acceptance", "accepted", dest)
checkpoint("verify reviewed documentation")
verify("verified historical closeout", "Closeout", True, '"reviewedHistory": "FIX-01"')
verify("closed review not reusable", "Preflight", False, "register a new task")
git("add", "--", "README.md", cwd=history)
verify("staged overlap blocked", "Closeout", False, "parallel change")

# Independent repositories for identity history, peer evidence and text conversion.
def new_project(folder):
    global REPO
    REPO = SUITE / folder
    REPO.mkdir()
    git("init", "-q", "-b", "main")
    write("asset.meta", "guid: original")
    write("AGENTS.md", "heading\nbody\n")
    start = checkpoint("baseline")
    write(DOC + "Project.json", dict(project, name=folder, anchor=start))
    return dict(version=1, id=ID, branch="main", owner="original", baseline=start,
                objective="review documentation", criteria="verified",
                dependsOn=[], requires=[dict(path="asset.meta")], paths=["guide.md"],
                implementation="planned", preservation="working-copy", commits=[], localFiles={},
                integration=dict(status="pending"), sourceTest=dict(status="not-run"),
                regression=dict(status="not-run"), acceptance=dict(status="pending"),
                pending=[], next="Review")


def complete_draft(draft):
    write("guide.md", "first")
    rev = checkpoint("deliver")
    return dict(draft, implementation="implemented", preservation="committed", commits=[rev],
                integration=dict(status="verified", revision=rev))


draft = new_project("Owner")
owner = REPO
task = complete_draft(draft)
write(TASK, task)
checkpoint("integration pending evidence")
verify("pending evidence control", "Integration", True, '"allowed": true')
write("other.md", "coordinated")
tested = checkpoint("integrated revision")
task["integration"]["revision"] = tested
proof("sourceTest", "passed", task["commits"][-1])
proof("regression", "passed", tested)
checkpoint("add verified regression")
verify("advance before decision", "Integration", True, '"allowed": true')
proof("acceptance", "accepted", tested)
closed = checkpoint("legitimate acceptance addition")
verify("legitimate evidence update", "Closeout", True, '"allowed": true')
for field, value in [("owner", "other"), ("paths", ["other.md"]), ("objective", "replacement"),
                     ("commits", [tested]), ("integration", dict(status="pending")),
                     ("implementation", "active"), ("acceptance", dict(status="pending")),
                     ("regression", dict(status="not-run")), ("pending", ["reopen"])]:
    write(TASK, dict(task, **{field: value}))
    verify("protected " + field, "Audit", False, "changed" if field not in
           ("implementation", "pending") else ("regressed" if field == "implementation" else "reopened"))
write(TASK, dict(draft, owner="other", paths=["unrelated.md"]))
verify("replacement preflight", "Preflight", False, "completed identity")
write(TASK, task)
second = DOC + "Tasks/FIX-02.json"
(REPO / TASK).rename(REPO / "removed.json")
write(second, dict(draft, id="FIX-02"))
verify("deleted accepted ID", "Audit", False, "completed record removed")
write(second, task)
verify("renamed file", "Audit", False, "task filename mismatch")
(REPO / "removed.json").rename(REPO / TASK)
write(second, dict(draft, id="FIX-02"))

peer_task = new_project("Consumer")
consumer = REPO
write(TASK, peer_task)
peer_project = json.loads((REPO / DOC / "Project.json").read_bytes())
reference = dict(initiative="ADOPT-01", owner="Owner", referrer="Consumer",
                 anchor=draft["baseline"], destination="main", revision=closed,
                 task=ID, status="accepted")
peer_args = ["-Peer", "Owner=" + str(owner)]


def refer(ref):
    write(DOC + "Project.json", dict(peer_project, references=[ref]))


refer(reference)
verify("accepted foreign evidence", "Status", True, '"allowed": true')
refer(dict(reference, status="open"))
verify("contradictory foreign status", "Status", False, "contradictory foreign status")
refer(dict(reference, referrer="different"))
verify("wrong referring identity", "Audit", False, "contradictory referrer")
refer(dict(reference, owner="absent"))
verify("unavailable foreign destination", "Audit", False, "inaccessible foreign")
refer(reference)
REPO = owner
write("unrelated.md", "new regression input")
checkpoint("advance beyond tested inputs")
REPO = consumer
verify("stale foreign regression", "Audit", False, "stale foreign regression")
REPO = owner
write("guide.md", "successor")
write("asset.meta", "new dependency")
updated = checkpoint("legitimate successor")
REPO = consumer
verify("stale foreign content", "Audit", False, "stale foreign scope")
REPO = owner
successor = dict(task, id="FIX-02", baseline=closed, commits=[updated],
                 sourceTest=dict(status="not-run"),
                 integration=dict(status="verified", revision=updated),
                 regression=dict(status="not-run"), acceptance=dict(status="pending"))
write(second, successor)
write(TASK, dict(task, implementation="superseded", supersededBy="FIX-02"))
supersession = checkpoint("supersede with a distinct implementation")
verify("superseded historical proof", "Audit", True, '"allowed": true')
write(DOC + "Evidence/sourceTest.json", "corrupt")
verify("corrupt historical source", "Status", False, "sourceTest evidence hash mismatch")
write(DOC + "Evidence/sourceTest.json", git("show", "HEAD:" + DOC + "Evidence/sourceTest.json"))
write(DOC + "Evidence/acceptance.json", "corrupt")
verify("corrupt historical decision", "Audit", False, "acceptance evidence hash mismatch")
write(DOC + "Evidence/acceptance.json", git("show", "HEAD:" + DOC + "Evidence/acceptance.json"))
write(DOC + "Evidence/regression.json", "corrupt")
verify("corrupt historical test", "Status", False, "regression evidence hash mismatch")
write(DOC + "Evidence/regression.json", git("show", "HEAD:" + DOC + "Evidence/regression.json"))
REPO = consumer
verify("stale foreign record", "Audit", False, "stale foreign task")
refer(dict(reference, revision=supersession, status="superseded", supersededBy="FIX-02"))
verify("explicit foreign successor", "Status", True, '"allowed": true')
REPO = owner
write(DOC + "Evidence/regression.json", "corrupt")
checkpoint("foreign evidence loss")
REPO = consumer
verify("stale foreign proof", "Status", False, "stale foreign evidence")
REPO = owner
write(TASK, draft)
checkpoint("committed replacement")
verify("committed replacement blocked", "Preflight", False, "completed identity")
peer_args = []

draft = new_project("Text")
write(TASK, draft)
text_config = json.loads((REPO / DOC / "Project.json").read_bytes())
write("forbidden.txt", "retired\n")
forbidden = git("hash-object", "--no-filters", "forbidden.txt")
text_config["rejections"] = [dict(id="TEXT-01", path="forbidden.txt", blob=forbidden,
                                  reason="retired")]
write(DOC + "Project.json", text_config)
for crlf, attrs, data, blocked in [
        ("false", "text eol=lf", "retired\r\n", True),
        ("false", "text eol=crlf", "retired\r\n", True),
        ("true", "", "retired\r\n", True),
        ("false", "text eol=lf", "retired\n", True),
        ("input", "", "retired\n", True),
        ("false", "-text", "retired\r\n", False),
        ("true", "text", "different\r\n", False)]:
    git("config", "core.autocrlf", crlf)
    write(".gitattributes", ("*.txt " + attrs + "\n") if attrs else "")
    write("forbidden.txt", data)
    verify("text " + crlf + " " + attrs + (" CRLF" if "\r" in data else " LF"), "Status", not blocked,
           "rejected local change" if blocked else '"allowed": true')

draft = new_project("Instructions")
parallel = SUITE / "parallel-doc"
git("worktree", "add", "-q", "-b", "other", str(parallel), draft["baseline"])
for root in (parallel, REPO):
    write("AGENTS.md", "heading\nadded\nbody\n", root)
    transfer = checkpoint("independent guidance", root)
    if root == parallel:
        source_tip = transfer
write("AGENTS.md", "later\nheading\nadded\nbody\n")
later = checkpoint("preserve earlier block")
draft.update(paths=["AGENTS.md"], baseline=later)
write(TASK, draft)
verify("unreviewed instruction overlap", "Preflight", False, "parallel branch changes")
draft.update(instructionTransfer=dict(source=source_tip, via=transfer))
write(TASK, draft)
verify("verified instruction transfer", "Preflight", True, '"allowed": true')
write("AGENTS.md", "later\nheading\nbody\n")
checkpoint("remove the equivalent insertion")
verify("lost instruction transfer", "Preflight", False, "parallel branch changes")

# EP-09C. All relationships below belong to new, isolated repositories.
def finish_reference_task(draft):
    global task
    task = complete_draft(draft)
    tested = task["commits"][0]
    proof("regression", "passed", tested)
    proof("acceptance", "accepted", tested)
    return checkpoint("record tested and accepted implementation")


owner_task = new_project("LinkOwner")
link_owner = REPO
owner_revision = finish_reference_task(owner_task)
online = ["-Peer", "LinkOwner=" + str(link_owner)]
offline = ["-Peer", "LinkOwner=" + str(SUITE / "unavailable")]
project_path = DOC + "Project.json"


def establish(folder):
    global peer_args
    peer_args = online
    pending = new_project(folder)
    config = json.loads((REPO / project_path).read_bytes())
    ref = dict(initiative="KEEP-01", owner="LinkOwner", referrer=folder,
               anchor=owner_task["baseline"], destination="main", task=ID,
               revision=owner_revision, status="accepted")
    write(project_path, dict(config, references=[ref]))
    write(TASK, pending)
    checkpoint("establish dependency")
    return pending, config, ref


pending, config, link = establish("LostLink")
verify("live reference preflight", "Preflight", True, '"allowed": true')
peer_args = offline
verify("active owner unavailable", "Audit", False, "inaccessible foreign repository")
peer_args = online
lost = "removed or redirected initiative reference"
write(project_path, config)
verify("working removal", "Audit", False, lost)
git("add", "--", project_path)
write(project_path, dict(config, references=[link]))
verify("index-only removal", "Audit", False, lost)
write(project_path, dict(config, references=[]))
finish_reference_task(pending)
peer_args = offline
verify("committed removal offline", "Audit", False, lost)
verify("committed removal closeout offline", "Closeout", False, lost)
peer_args = online
verify("committed removal closeout online", "Closeout", False, lost)
write("later.txt", "unrelated")
checkpoint("advance after deletion")
verify("loss survives later commits", "Audit", False, lost)
write(project_path, dict(config, references=[link]))
checkpoint("restore after unauthorized gap")
verify("restored tip cannot hide historical removal", "Audit", False, lost)

for field, other_value in (("initiative", "RENAMED-01"), ("owner", "AnotherOwner"),
                           ("referrer", "AnotherConsumer"), ("task", "OTHER-02"),
                           ("anchor", "1" * 40), ("destination", "alternative")):
    pending, config, link = establish("Change-" + field)
    write(project_path, dict(config, references=[dict(link, **{field: other_value})]))
    verify("working identity " + field, "Preflight", False, lost)
    finish_reference_task(pending)
    verify("committed identity " + field, "Audit", False, lost)
    verify("committed closeout " + field, "Closeout", False, lost)


def disposition(action, successor=None, **overrides):
    name = DOC + "Evidence/" + link["initiative"] + "-disposition.json"
    decision = dict(kind="referenceDisposition", result="approved", action=action,
                    authority="Synthetic owner", decision="Reviewed dependency change",
                    reference=link)
    if successor:
        decision["successor"] = successor
    proof_data = dict(file=name, sha256=write(name, dict(decision, **overrides)))
    change = dict(action=action, proof=proof_data)
    if successor:
        change["successor"] = successor["initiative"]
    return dict(link, disposition=change)


pending, config, link = establish("Retirement")
retired = disposition("retire")
write(project_path, dict(config, references=[retired]))
peer_args = offline
verify("uncommitted retirement cannot waive owner", "Audit", False, "uncommitted or unknown disposition")
finish_reference_task(pending)
verify("approved retirement offline", "Audit", True, '"allowed": true')
verify("retired relationship closeout", "Closeout", True, '"allowed": true')
write(project_path, dict(config, references=[link]))
verify("cannot reopen retired identity", "Audit", False, "historical reference changed")
write(project_path, dict(config, references=[retired]))
approval = retired["disposition"]["proof"]["file"]
original = (REPO / approval).read_text()
write(approval, "damaged")
git("add", "--", approval)
write(approval, original)
verify("index-only approval corruption", "Audit", False, "reference approval missing or changed")
write(approval, "damaged")
verify("working retirement receipt corruption", "Audit", False, "reference approval missing or changed")
checkpoint("commit changed approval")
verify("committed retirement receipt corruption", "Closeout", False, "reference approval missing or changed")

for folder, changes in (("Denied", dict(result="denied")), ("Blank", dict(authority=" ")),
                        ("Unrelated", dict(reference={"initiative": "OTHER-01"}))):
    pending, config, link = establish(folder)
    write(project_path, dict(config, references=[disposition("retire", **changes)]))
    finish_reference_task(pending)
    verify("invalid retirement " + folder, "Closeout", False, "invalid reference approval")

pending, config, link = establish("Replacement")
replacement = dict(link, initiative="KEEP-02")
old_link = disposition("supersede", replacement)
write(project_path, dict(config, references=[old_link, replacement]))
finish_reference_task(pending)
verify("documented supersession", "Closeout", True, '"allowed": true')
peer_args = offline
verify("successor remains live", "Audit", False, "inaccessible foreign repository")
peer_args = online
write(project_path, dict(config, references=[old_link]))
checkpoint("drop successor")
verify("cannot lose successor", "Audit", False, lost)

pending, config, link = establish("MissingSuccessor")
replacement = dict(link, initiative="MISSING-02")
write(project_path, dict(config, references=[disposition("supersede", replacement)]))
finish_reference_task(pending)
verify("dangling supersession", "Closeout", False, "needs a live successor")

# Exact dependency reviews exercise the normal entry point, including its schema gate.
peer_args = []
ID = "FIX-01"
TASK = DOC + "Tasks/" + ID + ".json"
REPO = SUITE / "dependencies"
REPO.mkdir()
git("init", "-q", "-b", "main")
write(".gitattributes", "*.cs text eol=lf\n")
write("actor.cs", "old\n")
write("other.cs", "old\n")
origin = checkpoint("old version")
legacy = SUITE / "historical"
git("worktree", "add", "-q", "-b", "legacy", str(legacy), origin)
write("actor.cs", "new\n")
write("extra.cs", "new\n")
version = checkpoint("integrated")
write("independent", "next")
baseline = checkpoint("review baseline")
write(DOC + "Project.json", dict(version=1, name="Fixture", anchor=origin,
      destination="main", rejections=[], initiatives=["Keep history"]))
identity = dict(repository="Fixture", anchor=origin, task=ID, baseline=baseline, destination="main")
proof_path = DOC + "Evidence/" + ID + "-dependencies.json"
entries = []


def register(rows):
    proof = dict(file=proof_path, sha256=write(proof_path, dict(identity, entries=rows)))
    write(TASK, dict(version=1, id=ID, owner="Reviewer", objective="Update module",
          criteria="Verify", branch="main", baseline=baseline, dependsOn=[],
          requires=[dict(path="extra.cs"), dict(path="other.cs")], paths=["actor.cs"],
          implementation="planned", preservation="working-copy", commits=[], localFiles={},
          integration=dict(status="pending"), sourceTest=dict(status="not-run"),
          regression=dict(status="not-run"), acceptance=dict(status="pending"),
          pending=["Verify"], next="Review", historicalDependencies=proof))
    checkpoint("register proof")


for path, status in [("actor.cs", " M"), ("extra.cs", "??")]:
    raw = write(path, "new\r\n", legacy)
    entries.append(dict(path=path, state=status, worktree=legacy.as_posix(), branch="legacy",
                        head=origin, recovery=version, recoverySha256=digest(REPO / path),
                        sha256=raw, blob=git("rev-parse", version + ":" + path),
                        normalization="git-clean", textAttributes=["set", "lf"], authority="Fixture user",
                        approval=dict(identity, path=path, sha256=raw, disposition="preserve-equivalent")))
    register(entries)
    verify("reviewed " + status, "Preflight", True, "reviewedDependencies")

write("actor.cs", "changed", legacy)
verify("raw drift", "Handoff", False, "historical content changed")
write("actor.cs", "new\r\n", legacy)
write("other.cs", "unapproved", legacy)
verify("unapproved additional path", "Status", False, "parallel change")
write("other.cs", "old\n", legacy)
parallel = SUITE / "active"
git("worktree", "add", "-q", "-b", "active", str(parallel), baseline)
write("actor.cs", "in progress", parallel)
verify("different active checkout", "Preflight", False, "parallel change")
write("actor.cs", "new\n", parallel)
row = entries[0]
for label, change, marker in [
    ("branch mismatch", dict(branch="elsewhere"), "historical dependency drift"),
    ("head mismatch", dict(head=version), "historical dependency drift"),
    ("staged mismatch", dict(state="??"), "historical dependency drift"),
    ("missing recovery", dict(recovery="1" * 40), "Git rev-parse"),
    ("corrupt recovery", dict(recoverySha256="0" * 64), "invalid dependency recovery"),
    ("wrong task", dict(approval=dict(row["approval"], task="FIX-02")), "wrong dependency approval"),
    ("wrong repository", dict(approval=dict(row["approval"], repository="Other")), "wrong dependency approval"),
    ("wrong disposition", dict(approval=dict(row["approval"], disposition="active")), "wrong dependency approval"),
    ("wrong attributes", dict(textAttributes=["unset", "lf"]), "historical normalization mismatch"),
    ("wrong destination blob", dict(blob="0" * 40), "wrong dependency blob")]:
    register([dict(row, **change), entries[1]])
    verify(label, "Preflight", False, marker)
register(entries)
write("actor.cs", "approved later version\n")
checkpoint("advance destination independently")
verify("review survives later development", "Status", True, "reviewedDependencies")
write(proof_path, "tampered")
verify("uncommitted receipt corruption", "Handoff", False, "uncommitted dependency review")

# A conflicting input must remain read-only and recoverable, even before integration.
write(proof_path, git("show", "HEAD:" + proof_path))
old_bytes = b"retired implementation\r\n"
old_sha = write("other.cs", old_bytes.decode(), legacy)
old_oid = git("hash-object", "--path=other.cs", "other.cs", cwd=legacy)
current_oid = git("rev-parse", baseline + ":other.cs")
archive = DOC + "Evidence/Preserved/" + ID + "-" + hashlib.sha256(b"other.cs").hexdigest() + ".json"
approval = dict(identity, path="other.cs", sha256=old_sha, historicalBlob=old_oid,
                destinationBlob=current_oid, approvedBy="user", disposition="preserve-superseded")
retired = dict(path="other.cs", worktree=legacy.as_posix(), branch="legacy", state=" M",
               head=origin, normalization="git-clean", textAttributes=["set", "lf"],
               sha256=old_sha, blob=old_oid, destinationBlob=current_oid, recovery=archive,
               activity="inactive", authority="Fixture user", approval=approval,
               differences="Missing initialization", rationale="Retain integrated initialization")
record = json.loads((REPO / TASK).read_bytes())
record["requires"][1]["blob"] = current_oid


def preserve(candidate, task_record):
    doc = dict(identity, entries=entries + [candidate])
    task_record["historicalDependencies"]["sha256"] = write(proof_path, doc)
    write(TASK, task_record)
    checkpoint("scope the reviewed difference")


preserve(retired, record)
verify("no preserved copy", "Preflight", False, "missing preservation receipt")
copy = dict(review=retired, bytes=base64.b64encode(old_bytes).decode())
write(archive, copy)
checkpoint("preserve exact bytes")
verify("inactive conflict reviewed", "Preflight", True, "reviewedDependencies")
write("independent", "advanced")
checkpoint("later unrelated development")
verify("preserve across unrelated advancement", "Audit", True, "reviewedDependencies")
write("other.cs", "different", legacy)
verify("inactive content drift", "Status", False, "historical content changed")
write("other.cs", old_bytes.decode(), legacy)
git("add", "other.cs", cwd=legacy)
verify("staged historical bytes", "Audit", False, "historical dependency drift")
git("restore", "--staged", "other.cs", cwd=legacy)
write("other.cs", "active", parallel)
verify("second active developer", "Preflight", False, "parallel change")
write("other.cs", "old\n", parallel)
write(archive, dict(copy, bytes="YQ=="))
verify("damaged historical recovery", "Audit", False, "invalid preservation evidence")
git("add", archive)
write(archive, copy)
verify("index only recovery change", "Status", False, "staged supersession input")
git("add", archive)
for label, change, marker in [
        ("wrong user", dict(approval=dict(approval, approvedBy="agent")), "wrong supersession approval"),
        ("wrong scope", dict(approval=dict(approval, task="FIX-02")), "wrong supersession approval"),
        ("active conflict", dict(activity="active"), "missing inactive"),
        ("empty rationale", dict(rationale=" "), "missing inactive"),
        ("wrong destination", dict(destinationBlob=old_oid), "wrong supersession baseline"),
        ("reassigned history", dict(branch="active"), "invalid preservation evidence"),
        ("changed historical HEAD", dict(head=version), "invalid preservation evidence"),
        ("changed worktree", dict(worktree=parallel.as_posix()), "invalid preservation evidence")]:
    preserve(dict(retired, **change), record)
    verify(label, "Preflight", False, marker)
register(entries)
verify("lost committed approval", "Audit", False, "missing superseded dependency review")
preserve(retired, record)
write("other.cs", "unexpected")
verify("local replacement", "Handoff", False, "dirty supersession destination")
checkpoint("unreviewed dependent change")
verify("destination conflict", "Audit", False, "unapproved supersession destination")
write("other.cs", "old\n")
write("actor.cs", "owner implementation")
rev = checkpoint("verified consumer")
record.update(implementation="implemented", preservation="committed", commits=[rev],
              integration=dict(status="verified", revision=rev))
write(TASK, record)
checkpoint("record original integration")
write("other.cs", "approved newer dependency")
advanced = checkpoint("successor owns the new version")
write(TASK, dict(record, implementation="superseded", supersededBy="FIX-02"))
next_task = dict(record, id="FIX-02", baseline=rev, paths=["other.cs"], requires=[],
                 commits=[advanced], integration=dict(status="verified", revision=advanced))
del next_task["historicalDependencies"]
next_path = DOC + "Tasks/FIX-02.json"
write(next_path, next_task)
checkpoint("pending approval")
verify("unaccepted evolution", "Status", False, "unapproved supersession destination")
receipt_path = DOC + "Evidence/FIX-02-review.json"
checksum = write(receipt_path, dict(task="FIX-02", kind="acceptance", result="accepted",
                 revision=advanced, authority="Fixture user", decision="Approve new implementation"))
next_task["acceptance"] = dict(status="accepted", proof=dict(file=receipt_path, sha256=checksum))
write(next_path, next_task)
checkpoint("authorize new version")
verify("verified and accepted successor for original task", "Handoff", True, "reviewedDependencies")
verify("no inherited exemption for successor", "Audit", False, "parallel change")
write(archive, dict(copy, bytes="YQ=="))
checkpoint("damage committed recovery")
verify("lost recovery after succession", "Handoff", False, "preservation receipt changed")


# Committed history is separate from linked worktree content.
def historical_branch(folder, change=None, delegated=False):
    draft = new_project(folder)
    anchor = draft["baseline"]
    path = "asset.meta"
    checkpoint("project identity")
    git("switch", "-qc", "old")
    write(path, "archived")
    write("additional", "old")
    tip = checkpoint("original historical branch")
    git("switch", "-q", "main")
    write(path, "current")
    write("additional", "new")
    baseline = checkpoint("current")
    pin = git("rev-parse", baseline + ":" + path)
    draft.update(baseline=baseline, requires=[dict(path=path, blob=pin)])
    identity = dict(repository=folder, anchor=anchor, task=ID, baseline=baseline, destination="main")
    name = DOC + "Evidence/Preserved/" + ID + "-" + hashlib.sha256(b"refs/heads/old\0asset.meta").hexdigest() + ".json"
    binding = dict(branch="old", head=tip, mode="100644", destinationMode="100644",
                   reviewer="Fixture reviewer", authorization="Scoped fixture decision",
                   approvedBy="delegated" if delegated else "user")
    candidate = dict(**binding, activity="inactive", state="committed", path=path,
                     sha256=hashlib.sha256(b"archived").hexdigest(),
                     blob=git("rev-parse", tip + ":" + path), destinationBlob=pin, recovery=name,
                     differences="Replaced marker", rationale="Keep current identity", authority="Fixture user")
    candidate["approval"] = dict(identity, **binding, path=path, sha256=candidate["sha256"],
                                 disposition="preserve-superseded", historicalBlob=candidate["blob"],
                                 destinationBlob=pin)
    if change:
        change(candidate, draft)
    write(TASK, draft)
    checkpoint("before approval")
    if not change and not delegated:
        verify("no historical waiver", "Preflight", False, "parallel branch changes")
    proof = write(proof_path, dict(identity, entries=[candidate]))
    draft["historicalDependencies"] = dict(file=proof_path, sha256=proof)
    write(TASK, draft)
    if not change and not delegated:
        verify("interrupted committed review", "Preflight", False, "missing or irregular file")
    checkpoint("review")
    if not change and not delegated:
        verify("absent historical bytes", "Preflight", False, "missing preservation receipt")
    write(name, dict(review=candidate, bytes=base64.b64encode(b"archived").decode()))
    checkpoint("preservation")
    return draft, name, tip


draft, backup, tip = historical_branch("PreservedBranch")
verify("committed branch without checkout", "Preflight", True, "refs/heads/old")
write("independent", "safe")
checkpoint("unrelated")
verify("unchanged committed input on descendant", "Preflight", True, "reviewedBranches")
linked = SUITE / "linked-branch"
git("worktree", "add", "-q", str(linked), "old")
verify("clean linked committed branch", "Preflight", True, "reviewedBranches")
write("asset.meta", "active", linked)
verify("linked active edits", "Status", False, "active change on preserved branch")
git("add", "asset.meta", cwd=linked)
verify("linked staged edits", "Handoff", False, "active change on preserved branch")
checkpoint("drift", linked)
verify("historical tip moved", "Audit", False, "preserved branch drift")

draft, backup, tip = historical_branch("Delegated", delegated=True)
verify("scoped delegated branch", "Preflight", True, "reviewedBranches")
git("branch", "-m", "old", "renamed")
verify("branch renamed", "Audit", False, "invalid preserved branch")
git("branch", "-m", "renamed", "old")
git("branch", "competing", tip)
verify("unreviewed second ref", "Preflight", False, "refs/heads/competing")
git("branch", "-D", "competing")
git("branch", "-D", "old")
verify("branch removed", "Closeout", False, "invalid preserved branch")
git("branch", "old", tip)
verify("recovered committed identity", "Preflight", True, "reviewedBranches")
write("asset.meta", "replacement")
checkpoint("unapproved replacement")
verify("unauthorized committed replacement", "Status", False, "unapproved supersession destination")

for number, (label, mutate, error) in enumerate([
        ("wrong historical mode", lambda c, t: c.update(mode="100755"), "invalid committed identities"),
        ("wrong baseline mode", lambda c, t: c.update(destinationMode="100755"), "invalid committed identities"),
        ("false historical blob", lambda c, t: c.update(blob="0"*40), "invalid committed identities"),
        ("false historical digest", lambda c, t: c.update(sha256="0"*64), "invalid committed identities"),
        ("inactive approval absent", lambda c, t: c.update(activity="active"), "missing inactive"),
        ("missing delegation", lambda c, t: c.update(authorization=" "), "missing committed authorization"),
        ("reviewer reassigned", lambda c, t: c["approval"].update(reviewer="Else"), "wrong supersession approval"),
        ("task mismatch", lambda c, t: c["approval"].update(task="OTHER"), "wrong supersession approval"),
        ("additional conflict", lambda c, t: t["requires"].append(dict(path="additional")), "parallel branch changes"),
        ("owned path cannot inherit", lambda c, t: t.update(paths=["asset.meta"]), "needs pinned dependency")
]):
    historical_branch("BranchCase" + str(number), mutate)
    verify(label, "Preflight", False, error)

draft, backup, tip = historical_branch("RecoveryDrift", delegated=True)
write(backup, "tampered")
verify("branch recovery drift", "Audit", False, "invalid preservation evidence")
checkpoint("tamper with receipt")
verify("committed recovery drift", "Status", False, "preservation receipt changed")

print(f"{len(passed)} checks passed, all gate snapshots unchanged")
