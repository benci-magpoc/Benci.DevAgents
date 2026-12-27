"""Read-only semantic checks. Enter via Test-DevelopmentContinuity.ps1 (schema gate)."""
import base64
import hashlib
import json
import os
from pathlib import Path
import stat
import sqlite3
import subprocess
import sys
from functools import cache

ROOT = Path(sys.argv[1])
REQUEST = sys.argv[2].lower()
MODE = "preflight" if REQUEST == "preview" else REQUEST
SELECT = sys.argv[3].removeprefix("id=")
INTAKE = sys.argv[4].removeprefix("intake=")
LEDGER = "Documentation/Development/"
PROJECT = LEDGER + "Project.json"
errors, risks = [], []


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(items):
    require(len(items) == len(dict(items)), "duplicate JSON key")
    return dict(items)


def decode(data):
    return json.loads(data, object_pairs_hook=unique)


def git(*args, cwd=ROOT, boolean=False, data=None):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    cmd = ["git", "--no-optional-locks", "--no-lazy-fetch", "--no-replace-objects",
           "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false",
           "--literal-pathspecs", *args]
    proc = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, input=data)
    if boolean and proc.returncode in (0, 1):
        return proc.returncode == 0
    require(proc.returncode == 0, f"Git {args[0]} failed at {cwd}")
    return proc.stdout


def lines(*args, cwd=ROOT):
    return git(*args, cwd=cwd).decode().strip().splitlines()


def nul(*args, cwd=ROOT):
    # Options after a pathspec separator are interpreted as paths.
    end = args.index("--") if "--" in args else len(args)
    return git(*args[:end], "-z", *args[end:], cwd=cwd).decode().rstrip("\0").split("\0")


@cache
def commit(ref):
    value = git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()
    require(ref.startswith("refs/heads/") or value == ref, "expected exact commit " + ref)
    return value


@cache
def ancestor(old, new):
    return git("merge-base", "--is-ancestor", commit(old), commit(new), boolean=True)


@cache
def tree(rev):
    entries = {}
    for row in nul("ls-tree", "-r", rev):
        if row:
            meta, name = row.split("\t", 1)
            mode, kind, oid = meta.split()
            entries[name] = (mode, oid)
    return entries


def blob(rev, name):
    mode, oid = tree(rev).get(name, (None, None))
    require(mode in ("100644", "100755"), "missing or irregular file " + name)
    return git("cat-file", "blob", oid)


def local(name, root=ROOT):
    path = root
    for part in name.split("/"):
        require(part not in ("", ".", "..") and part.lower() != ".git"
                and not part.endswith((" ", ".")) and ":" not in part and "\\" not in part,
                "unsafe relative path " + name)
        path = path / part
        if os.path.lexists(path):
            info = path.lstat()
            require(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0)
                    & stat.FILE_ATTRIBUTE_REPARSE_POINT, "linked path " + name)
    return path


def sha(data):
    return hashlib.sha256(data).hexdigest()


def worktrees():
    pending = {}
    for part in [*nul("worktree", "list", "--porcelain"), ""]:
        key, _, value = part.partition(" ")
        if key:
            pending[key] = value
        elif pending:
            yield pending
            pending = {}


def protect_completed(dest, tasks):
    """Check committed transitions too, even when the replacement is already at HEAD."""
    locked = {}

    def observe(name, record):
        old = locked.get(name)
        if old:
            require(record is not None, "completed record removed or renamed " + name)
            mutable = {"next", "pending", "implementation", "supersededBy",
                       "sourceTest", "regression", "acceptance"}
            # An integration may advance to its coordinated test revision before
            # any destination evidence exists. Never repoint an existing receipt.
            if (old["regression"]["status"] == "not-run" and
                    old["acceptance"]["status"] == "pending" and
                    record["integration"]["status"] == "verified" and
                    ancestor(old["integration"]["revision"], record["integration"]["revision"])):
                mutable.add("integration")
            require(all(old.get(k) == record.get(k) for k in old.keys() | record.keys()
                        if k not in mutable), "completed identity or scope changed " + name)
            if old["implementation"] == "superseded":
                require(record["implementation"] == "superseded" and
                        record.get("supersededBy") == old["supersededBy"],
                        "historical supersession changed " + name)
            else:
                require(record["implementation"] == "implemented" or
                        (record["implementation"] == "superseded" and record.get("supersededBy")),
                        "completed lifecycle regressed " + name)
            for field in ("sourceTest", "regression", "acceptance"):
                if "proof" in old[field]:
                    require(record[field] == old[field], "historical proof changed " + name)
            require(old["pending"] or not record["pending"], "completed task reopened " + name)
        if record and record["integration"]["status"] == "verified":
            require(name == LEDGER + "Tasks/" + record["id"] + ".json",
                    "historical task filename mismatch")
            locked[name] = record

    require(lines("rev-parse", "--is-shallow-repository") == ["false"],
            "complete local history required")
    changes = git("log", "--first-parent", "--reverse", "--raw", "--no-abbrev",
                  "--no-renames", "--format=", "-z", dest, "--", LEDGER + "Tasks")
    rows = iter(changes.decode().rstrip("\0").split("\0"))
    for meta in rows:
        if not meta:
            continue
        name = next(rows, "")
        require(name.endswith(".json"), "invalid historical task path")
        oid, action = meta.split()[-2:]
        observe(name, None if action == "D" else decode(git("cat-file", "blob", oid)))
    for name, record in list(locked.items()):
        observe(name, tasks.get(record["id"]))


REFERENCE_IDENTITY = ("initiative", "owner", "referrer", "anchor", "destination", "task")


def reference_map(project):
    refs = project.get("references", [])
    by_id = {ref["initiative"]: ref for ref in refs}
    require(len(by_id) == len(refs), "duplicate initiative reference")
    return by_id


def verify_disposition(old, current, revision, dest):
    """Bind an explicit local approval to the last active pin and replacement, if any."""
    key = old["initiative"]
    change = current[key]["disposition"]
    action = change["action"]
    proof = change["proof"]
    require(current[key] == dict(old, disposition=change), key + " changed during disposition")
    require(action in ("retire", "supersede"), key + " invalid reference disposition")
    successor = None
    if action == "supersede":
        successor = current.get(change.get("successor"))
        require(successor and "disposition" not in successor, key + " needs a live successor")
    else:
        require("successor" not in change, key + " retirement cannot redirect")

    name = LEDGER + "Evidence/" + key + "-disposition.json"
    require(proof["file"] == name, key + " invalid disposition receipt path")
    data = blob(dest, name)
    require(sha(data) == proof["sha256"] and local(name).read_bytes() == data and
            git("cat-file", "blob", revision + ":" + name) == data and
            git("cat-file", "blob", ":" + name) == data,
            key + " reference approval missing or changed")
    evidence = decode(data)
    require(evidence.get("kind") == "referenceDisposition" and
            evidence.get("result") == "approved" and evidence.get("action") == action and
            evidence.get("reference") == old and evidence.get("successor") == successor and
            all(isinstance(evidence.get(k), str) and evidence[k].strip()
                for k in ("authority", "decision")), key + " invalid reference approval")


def protect_references(config, dest):
    """Check the authoritative history, index and working ledger independently."""
    previous = {}

    def compare(current, revision=None):
        for key, old in previous.items():
            new = current.get(key)
            require(new and all(old[k] == new[k] for k in REFERENCE_IDENTITY),
                    key + " removed or redirected initiative reference")
            if "disposition" in old:
                require(new == old, key + " historical reference changed")
        for key, ref in current.items():
            if "disposition" in ref and "disposition" not in previous.get(key, {}):
                require(key in previous and revision, key + " uncommitted or unknown disposition")
                verify_disposition(previous[key], current, revision, dest)

    # Read only revisions touching Project.json. Include removals and merge results.
    for rev in lines("rev-list", "--reverse", "--first-parent", dest, "--", PROJECT):
        entry = lines("ls-tree", rev, "--", PROJECT)
        current = reference_map(decode(git("cat-file", "blob", rev + ":" + PROJECT))) if entry else {}
        compare(current, rev)
        previous = current

    if previous:
        staged = lines("ls-files", "--stage", "--", PROJECT)
        require(len(staged) == 1 and staged[0].split()[2] == "0", "missing or conflicted project index")
        compare(reference_map(decode(git("cat-file", "blob", staged[0].split()[1]))))
    submitted = reference_map(config)
    compare(submitted)
    return [ref for ref in submitted.values() if "disposition" not in ref]


def check_references(config, dest):
    # Only the operator supplies paths. Read foreign Git objects without running peer code.
    peers = {}
    for pair in sys.argv[5:]:
        name, sep, path = pair.partition("=")
        require(sep and name and name not in peers, "invalid peer mapping")
        peers[name] = Path(path)
    for ref in protect_references(config, dest):
        label = ref["initiative"] + " "
        root = peers.get(ref["owner"])
        require(ref["referrer"] == config["name"] and ref["owner"] != config["name"],
                label + "contradictory referrer")
        require(root and root.is_absolute() and root.is_dir() and root != ROOT and
                lines("rev-parse", "--show-toplevel", cwd=root) == [root.as_posix()],
                label + "inaccessible foreign repository")

        def read_at(rev, name):
            return git("cat-file", "blob", rev + ":" + name, cwd=root)

        branch = "refs/heads/" + ref["destination"]
        git("check-ref-format", branch, cwd=root)
        tip = lines("rev-parse", "--verify", branch, cwd=root)[0]
        pin = ref["revision"]
        require(git("merge-base", "--is-ancestor", pin, tip, boolean=True, cwd=root) and
                git("merge-base", "--is-ancestor", ref["anchor"], pin, boolean=True, cwd=root),
                label + "stale foreign revision")
        path = LEDGER + "Tasks/" + ref["task"] + ".json"
        for rev in (pin, tip):
            project = decode(read_at(rev, PROJECT))
            require(project["name"] == ref["owner"] and project["anchor"] == ref["anchor"]
                    and project["destination"] == ref["destination"],
                    label + "contradictory foreign identity")
        record = decode(read_at(pin, path))
        require(record == decode(read_at(tip, path)), label + "stale foreign task")
        integrated = record["integration"]["status"] == "verified"
        accepted = record["acceptance"]["status"] == "accepted"
        status = ("superseded" if record["implementation"] == "superseded" else
                  "accepted" if accepted else "integrated" if integrated else "open")
        require((not integrated or record["implementation"] in ("implemented", "superseded")) and
                record["implementation"] not in ("rejected", "deferred") and
                record["id"] == ref["task"] and status == ref["status"] and
                record.get("supersededBy") == ref.get("supersededBy") and
                (status == "superseded") == bool(ref.get("supersededBy")),
                label + "contradictory foreign status")
        if status == "superseded":
            require(integrated, label + "unverified historical reference")
            successor = decode(read_at(tip, LEDGER + "Tasks/" + ref["supersededBy"] + ".json"))
            require(successor["id"] == ref["supersededBy"] != record["id"] and
                    successor["integration"]["status"] == "verified",
                    label + "unverified foreign successor")
        if integrated:
            at = record["integration"]["revision"]
            require(record["preservation"] == "committed" and record["commits"] and
                    git("merge-base", "--is-ancestor", at, pin, cwd=root, boolean=True),
                    label + "unverified foreign integration")
            if status != "superseded":
                require(not git("diff", "--no-ext-diff", "--name-only", at, tip, "--",
                                *sorted(inputs(record)), cwd=root), label + "stale foreign scope")
            if status != "superseded" and record["regression"]["status"] == "passed":
                require(only_ledger_delta(at, tip, root), label + "stale foreign regression")
        if accepted:
            require(integrated and record["regression"]["status"] == "passed" and
                    not record["pending"], label + "incomplete foreign acceptance")
        for field in ("sourceTest", "regression", "acceptance"):
            state = record[field]
            if state["status"] in ("not-run", "pending", "deferred"):
                continue
            proof = state["proof"]
            name = proof["file"]
            require(name.startswith(LEDGER + "Evidence/") and ".." not in name.split("/"),
                    label + "invalid foreign receipt")
            content = read_at(pin, name)
            require(content == read_at(tip, name) and sha(content) == proof["sha256"],
                    label + "stale foreign evidence")
            revision = record["commits"][-1] if field == "sourceTest" else record["integration"]["revision"]
            validate_receipt(record, field, revision, content)
        require(lines("rev-parse", "--verify", branch, cwd=root) == [tip],
                label + "foreign destination moved")


def transferred_instructions(task, rev, fork, dest):
    """Recognize only an identical historical transfer of a still-intact insertion."""
    proof = task.get("instructionTransfer")
    if not proof or proof["source"] != rev:
        return False
    path = "AGENTS.md"
    via = proof["via"]
    if not (ancestor(fork, via) and ancestor(via, task["baseline"]) and
            tree(via).get(path) == tree(rev).get(path)):
        return False
    before, after = (blob(x, path).splitlines(keepends=True) for x in (fork, rev))
    i = next((i for i, pair in enumerate(zip(before, after)) if pair[0] != pair[1]), len(before))
    length = len(after) - len(before)
    added = b"".join(after[i:i + length])
    return (length > 0 and added.strip() and before[i:] == after[i + length:] and
            all(added in blob(x, path) for x in (task["baseline"], dest)))


def branch_overlaps(task, head, dest, reviewed):
    # Include branches without a linked checkout. Ignore historical ancestors.
    overlaps = {}
    for row in lines("for-each-ref", "--format=%(objectname) %(refname)", "refs/heads"):
        rev, ref = row.split(" ", 1)
        if ancestor(rev, head) or ancestor(rev, dest):
            continue
        fork = git("merge-base", rev, dest).decode().strip()
        matches = [name for name in inputs(task) | {LEDGER + "Tasks/" + task["id"] + ".json"}
                   if tree(rev).get(name) not in (tree(fork).get(name), tree(head).get(name),
                                                 tree(dest).get(name))]
        if "AGENTS.md" in matches and transferred_instructions(task, rev, fork, dest):
            matches.remove("AGENTS.md")
        matches = [path for path in matches if (task["id"], ref, rev, path) not in reviewed]
        for path in list(matches):
            if independent_write(task, ref, path):
                matches.remove(path)
                warn_shared(task, ref, path)
        if matches:
            overlaps[ref] = sorted(matches)
    return overlaps


def historical_reviews(tasks, dest, destination):
    """A committed task can identify one preserved README on an ancestor checkout."""
    reviews = {}
    for key, task in tasks.items():
        if "historicalOverlap" not in task:
            continue
        proof = task["historicalOverlap"]
        path = LEDGER + "Evidence/" + key + "-overlap.json"
        require(proof["file"] == path, "invalid historical review path")
        data = local(path).read_bytes()
        require(sha(data) == proof["sha256"] and blob(dest, path) == data,
                "historical review not committed or changed")
        saved = decode(blob(dest, LEDGER + "Tasks/" + key + ".json"))
        require(saved.get("historicalOverlap") == proof, "unregistered historical review")
        review = decode(data)
        for field, value in (("task", key), ("baseline", task["baseline"]),
                             ("destination", destination), ("path", "README.md")):
            require(review.get(field) == value, "invalid historical review " + field)
        require(task["branch"] == destination and "README.md" in task["paths"]
                and "README.md" in saved["paths"] and saved["baseline"] == task["baseline"]
                and all(p.endswith(".md") for p in task["paths"])
                and not any(p["path"] == "README.md" for p in task["requires"]),
                "historical review outside documentation scope")
        for field in ("authority", "decision", "worktree", "branch", "head", "recovery", "sha256"):
            require(isinstance(review.get(field), str) and review[field].strip(),
                    "missing historical review " + field)
        require(review["branch"] != destination and ancestor(review["head"], task["baseline"]),
                "historical head outside baseline")
        if SELECT == key and MODE == "preflight" and task["integration"]["status"] != "verified":
            require(records_only(task["baseline"], dest), "historical review baseline changed")
        if SELECT == key or (not SELECT and all(
                k == key or t["implementation"] == "superseded" or "README.md" not in inputs(t)
                for k, t in tasks.items())):
            reviews[key] = review
    return reviews


def match_history(reviews, root, item, name, state):
    if name != "README.md" or state != " M":
        return None
    for key, review in reviews.items():
        if (item.get("branch") == "refs/heads/" + review["branch"]
                and item["HEAD"] == review["head"] and root == Path(review["worktree"])):
            data = local(name, root).read_bytes()
            # A separate clone without this worktree need not possess a local stash.
            require(ancestor(review["head"], review["recovery"]), "unrelated recovery")
            saved = blob(review["recovery"], name)
            require(sha(data) == review["sha256"] and
                    saved in (data, data.replace(b"\\r\\n", b"\\n")),
                    "historical README or recovery changed")
            require(blob(item["HEAD"], name) != saved, "empty historical delta")
            return key
    return None


PRESERVED = LEDGER + "Evidence/Preserved/"


def preserved_history(dest):
    # A committed preservation receipt remains required even for a planned task.
    names = [p for p in lines("log", "--first-parent", "--no-renames", "--format=",
                              "--name-only", dest, "--", PRESERVED) if p]
    require(len(names) == len(set(names)), "preservation receipt changed or removed")
    return set(names)


def committed_identity(row, identity, entry):
    """Bind a historical ref, never a worktree exemption or a path-only waiver."""
    branch = row["branch"]
    ref = "refs/heads/" + branch
    path = row["path"]
    tip = row["head"]
    require(branch != identity["destination"] and "worktree" not in row and
            git("check-ref-format", ref, boolean=True) and
            ref in lines("for-each-ref", "--format=%(refname)", ref) and
            not git("symbolic-ref", "-q", ref, boolean=True), "invalid preserved branch")
    require(commit(ref) == tip and commit(tip) == tip, "preserved branch drift " + ref)
    base = identity["baseline"]
    fork = git("merge-base", tip, base).decode().strip()
    source = tree(tip).get(path)
    require(fork != tip and fork != base and ancestor(identity["anchor"], fork) and
            source != tree(fork).get(path) and source == (row["mode"], row["blob"]) and
            entry[0] == row["destinationMode"] and sha(blob(tip, path)) == row["sha256"],
            "invalid committed identities " + path)
    require(row["approvedBy"] in ("user", "delegated") and
            all(isinstance(row[k], str) and row[k].strip() for k in ("reviewer", "authorization")),
            "missing committed authorization")
    return dict(branch=branch, head=tip, mode=source[0], destinationMode=entry[0],
                reviewer=row["reviewer"], authorization=row["authorization"],
                approvedBy=row["approvedBy"])


# The reviewed record is shipped by the trusted validator, never by a project.
# It has no wildcard or project-supplied opt-in. All normal reservations still apply.
MAP01_REVIEW = "0fa51632b3e0aae88d5ed6db06ab7592fc432c1d4516314bf922c735f8d15b6e"
write_review = {}
source_parent = None


def preserved_writes(tasks, config, dest):
    if config["name"] != "RogueAndExile" or "MVR-08-10" not in tasks:
        return {}, None
    data = local("map01-preservation.json", Path(__file__).resolve().parent).read_bytes()
    require(sha(data.replace(b"\r\n", b"\n")) == MAP01_REVIEW, "changed preservation authority")
    review = decode(data)
    key = review["task"]
    task = tasks[key]
    require((config["name"], config["anchor"], config["destination"]) ==
            (review["repository"], review["anchor"], review["destination"]) and
            all(task[k] == review[k] for k in ("branch", "owner")) and
            task["id"] == key and records_only(review["baseline"], task["baseline"]),
            "wrong preservation owner or baseline")
    inventory = {item.get("branch"): item for item in worktrees() if item.get("branch")}
    for field, ref in (("source", task["branch"]), ("root", config["destination"])):
        require(Path(inventory["refs/heads/" + ref]["worktree"]).as_posix() == review[field],
                "wrong preserved transfer checkout")
    pins = tree(task["baseline"])
    for row in review["local"] + review["committed"]:
        name = row["path"]
        require(name in task["paths"] and
                pins.get(name) == ("100644", row.get("destinationBlob", row.get("production"))),
                "unowned or changed transfer input " + name)
        item = inventory["refs/heads/" + row["branch"]]
        require(item["HEAD"] == row["head"] and Path(item["worktree"]).as_posix() == row["worktree"],
                "moved preserved checkout " + name)
        if "state" not in row:
            require(tree(row["head"]).get(name) == ("100644", row["blob"]),
                    "changed historical branch blob " + name)
    # In the isolated source only, compare the index and working bytes of owned
    # outputs against the source HEAD. All historical ledger files still use dest.
    parent = None
    if ROOT.as_posix() == review["source"] and SELECT == key:
        parent = inventory["refs/heads/" + task["branch"]]["HEAD"]
        require(ancestor(task["baseline"], parent), "wrong preservation source")
    return review, parent


def preserved_successor(key, task, path, tasks):
    # A previously superseded task has an immutable lifecycle link. Only its
    # explicitly reviewed file can have a separate, accepted content successor.
    pin = write_review.get("historical", {}).get(key)
    if pin and path in pin["paths"]:
        require(task.get("supersededBy") == pin["successor"], "changed historical link")
        return tasks[write_review["task"]]
    return tasks.get(task.get("supersededBy"))


def add_preservation_checks(approved, branches):
    if not write_review:
        return
    key = write_review["task"]
    for row in write_review["local"]:
        token = (row["worktree"], row["path"], key)
        require(token not in approved, "duplicate preservation claim")
        approved[token] = row
    for row in write_review["committed"]:
        branches.add((key, "refs/heads/" + row["branch"], row["head"], row["path"]))


def recheck_preservation():
    for row in write_review.get("local", []):
        require(sha(local(row["path"], Path(row["worktree"])).read_bytes()) == row["sha256"],
                "historical bytes changed during inspection " + row["path"])



def superseded_dependency(row, identity, task, saved, tasks, dest, outstanding, review):
    path = row["path"]
    base = identity["baseline"]
    key = identity["task"]
    entry = tree(base).get(path)
    require(entry and entry[0] in ("100644", "100755") and entry[1] == row["destinationBlob"]
            and entry[1] != row["blob"], "wrong supersession baseline " + path)
    for record in (task, saved):
        require(path not in record["paths"] and
                {"path": path, "blob": entry[1]} in record["requires"],
                "supersession needs pinned dependency " + path)

    require(row["activity"] == "inactive" and
            all(isinstance(row[k], str) and row[k].strip()
                for k in ("authority", "differences", "rationale")), "missing inactive dependency review")
    binding = {"approvedBy": "user"}
    token = path
    if row["state"] == "committed":
        binding = committed_identity(row, identity, entry)
        token = "refs/heads/" + row["branch"] + "\0" + path
    require(row["approval"] == dict(identity, path=path, sha256=row["sha256"],
            historicalBlob=row["blob"], destinationBlob=entry[1], **binding,
            disposition="preserve-superseded"), "wrong supersession approval")

    name = PRESERVED + key + "-" + sha(token.encode()) + ".json"
    require(name in outstanding and row["recovery"] == name, "missing preservation receipt")
    outstanding.remove(name)
    data = blob(dest, name)
    proof = decode(data)
    require(data == local(name).read_bytes() and proof["review"] == row and
            sha(base64.b64decode(proof["bytes"], validate=True)) == row["sha256"],
            "invalid preservation evidence " + path)
    compare = dest
    if source_parent and any(row["path"] == path for row in write_review["local"]):
        compare = source_parent
    require(git("diff", "--cached", "--quiet", dest, "--", name, review,
                LEDGER + "Tasks/" + key + ".json", boolean=True) and
            git("diff", "--cached", "--quiet", compare, "--", path, boolean=True),
            "staged supersession input " + path)
    require(local(path).is_file() and git("diff", "--quiet", compare, "--", path, boolean=True),
            "dirty supersession destination " + path)

    # Later changes to this input need a verified, explicitly linked successor.
    if tree(dest).get(path) != entry:
        successor = preserved_successor(key, task, path, tasks)
        require(task["implementation"] == "superseded" and successor and
                successor["implementation"] == "implemented" and path in successor["paths"] and
                successor["integration"]["status"] == "verified" and
                successor["acceptance"]["status"] == "accepted" and
                tree(dest).get(path) == tree(successor["integration"]["revision"]).get(path)
                and path in tree(dest) and tree(dest)[path][1] != row["blob"],
                "unapproved supersession destination " + path)


def dependency_reviews(tasks, config, dest):
    """Only immutable, individually identified inputs may share a historical working copy."""
    outstanding = preserved_history(dest)
    approved, branches = {}, set()
    for key, task in tasks.items():
        proof = task.get("historicalDependencies")
        if not proof:
            continue
        name = LEDGER + "Evidence/" + key + "-dependencies.json"
        require(proof["file"] == name, "invalid dependency review path")
        data = blob(dest, name)
        saved = decode(blob(dest, LEDGER + "Tasks/" + key + ".json"))
        require(local(name).read_bytes() == data and sha(data) == proof["sha256"]
                and saved.get("historicalDependencies") == proof, "uncommitted dependency review")
        base = task["baseline"]
        require(base == saved["baseline"] and ancestor(base, dest) and
                saved["branch"] == task["branch"] == config["destination"],
                "invalid dependency baseline")
        review = decode(data)
        identity = dict(repository=config["name"], anchor=config["anchor"], task=key,
                        baseline=base, destination=config["destination"])
        require(all(review.get(k) == v for k, v in identity.items()), "wrong dependency identity")
        entries = review.get("entries")
        require(isinstance(entries, list) and entries, "empty dependency review")
        for row in entries:
            path = row["path"]
            require(path in inputs(saved) & inputs(task) and not path.startswith(LEDGER)
                    and not path.lower().endswith(".md"), "outside dependency scope " + path)
            if row["state"] == "committed":
                superseded_dependency(row, identity, task, saved, tasks, dest, outstanding, name)
                branches.add((key, "refs/heads/" + row["branch"], row["head"], path))
                continue
            root = Path(row["worktree"])
            require(root.is_absolute() and root.as_posix() == row["worktree"] and
                    row["branch"] != task["branch"] and row["state"] in (" M", "??"),
                    "invalid historical location or state")
            commit(row["head"])
            if row["approval"].get("disposition") == "preserve-superseded":
                superseded_dependency(row, identity, task, saved, tasks, dest, outstanding, name)
            else:
                require(row["approval"] == dict(identity, path=path, sha256=row["sha256"],
                        disposition="preserve-equivalent") and isinstance(row["authority"], str)
                        and row["authority"].strip(), "wrong dependency approval")
                entry = tree(base).get(path)
                require(entry and entry[0] in ("100644", "100755") and entry[1] == row["blob"],
                        "wrong dependency blob " + path)
                recovery = row["recovery"]
                require(ancestor(recovery, base) and tree(recovery).get(path) == entry and
                        sha(blob(recovery, path)) == row["recoverySha256"],
                        "invalid dependency recovery " + path)
            token = (row["worktree"], path, key)
            require(token not in approved, "duplicate dependency review")
            approved[token] = row
    require(not outstanding, "missing superseded dependency review")
    return approved, branches


def verify_dependency(row, root, item, dirty):
    path = row["path"]
    require(item["HEAD"] == row["head"] and item.get("branch") == "refs/heads/" + row["branch"]
            and dirty.get(path) == row["state"], "historical dependency drift " + path)
    file = local(path, root)
    require(file.is_file() and sha(file.read_bytes()) == row["sha256"],
            "historical content changed " + path)
    # Apply the checkout's Git text rules without ever invoking a custom clean filter.
    attrs = git("check-attr", "-z", "filter", "working-tree-encoding", "ident", "text", "eol",
                "--", path, cwd=root).decode().split("\0")[2::3]
    require(attrs[:3] == ["unspecified"] * 3 and attrs[3:] == row["textAttributes"]
            and row["normalization"] == "git-clean" and
            git("hash-object", "--path=" + path, "--", path, cwd=root).decode().strip() == row["blob"],
            "historical normalization mismatch " + path)


TASKS = LEDGER + "Tasks/"
OPEN = ("planned", "active", "interrupted", "implemented")


def pending(task):
    return task["implementation"] in OPEN and task["integration"]["status"] == "pending"


def conflicts(left, right):
    """Writers exclude other writers and readers. A read/read pair is safe."""
    def folded(names):
        return {p.casefold() for p in names}
    # A planned consumer that explicitly waits for its producer cannot yet read
    # those files. It still cannot reserve the same writes.
    waiting = right["implementation"] == "planned" and left["id"] in right["dependsOn"]
    reads_and_writes = right["paths"] if waiting else inputs(right)
    return ((folded(left["paths"]) & folded(reads_and_writes)) |
            (folded(right["paths"]) & folded(inputs(left))))


def validate_parallel_schema(config, records):
    # Apply the same trusted schema to the exact objects used for ownership.
    schema = Path(__file__).with_name("ledger-v1.schema.json")
    script = ("$ErrorActionPreference='Stop'; "
              "if (!(Test-Json -Json ([Console]::In.ReadToEnd()) "
              "-SchemaFile $env:CDA_SCHEMA)) {exit 1}")
    proc = subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-Command", script],
                          env=dict(os.environ, CDA_SCHEMA=str(schema)), capture_output=True,
                          input=json.dumps(dict(project=config, tasks=records)).encode())
    require(proc.returncode == 0, "invalid parallel task schema")


def parallel_records(root, item, dirty, dest, config, tasks):
    """Only a branch's own pending records and bound source receipts can be private."""
    head = item["HEAD"]
    changed = {name for name in dirty if name.casefold().startswith(LEDGER.casefold())}
    committed = set()
    if head != dest and not ancestor(head, dest):
        fork = git("merge-base", head, dest).decode().strip()
        committed = {p for p in nul("diff", "--no-renames", "--name-only", fork, head,
                                    "--", LEDGER) if p}
    names = changed | committed
    if not names:
        return {}, set()
    records = {}
    allowed = set()
    staged = []
    for name in sorted(names):
        if (scope and name not in changed and name in tree(dest)
                and tree(head).get(name) == tree(dest)[name]):
            # A byte-identical committed transfer has no independent writer.
            allowed.add(name)
            continue
        if not name.startswith(TASKS):
            continue
        path = local(name, root)
        require(path.is_file(), "missing parallel record " + name)
        task = decode(path.read_bytes())
        key = task["id"]
        require(name == TASKS + key + ".json" and item.get("branch") == "refs/heads/" + task["branch"],
                "wrong parallel owner " + name)
        identity = ("id", "branch", "owner", "baseline", "paths", "requires", "dependsOn")
        previous = tasks.get(key)
        if previous and not pending(previous):
            # A retained source checkout may still have its original pre-integration ledger.
            require(name not in changed and name in tree(dest) and
                    previous["integration"]["status"] == "verified" and
                    all(previous[k] == task[k] for k in (*identity, "commits", "sourceTest")),
                    "duplicate parallel task " + key)
            allowed.add(name)
            continue
        if previous:
            require(name in tree(dest) and previous == decode(blob(dest, name)),
                    "duplicate parallel task " + key)
        require(pending(task) and task["integration"] == {"status": "pending"} and
                task["regression"] == {"status": "not-run"} and
                task["acceptance"] == {"status": "pending"} and
                not {"historicalOverlap", "historicalDependencies", "supersededBy",
                     "instructionTransfer"}.intersection(task), "invalid parallel claim " + key)
        versions = [previous] if previous else []
        if name in tree(dest):
            versions.append(decode(blob(dest, name)))
        if name in tree(head):
            versions.append(decode(blob(head, name)))
        if dirty.get(name, " ")[0] not in (" ", "?"):
            staged_task = decode(git("cat-file", "blob", ":" + name, cwd=root))
            versions.append(staged_task)
            if staged_task != task:
                staged.append(staged_task)
        for prior in versions:
            require(pending(prior) and prior["acceptance"] == {"status": "pending"} and
                    prior["regression"] == {"status": "not-run"} and
                    all(prior[k] == task[k] for k in identity),
                    "parallel identity changed " + name)
        records[key] = task
        allowed.add(name)
    if records:
        validate_parallel_schema(config, [*records.values(), *staged])
    for key, task in records.items():
        base = task["baseline"]
        require(ancestor(config["anchor"], base) and ancestor(base, head) and ancestor(base, dest),
                "invalid parallel baseline " + key)
        for path in inputs(task):
            local(path, root)
            require(not path.casefold().startswith(LEDGER.casefold()), "invalid parallel path " + key)
        require(len({p.casefold() for p in task["paths"]}) == len(task["paths"]),
                "duplicate parallel path " + key)
        for dep in task["dependsOn"]:
            if dep not in tasks or tasks[dep]["integration"]["status"] != "verified":
                risks.append(f"{key} awaiting prerequisite {dep}")
        for req in task["requires"]:
            entry = tree(head).get(req["path"])
            require(entry and entry[0] in ("100644", "100755") and
                    req.get("blob", entry[1]) == entry[1], "invalid parallel dependency " + key)
        source = None
        for rev in task["commits"]:
            require(ancestor(source or base, rev) and ancestor(rev, head), "parallel source drift " + key)
            source = rev
        manifest = task["localFiles"]
        committed_source = task["preservation"] == "committed"
        require(not committed_source or (source and not manifest), "invalid parallel preservation " + key)
        require(manifest.keys() <= set(task["paths"]), "unowned parallel files " + key)
        if task["implementation"] == "implemented":
            if committed_source:
                require(all(tree(source).get(p) != tree(base).get(p) for p in task["paths"]),
                        "missing parallel implementation " + key)
            else:
                require(set(manifest) == set(task["paths"]), "missing parallel inventory " + key)
        if task["implementation"] == "interrupted":
            require((source or manifest) and set(dirty).intersection(task["paths"]) <= manifest.keys(),
                    "incomplete parallel recovery " + key)
        for name, digest in manifest.items():
            path = local(name, root)
            if not ((digest is None and not path.exists() and name in tree(base)) or
                    (path.is_file() and sha(path.read_bytes()) == digest)):
                require(task["implementation"] == "active" and task["sourceTest"]["status"] == "not-run",
                        "parallel local drift " + name)
                risks.append(f"{key} uncheckpointed change {name}")
        proof = task["sourceTest"].get("proof")
        require(bool(proof) == (task["sourceTest"]["status"] != "not-run"),
                "parallel source proof inconsistent " + key)
        if proof:
            name = proof["file"]
            require(name.startswith(LEDGER + "Evidence/") and name not in allowed and
                    (name not in tree(dest) or (name not in changed and tree(head).get(name) ==
                                               tree(dest)[name])), "parallel receipt collision " + name)
            data = local(name, root).read_bytes()
            require(sha(data) == proof["sha256"], "parallel receipt drift " + name)
            if dirty.get(name, " ")[0] not in (" ", "?"):
                require(git("cat-file", "blob", ":" + name, cwd=root) == data,
                        "parallel staged receipt drift " + name)
            revision = source if committed_source else working_revision(source or base, manifest)
            require(committed_source or (manifest and head == (source or base) and
                    task["implementation"] == "implemented"), "parallel source baseline changed " + key)
            validate_receipt(task, "sourceTest", revision, data)
            allowed.add(name)
    unexpected = names - allowed
    for name in sorted(unexpected):
        require(name not in changed and name in tree(dest) and tree(head).get(name) == tree(dest)[name],
                "unexpected parallel ledger change " + name)
    return records, allowed


def working_revision(base, manifest):
    return "sha256:" + sha(json.dumps([base, manifest], sort_keys=True, separators=(",", ":")).encode())


def protected_intake(task, dest, anchor):
    """Only a committed, accepted test chain can authenticate an operator-selected intake."""
    require(task["preservation"] == "committed" and task["integration"]["status"] == "verified"
            and task["sourceTest"]["status"] == task["regression"]["status"] == "passed"
            and task["acceptance"]["status"] == "accepted", "protected intake requires accepted tests")
    source = task["commits"][-1]
    at = task["integration"]["revision"]
    accepted = receipt(task, "acceptance", at, dest)
    tested = receipt(task, "sourceTest", source, dest)
    regression = receipt(task, "regression", at, dest)
    evidence = accepted["evidenceCommit"]
    require(accepted["sourceCommit"] == source and ancestor(at, evidence) and ancestor(evidence, dest)
            and regression["sourceTest"] == task["sourceTest"]["proof"]
            and tested["baseline"] == regression["baseline"] == task["baseline"],
            "unbound protected test chain")
    for field in ("sourceTest", "regression"):
        proof = task[field]["proof"]
        require(accepted[field] == proof and sha(blob(evidence, proof["file"])) == proof["sha256"],
                "unapproved protected evidence " + field)

    # Never follow a filename supplied by the project. Require the operator's local
    # absolute path, then authenticate the exact bytes before parsing any entries.
    path = Path(INTAKE)
    require(path.is_absolute() and not path.drive.startswith("\\\\") and path.name == "Intake.json"
            and path.parent.as_posix() == tested["evidenceRoot"].replace("\\", "/"),
            "unexpected protected intake path")
    file = local(path.relative_to(path.anchor).as_posix(), Path(path.anchor))
    require(file.is_file(), "missing protected intake")
    data = file.read_bytes()
    require(sha(data) == tested["sha256"]["Intake.json"], "protected intake hash mismatch")
    intake = decode(data)
    head = intake["head"]
    require(intake.get("task", SELECT) == SELECT and head == intake["baseline"]
            and intake["source"] == task["baseline"] and ancestor(anchor, head)
            and ancestor(head, task["baseline"]), "wrong protected intake baseline")
    protected = intake["protected"]
    require(isinstance(protected, dict) and protected
            and len({p.casefold() for p in protected}) == len(protected), "invalid protected map")
    for name in protected:
        local(name)
        entry = tree(head).get(name)
        require(not name.casefold().startswith(LEDGER.casefold()) and entry
                and entry[0] in ("100644", "100755")
                and all(tree(rev).get(name) == entry for rev in (task["baseline"], source, at, dest)),
                "unexpected protected path or tracked content " + name)
    return protected


def working_changes(root):
    return {row[3:]: row[:2] for row in nul("status", "--porcelain=v1", "--no-renames",
                                           "-uall", cwd=root) if row}


def file_stamp(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns,
            info.st_ctime_ns, getattr(info, "st_file_attributes", 0))


def regular_snapshot(path):
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_ino and before.st_nlink == 1 and
            not getattr(before, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            "unverifiable file identity " + str(path))
    data = path.read_bytes()
    require(file_stamp(before) == file_stamp(path.lstat()) and len(data) == before.st_size,
            "file changed during inspection, retry " + str(path))
    return file_stamp(before), data


def checkout(root, item, common):
    top, shared, directory, index, head = lines(
        "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-common-dir",
        "--git-dir", "--git-path", "index", "HEAD", cwd=root)
    require(top == root.as_posix() and common == shared and head == item["HEAD"],
            "unavailable worktree or changed HEAD " + str(root))
    return dict(root=top, commonDir=shared, gitDir=directory, index=index, head=head)


def index_snapshot(identity):
    path = Path(identity["index"])
    require(not os.path.lexists(str(path) + ".lock"), "index busy, retry " + str(path))
    stamp, data = regular_snapshot(path)
    return dict(indexStamp=stamp, indexSha256=sha(data))


def metadata_proof(root, item, name, dest):
    """Prove a porcelain ' M' is byte-identical. No EOL-only or filter waiver."""
    entry = tree(item["HEAD"]).get(name)
    if not entry or entry != tree(dest).get(name) or entry[0] not in ("100644", "100755"):
        return None
    mode, oid = entry
    path = local(name, root)
    if not path.is_file() or path.stat().st_nlink != 1:
        return None
    stamp, raw = regular_snapshot(path)
    if (mode != "100644" if os.name == "nt" else
            bool(stamp[2] & stat.S_IXUSR) != (mode == "100755")):
        return None
    # Fast rejection before querying Git for every real change. Also compare actual bytes.
    digest = hashlib.new({40: "sha1", 64: "sha256"}[len(oid)])
    digest.update(f"blob {len(raw)}\0".encode())
    digest.update(raw)
    if digest.hexdigest() != oid or raw != blob(item["HEAD"], name):
        return None
    if any(part not in os.listdir(parent) for parent, part in
           zip(path.parents, reversed(name.split("/")))):
        return None
    branch = item.get("branch")
    if not branch or lines("symbolic-ref", "HEAD", cwd=root) != [branch]:
        return None
    stage = git("ls-files", "--stage", "-v", "-z", "--", name, cwd=root)
    if stage != f"H {mode} {oid} 0\t{name}\0".encode():
        return None
    keys = ("filter", "working-tree-encoding", "ident", "crlf", "text", "eol")
    values = nul("check-attr", *keys, "--", name, cwd=root)
    attrs = dict(zip(keys, values[2::3], strict=True))
    if (values[::3] != [name] * len(keys) or values[1::3] != list(keys)
            or any(attrs[k] != "unspecified" for k in keys[:4])
            or attrs["text"] not in ("unspecified", "set", "unset", "auto")
            or attrs["eol"] not in ("unspecified", "lf", "crlf")):
        return None
    config = {key: lines("config", "--default", "unspecified", "--get", "core." + key,
                        cwd=root) for key in ("autocrlf", "eol", "safecrlf")}
    normalized = git("hash-object", "--path=" + name, "--stdin", cwd=root,
                     data=raw).decode().strip()
    if normalized != oid:
        return None
    return dict(classification="verified-identical", path=name, reported=" M", branch=branch,
                fileStamp=stamp, rawSha256=sha(raw), size=len(raw), normalized=normalized,
                stage=0, mode=mode, indexBlob=oid, headBlob=oid, destinationBlob=oid,
                destination=dest, attributes=attrs, config=config)


def verify_observations(observations, dest, common):
    for root, item, identity, reported, proofs in observations:
        for proof in proofs:
            require(metadata_proof(root, item, proof["path"], dest) == proof,
                    "identical content changed during inspection, retry " + proof["path"])
        require(working_changes(root) == reported and
                (checkout(root, item, common) | index_snapshot(identity)) == identity,
                "worktree or index changed during inspection, retry " + str(root))



def verify_preserved(protected, dirty):
    for name, digest in protected.items():
        require(dirty.get(name) == " M", "expected unstaged tracked modification " + name)
        path = local(name)
        require(path.is_file() and sha(path.read_bytes()) == digest, "changed protected file " + name)


def inspect_worktrees(focus, rules, reviews, dependencies, owners, branches, dest, config, tasks, protected):
    destination_changes = {}
    reservations = {key: t for key, t in tasks.items() if pending(t)}
    discovered = {}
    folded = {p.casefold() for p in focus}
    checked = set()
    output = []
    observations = []
    common = lines("rev-parse", "--path-format=absolute", "--git-common-dir")[0]
    inventory = list(worktrees())
    for item in inventory:
        if "bare" in item:
            continue
        root = Path(item["worktree"])
        identity = checkout(root, item, common)
        identity.update(index_snapshot(identity))
        reported = working_changes(root)
        dirty = reported.copy()
        proofs = []
        # Keep literal states for ownership, immutable history and intake contracts.
        reserved = {path for wt, path, _ in dependencies if wt == root.as_posix()}
        reserved.update(path for _, ref, _, path in branches if ref == item.get("branch"))
        if root == ROOT:
            reserved.update(protected)
        if any(Path(row["worktree"]) == root for row in reviews.values()):
            reserved.add("README.md")
        for name, state in reported.items():
            if (state != " M" or name in reserved or name.casefold().startswith(LEDGER.casefold())
                    or (name.casefold() not in folded and not (root == ROOT and MODE == "closeout"))):
                continue
            proof = metadata_proof(root, item, name, dest)
            if proof:
                proofs.append(proof)
                del dirty[name]
        observations.append((root, item, identity, reported, proofs))
        if root == ROOT:
            destination_changes = reported
        parallel, allowed = ({}, set()) if root == ROOT else parallel_records(
            root, item, dirty, dest, config, tasks)
        for key, task in parallel.items():
            require(key not in discovered, "duplicate parallel task " + key)
            discovered[key] = task
            reservations[key] = task
            risks.append(f"{key} pending on {root}")
        owned = {p for t in [*tasks.values(), *parallel.values()] if pending(t)
                 and "refs/heads/" + t["branch"] == item.get("branch") for p in t["paths"]}
        unexpected = sorted(p for p in dirty if p not in owned and not p.startswith(LEDGER))
        output.append(dict(root=str(root), branch=item.get("branch", "detached"),
                           head=item["HEAD"], changes=len(dirty), reportedChanges=len(reported),
                           verifiedIdentical=[identity | proof for proof in proofs],
                           parallelTasks=list(parallel.values()), outsideScope=len(unexpected),
                           examples=unexpected[:5],
                           overlap=sorted(p for p in dirty if p.casefold() in folded)))
        if parallel and unexpected:
            risks.append(f"unregistered parallel changes {root} {unexpected[:5]}")
        if allowed & dirty.keys():
            risks.append(f"uncommitted parallel records {root} {sorted(allowed & dirty.keys())}")
        for _, ref, tip, path in branches:
            if item.get("branch") == ref:
                require(item["HEAD"] == tip and path not in dirty,
                        "active change on preserved branch " + path)
        for token, row in dependencies.items():
            if root.as_posix() == token[0]:
                verify_dependency(row, root, item, dirty)
                checked.add(token)
        for name, state in dirty.items():
            if "U" in state or state in ("AA", "DD"):
                if not scope or root == ROOT or name in focus or name in sensitive or name.startswith(LEDGER):
                    errors.append("unresolved conflict " + name)
                else:
                    risks.append(f"conflict in separate checkout {root} {name}")
            if name in allowed:
                continue
            if name.casefold() in folded or name.casefold().startswith(LEDGER.casefold()):
                if root != ROOT:
                    matched = match_history(reviews, root, item, name, state)
                    required = owners.get(name, set())
                    if required and all((root.as_posix(), name, k) in checked for k in required):
                        output[-1].setdefault("reviewedDependencies", []).append(name)
                    elif (MODE == "status" and not SELECT and
                          any(name in t["paths"] for t in parallel.values()) and
                          not any(name in inputs(t) for t in tasks.values() if pending(t)) and
                          not any(name == path for _, path, _ in dependencies) and
                          not any(name == rule["path"] for rule in rules)):
                        risks.append(f"parallel implementation {root} {name}")
                    elif (scope and independent_write(tasks[SELECT], item.get("branch"), name)
                          and name in owned):
                        warn_shared(tasks[SELECT], item["branch"], name)
                    elif matched:
                        output[-1]["reviewedHistory"] = matched
                    else:
                        errors.append(f"parallel change {root} {name}")
                elif MODE in ("integration", "closeout"):
                    errors.append("uncommitted destination input " + name)
            if root == ROOT and MODE == "closeout" and not name.startswith(LEDGER) and name not in protected:
                errors.append("dirty regression input " + name)
            if root == ROOT and name.startswith(LEDGER) and state == "??":
                risks.append("untracked record " + name)
            if root == ROOT and name in focus and state == "??":
                risks.append("untracked " + name)
        if root == ROOT:
            for rule in rules:
                path = local(rule["path"])
                if path.is_file() and "blob" in rule:
                    # Apply normal Git text conversion, but never launch a clean filter.
                    attribute = git("check-attr", "-z", "filter", "--", rule["path"]).decode().split("\0")[2]
                    require(attribute in ("unspecified", "unset"), "unsupported clean filter")
                if path.is_file() and ("blob" not in rule or
                        git("hash-object", "--path=" + rule["path"], "--", rule["path"]).decode().strip() == rule["blob"]):
                    errors.append("rejected local change " + rule["id"])
    require(len(checked) == len(dependencies), "missing historical dependency checkout")
    receipts = {}
    for task in [*tasks.values(), *discovered.values()]:
        for field in ("sourceTest", "regression", "acceptance"):
            proof = task[field].get("proof")
            if proof:
                owner = receipts.setdefault(proof["file"].casefold(), task["id"])
                require(owner == task["id"], "receipt ownership collision " + proof["file"])
    # Preserve ownership even before either writer has touched the file.
    candidates = [tasks[SELECT]] if SELECT else list(reservations.values())
    for task in candidates:
        for key, other in reservations.items():
            if key == task["id"]:
                continue
            overlap = conflicts(task, other)
            if scope:
                for path in set(task["paths"]) & set(other["paths"]):
                    ref = "refs/heads/" + other["branch"]
                    if independent_write(task, ref, path) and path not in {d["path"] for d in other["requires"]}:
                        overlap.discard(path.casefold())
                        warn_shared(task, ref, path)
            if overlap:
                message = f"overlapping owner {task['id']} and {key} {sorted(overlap)}"
                (risks if MODE == "status" else errors).append(message)
    if protected:
        reserved = folded | {p.casefold() for t in reservations.values() for p in inputs(t)}
        for name in protected:
            require(name.casefold() not in reserved, "protected path overlaps task input " + name)
        verify_preserved(protected, destination_changes)
    if len(inventory) > 1:
        require(inventory == list(worktrees()), "worktree changed during inspection, retry")
        for info in output:
            root = Path(info["root"])
            for record in info["parallelTasks"]:
                path = TASKS + record["id"] + ".json"
                require(decode(local(path, root).read_bytes()) == record,
                        "parallel registration changed during inspection, retry")
    return output, destination_changes, observations, common, inventory


def receipt(task, field, revision, dest):
    state = task[field]
    claimed = state["status"] in ("passed", "failed", "accepted", "rejected")
    require(claimed == ("proof" in state), f"{field} proof inconsistent")
    if not claimed:
        return
    require(revision, f"{field} missing revision")
    proof = state["proof"]
    name = proof["file"]
    require(name.startswith(LEDGER + "Evidence/"), "receipt outside ledger")
    data = local(name).read_bytes()
    require(sha(data) == proof["sha256"], f"{field} evidence hash mismatch")
    if MODE in ("integration", "closeout") or task["implementation"] == "superseded":
        require(blob(dest, name) == data, "uncommitted receipt " + name)
    return validate_receipt(task, field, revision, data)


def validate_receipt(task, field, revision, data):
    state = task[field]
    evidence = decode(data)
    expected = dict(task=task["id"], kind=field, revision=revision, result=state["status"])
    require(all(evidence.get(k) == v for k, v in expected.items()),
            f"stale or inconsistent {field} evidence")
    keys = ("authority", "decision") if field == "acceptance" else ("command", "environment", "summary")
    require(all(isinstance(evidence.get(k), str) and evidence[k].strip() for k in keys),
            f"incomplete {field} evidence")
    return evidence


def inputs(task):
    return set(task["paths"]) | {entry["path"] for entry in task["requires"]}


def records_only(old, new):
    return ancestor(old, new) and only_ledger_delta(old, new, ROOT)


def only_ledger_delta(old, new, root):
    if old == new:
        return True
    return all(not p or (p.startswith((LEDGER + "Tasks/", LEDGER + "Evidence/"))
                         and p.endswith(".json")) for p in
               nul("diff", "--no-ext-diff", "--name-only", "--no-renames", old, new, cwd=root))


def check_task(task, dest, current, tasks, active, anchor, ids_rejected, branches):
    key = task["id"]
    state = task["implementation"]
    selected = key == SELECT
    base = commit(task["baseline"])
    require(ancestor(anchor, base) and ancestor(base, dest), "wrong destination baseline")
    require(git("check-ref-format", "refs/heads/" + task["branch"], boolean=True), "invalid branch")
    if selected and MODE == "preflight":
        require(current["branch"] == "refs/heads/" + task["branch"], "wrong implementation branch")
        require(ancestor(base, current["head"]), "implementation baseline drift")
        require(task["integration"]["status"] != "verified", "register a new task for later work")
        require(state in ("planned", "active", "interrupted", "implemented"), "inactive task")
        require(ancestor(dest, current["head"]), "destination advanced beyond implementation")
        overlaps = branch_overlaps(task, current["head"], dest, branches)
        require(not overlaps, "parallel branch changes " + str(overlaps))
        unknown = set(current["overlap"]) - task["localFiles"].keys()
        require(not unknown, "unrecorded working changes " + str(sorted(unknown)))

    historical = state == "superseded"
    if historical:
        require(not selected or MODE not in ("integration", "closeout"), "superseded task")
        require(task.get("supersededBy") in tasks and task["supersededBy"] != key, "missing successor")
        require(tasks[task["supersededBy"]]["integration"]["status"] == "verified",
                "successor not verified")
        require(task["integration"]["status"] == "verified", "unverified historical record")
        successor = tasks[task["supersededBy"]]
        require(ancestor(task["integration"]["revision"], successor["integration"]["revision"]),
                "successor predates original integration")
        state = "implemented"
    else:
        require("supersededBy" not in task, "unexpected supersession")
    require(len(set(p.casefold() for p in task["paths"])) == len(task["paths"]), "duplicate path")
    for name in inputs(task):
        local(name)
        require(not name.casefold().startswith(LEDGER.casefold()), "ledger files cannot certify themselves")
    source = None
    for revision in task["commits"]:
        require(ancestor(source or base, revision), "unordered implementation history")
        source = revision
    committed = task["preservation"] == "committed"
    require(not committed or source, "preservation without commit")
    if committed:
        require(lines("for-each-ref", "--count=1", "--format=%(refname)", "--contains", source,
                      "refs/heads", "refs/remotes", "refs/tags"), "unreferenced source commit")
    require(not committed or not task["localFiles"], "uncommitted files claimed preserved")
    verified = task["integration"]["status"] == "verified"
    at = task["integration"].get("revision")
    require(verified == bool(at), "inconsistent integration revision")
    if state == "rejected":
        require(task["id"] in ids_rejected, "missing rejection rule")
    if state in ("deferred", "rejected"):
        require(not selected or MODE not in ("integration", "closeout"), "inactive task")
        require(task["pending"] and not verified and task["acceptance"]["status"] != "accepted",
                "inactive task requires a reason and cannot claim success")
        return

    for dep in task["dependsOn"]:
        require(tasks[dep]["integration"]["status"] == "verified" and
                tasks[dep]["implementation"] in (("implemented", "superseded") if historical else ("implemented",)), "unintegrated prerequisite " + dep)

    for req in task["requires"]:
        name = req["path"]
        revisions = {at if historical else dest}
        if selected and MODE == "preflight":
            revisions.add(current["head"])
        if committed and state == "implemented":
            revisions.add(source)
        for rev in revisions:
            mode, oid = tree(rev).get(name, (None, None))
            require(mode in ("100644", "100755") and oid == req.get("blob", oid),
                    "missing or changed dependency " + name)
        if selected and MODE == "preflight":
            require(local(name).is_file() and name not in current["overlap"], "dirty dependency " + name)

    if not committed:
        manifest = task["localFiles"]
        if state == "interrupted":
            require(manifest or source, "interrupted task lacks recovery evidence")
        require(manifest.keys() <= set(task["paths"]), "unowned local files")
        if state == "implemented":
            require(set(manifest) == set(task["paths"]), "missing local inventory")
        if state in ("implemented", "interrupted") or manifest:
            owners = [w for w in active if w["branch"] == "refs/heads/" + task["branch"]]
            require(len(owners) == 1, "missing recovery worktree")
            if state in ("implemented", "interrupted"):
                require(set(owners[0]["overlap"]).intersection(task["paths"]) <= manifest.keys(),
                        "incomplete recovery inventory")
            for name, digest in manifest.items():
                path = local(name, Path(owners[0]["root"]))
                if digest is None:
                    require(not path.exists() and name in tree(base), "unproven deletion " + name)
                else:
                    require(path.is_file() and sha(path.read_bytes()) == digest, "local drift " + name)
        if state != "planned":
            risks.append(key + " working-copy only")
    if committed and state == "implemented":
        for name in task["paths"]:
            require(tree(source).get(name) != tree(base).get(name), "no implementation delta " + name)
            if name in tree(source):
                require(tree(source)[name][0] in ("100644", "100755"), "unsupported file " + name)

    if verified:
        require(committed and state == "implemented", "false integration claim")
        require(ancestor(base, at) and ancestor(at, dest), "integration revision outside destination")
        for name in task["paths"]:
            for rev in ((at,) if historical else (at, dest)):
                require(tree(rev).get(name) == tree(source).get(name), "destination mismatch " + name)
        for req in task["requires"]:
            require(historical or tree(at).get(req["path"]) == tree(dest).get(req["path"]),
                    "dependency changed since integration " + req["path"])
        if not historical and task["regression"]["status"] == "passed" and not records_only(at, dest):
            risks.append(key + " stale regression revision")
        task["method"] = "ancestry" if ancestor(source, at) else "equivalent-content"
    elif state == "implemented":
        risks.append(key + " awaiting integration")
        if committed and any(tree(dest).get(p) != tree(source).get(p) for p in task["paths"]):
            risks.append(key + " stranded implementation")
    test_input = source if committed else (
        working_revision(source or base, task["localFiles"]) if task["localFiles"] else None)
    if not committed and task["sourceTest"]["status"] != "not-run":
        require(state == "implemented" and owners[0]["head"] == (source or base),
                "working test baseline changed")
    receipt(task, "sourceTest", test_input, dest)
    receipt(task, "regression", at, dest)
    receipt(task, "acceptance", at, dest)
    if selected and MODE in ("integration", "closeout"):
        require(verified, "destination not verified")
    if selected and MODE == "closeout":
        require(records_only(at, dest), "stale regression revision")
        require(task["regression"]["status"] == "passed", "no passing integrated regression")
        require(task["acceptance"]["status"] == "accepted", "user acceptance pending")
        require(not task["pending"], "outstanding actions")


def check_graph(tasks):
    seen, stack = set(), set()

    def visit(key):
        require(key in tasks, "unknown dependency " + key)
        require(key not in stack, "cyclic dependency " + key)
        if key not in seen:
            stack.add(key)
            for dep in tasks[key]["dependsOn"]:
                visit(dep)
            if "supersededBy" in tasks[key]:
                visit(tasks[key]["supersededBy"])
            stack.remove(key)
            seen.add(key)
    for key in tasks:
        visit(key)



def reservation(task):
    """Bind the opt-in gate to a real reservation. Never derive a writer from history."""
    control = os.environ.get("BENCI_GWF_DATABASE")
    if not control:
        return None
    require(MODE in ("preflight", "handoff") and REQUEST != "preview", "unsupported scoped operation")
    db = Path(control)
    require(db.is_absolute() and db.is_file() and not db.resolve().is_relative_to(ROOT),
            "missing external state")
    with sqlite3.connect(db.resolve().as_uri()+"?mode=ro", uri=True) as con:
        data = con.execute("SELECT snapshot FROM events ORDER BY id DESC LIMIT 1").fetchone()
    require(data, "no reservations")
    active = decode(data[0])["workers"]
    row = active[SELECT]
    head = git("rev-parse","--verify","HEAD").decode().strip()
    branch = git("symbolic-ref", "--short", "HEAD").decode().strip()
    repo = git("remote", "get-url", "origin").decode().strip()
    require(row["owner"] == task["owner"] and row["branch"] == branch == task["branch"]
            and row["repository"] == repo and Path(row["root"]).resolve() == ROOT.resolve()
            and row["commit"] == head and set(row["paths"]) == set(task["paths"])
            and row.get("task") == SELECT and not row.get("frozen"), "reservation identity changed")
    for key, other in active.items():
        if key != SELECT:
            require(Path(other["root"]).resolve() != ROOT.resolve() and
                    (other["repository"].casefold(),other["branch"].casefold()) !=
                    (repo.casefold(),branch.casefold()), "competing writer")
    for path, expected in row["pins"].items():
        require(Path(path).is_absolute() and sha(Path(path).read_bytes()) == expected,
                "protected reservation input drift")
    return row


def independent_write(task, branch, name):
    # Scope only simultaneous branch-local edits. Read dependencies, protected paths,
    # registration identities, immutable receipts and integration remain strict.
    return (scope is not None and branch and branch.startswith("refs/heads/")
            and branch.casefold() != ("refs/heads/" + task["branch"]).casefold()
            and name in task["paths"] and name not in {x["path"] for x in task["requires"]}
            and not name.casefold().startswith((LEDGER.casefold(), "projectsettings/", "assets/settings/"))
            and name not in sensitive)


def warn_shared(task, branch, name):
    kind = "coordinate serialization" if name.endswith((".asset", ".unity", ".prefab", ".meta",
                                                       ".controller", ".anim")) else "reconcile at integration"
    risks.append(f"{task['id']} {kind} with {branch} {name}")




def main():
    require(not INTAKE or MODE == "closeout", "protected intake only allowed at Closeout")
    bundle = decode(sys.stdin.buffer.read())
    config = bundle["project"]
    tasks = {}
    for task in bundle["tasks"]:
        key = task["id"]
        require(key not in tasks, "duplicate task " + key)
        tasks[key] = task
    if SELECT or MODE not in ("status", "audit"):
        require(SELECT in tasks, "supply a registered TaskId")
    check_graph(tasks)
    files = sorted((ROOT / LEDGER / "Tasks").iterdir())
    disk = set(tasks)
    if REQUEST == "preview":
        proposal = tasks[SELECT]
        require(bundle["tasks"][-1] is proposal and proposal["implementation"] == "planned"
                and not proposal["commits"] and not proposal["localFiles"], "expected new planned task")
        disk.remove(SELECT)
    require({f.name for f in files} == {k + ".json" for k in disk}, "task filename mismatch")
    ledger = {PROJECT: config, **{LEDGER + "Tasks/" + k + ".json": tasks[k] for k in disk}}
    for name, item in ledger.items():
        require(decode(local(name).read_bytes()) == item, "ledger changed during inspection")
    ref = "refs/heads/" + config["destination"]
    require(git("check-ref-format", ref, boolean=True), "invalid destination")
    dest = commit(ref)
    require(ancestor(config["anchor"], dest), "wrong repository anchor")
    if PROJECT in tree(dest):
        previous = decode(blob(dest, PROJECT))
        for field in ("name", "destination", "anchor"):
            require(previous[field] == config[field], "project authority drift " + field)
        for item in previous["initiatives"]:
            if item not in config["initiatives"]:
                errors.append("outstanding initiative changed outside recorded destination")
        for rule in previous["rejections"]:
            require(any(all(r.get(k) == v for k, v in rule.items()) for r in config["rejections"]),
                    "removed rejection " + rule["id"])
        for path in tree(dest):
            if path.startswith(LEDGER + "Tasks/") and path not in ledger:
                errors.append("missing destination record " + path)
    if MODE in ("closeout", "integration"):
        for path, value in ledger.items():
            require(path in tree(dest), f"ledger absent from destination {dest}: {path}")
            require(decode(blob(dest, path)) == value, "uncommitted ledger " + path)
    protect_completed(dest, tasks)
    check_references(config, dest)
    rules = []
    ids = set()
    for rule in config["rejections"]:
        require(rule["id"] not in ids, "duplicate rejection")
        ids.add(rule["id"])
        name = rule["path"]
        local(name)
        if "supersededBy" in rule:
            successor = tasks.get(rule["supersededBy"])
            require(successor and successor["implementation"] == "implemented" and
                    successor["integration"]["status"] == "verified" and
                    successor["acceptance"]["status"] == "accepted" and
                    name in successor["paths"], "unapproved supersession")
            continue
        rules.append(rule)
        if name in tree(dest) and tree(dest)[name][1] == rule.get("blob", tree(dest)[name][1]):
            errors.append("rejected destination content " + rule["id"])

    global scope, sensitive
    scope = reservation(tasks[SELECT]) if SELECT else None
    sensitive = {rule["path"] for rule in config["rejections"]}
    focus = inputs(tasks[SELECT]) if SELECT else set().union(*(inputs(t) for t in tasks.values()))
    reviews = historical_reviews(tasks, dest, config["destination"])
    global write_review, source_parent
    write_review, source_parent = preserved_writes(tasks, config, dest)
    dependencies, branches = dependency_reviews(tasks, config, dest)
    add_preservation_checks(dependencies, branches)
    sensitive.update(path for _, path, _ in dependencies)
    sensitive.update(path for _, _, _, path in branches)
    owners = {}
    for key, task in tasks.items():
        if SELECT == key or not SELECT:
            for name in inputs(task):
                owners.setdefault(name, set()).add(key)
    protected = protected_intake(tasks[SELECT], dest, config["anchor"]) if INTAKE else {}
    active, changes, observations, common, inventory = inspect_worktrees(focus, rules, reviews, dependencies, owners, branches,
                                        dest, config, tasks, protected)
    if MODE == "preflight" and SELECT in reviews:
        require(any(w.get("reviewedHistory") == SELECT for w in active),
                "reviewed historical overlap not found or changed")
    current = next((w for w in active if Path(w["root"]) == ROOT), None)
    require(current, "run from the registered repository root")
    if MODE in ("integration", "closeout"):
        require(current["branch"] == ref and current["head"] == dest, "wrong destination checkout")
    for task in tasks.values():
        try:
            check_task(task, dest, current, tasks, active, config["anchor"], ids, branches)
        except ValueError as exc:
            errors.append(task["id"] + " " + str(exc))
    if MODE == "audit":
        errors.extend(risks)
    if MODE == "preflight":
        for rule in rules:
            name = rule["path"]
            if name in tasks[SELECT]["paths"] and "blob" not in rule:
                errors.append("rejected scope " + rule["id"])
    if protected:
        require(changes == working_changes(ROOT), "destination changes moved during inspection, retry")
        verify_preserved(protected, changes)
    require(git("rev-parse", "--verify", ref).decode().strip() == dest, "destination moved")
    for _, ref, tip, _ in branches:
        require(git("rev-parse", "--verify", ref).decode().strip() == tip, "preserved branch moved")
    verify_observations(observations, dest, common)
    recheck_preservation()
    require(inventory == list(worktrees()), "worktree changed during inspection, retry")
    if scope:
        require(scope == reservation(tasks[SELECT]), "reservation changed during gate")
    print(json.dumps(dict(mode=REQUEST, validator="GWF-01" if scope else "CDA-05",
                          preservedWrites=write_review.get("task"), allowed=not errors, project=config, destination=dest,
                          protectedModifications=protected, reviewedBranches=sorted(branches),
                          worktrees=active, tasks=list(tasks.values()), risks=risks, errors=errors)))
    return int(bool(errors))


try:
    sys.exit(main())
except (OSError, ValueError, KeyError, IndexError, AttributeError, TypeError, RecursionError, sqlite3.Error, subprocess.SubprocessError) as exc:
    print(json.dumps(dict(allowed=False, errors=[str(exc)])))
    sys.exit(2)
