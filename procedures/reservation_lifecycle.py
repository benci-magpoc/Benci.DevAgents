"""Capacity only. No workspace mutation, deletion, worker transition or time-based expiry."""
from contextlib import ExitStack
from datetime import datetime
import json
import os
import msvcrt
from pathlib import Path
import re
import sqlite3
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import storage_budget as budget
import validation_storage as storage
from validation_storage import check, plain, digest

BASE = Path(storage.CONFIG["ValidationRoot"])
HEX = r"[a-f0-9]{32}"


def read(path):
    check(plain(path).stat().st_nlink == 1, "linked control")
    return json.loads(path.read_bytes())


def snapshot():
    cfg = read(Path.home()/".agents/GWF-01/current.json")
    db = plain(Path(cfg["database"]))
    with sqlite3.connect(db.as_uri()+"?mode=ro", uri=True, timeout=2) as con:
        return json.loads(con.execute("select snapshot from events order by id desc limit 1").fetchone()[0])


def activity(root):
    """Pin control state, latest top-level activity, experiment seals and account tickets."""
    evidence = plain(root/"Evidence")
    result = {}
    for folder in (root, plain(root/"Project"), evidence):
        result[str(folder)] = sorted((e.name, e.stat(follow_symlinks=False).st_mtime_ns)
                                     for e in os.scandir(folder))
    for name in ("control", "definition", "seal", "heartbeat", "submit", "assignment"):
        file = evidence/(name+".json")
        if file.exists():
            result[name] = digest(plain(file))
    if "definition" in result or "control" in result:
        definition = read(evidence/"definition.json")
        check(read(evidence/"seal.json")["definition"] == result["definition"], "seal drift")
        paused = read(evidence/"control.json")["paused"]
        beat = read(evidence/"heartbeat.json") if "heartbeat" in result else {}
        check(not beat.get("running") and (paused is True or not beat.get("queued")), "active experiment")
        account = definition.get("account")
        if account:
            check(re.fullmatch(HEX, account), "invalid account")
            tickets = plain(BASE/account/"Evidence"/"Launches")
            for path in sorted(tickets.glob("*.ticket")):
                ticket = read(path)
                if ticket["experiment"] == root.name:
                    check(ticket["definition"] == result["definition"], "account drift")
                    result[path.name] = digest(path)
    return budget.checksum(result)


def fixture_proof(root):
    """Only small, explicitly reviewed historical test partitions may be retired together."""
    grants = budget.child_grants(root)
    if not grants:
        return {}
    check(not read(root/"ACTIVE.json").get("Layout"), "use normal managed child completion")
    files, runs = {}, set()
    for child, size in grants.items():
        tag = root/"Project"/(".validation-part-" + child.name + ".json")
        files[str(tag)] = digest(plain(tag))
        check(read(child/"ACTIVE.json")["EstimatedBytes"] == size, "child size")
        for file in storage.files(plain(child)):
            info = file.stat()
            check(info.st_nlink == 1 and info.st_size <= 1048576 and len(files) < 1024,
                  "not a tiny fixture")
            check(file.name not in ("stage.lock", "scheduler.lock", "UnityLockfile"), "child guard")
            if file.name == "ACTIVE.json" and file.parent.parent.name == "CodexValidation":
                key = read(file)["Run"]
                check(re.fullmatch(HEX, key) and file.parent.name == key, "fixture run")
                runs.add(key)
            files[str(file)] = (info.st_mtime_ns, digest(file))
    pairs = {}
    for tier, parent in [(1, root), *((2, path) for path in grants)]:
        for child, size in budget.child_grants(parent).items():
            tag = parent/"Project"/(".validation-part-" + child.name + ".json")
            marker = child/"ACTIVE.json"
            check(read(marker)["EstimatedBytes"] == size and child.name not in pairs, "bad partition")
            seal = child/"COMPLETE.json"
            pairs[child.name] = (f"{tier} {child.name} {digest(tag)} {digest(marker)} "
                                 + (digest(seal) if seal.exists() else "-") + "\n")
    check(set(pairs) == runs, "unreviewed fixture tier")
    data = "".join(pairs[key] for key in sorted(pairs))
    return dict(digest=budget.checksum(files), runs=sorted(runs), direct=len(grants), files=len(files),
                pairs=budget.hashlib.sha256(data.encode()).hexdigest())


def disposition(root, marker, state, plan):
    task, owner = marker["Task"], marker.get("AssignmentOwner")
    check(task not in state["sync"], "sync pending")
    for key, row in state["workers"].items():
        recovery = Path(row["recovery"])
        check(key != task and recovery.is_absolute() and not recovery.is_relative_to(root)
              and not root.is_relative_to(recovery), "live worker")
    if plan is not None:
        check(plan.get("fixtures", {}) == fixture_proof(root), "child review required")
        check(plan["run"] == root.name and plan["marker"] == digest(root/"ACTIVE.json")
              and plan["owner"] == marker["Owner"] and plan["task"] == task
              and plan["peak"] == marker["EstimatedBytes"]
              and plan["reason"] in ("reviewed", "cancelled", "abandoned")
              and plan["decision"].strip() and plan["reviewer"].strip()
              and plan["reviewer"].casefold() != plan["owner"].casefold()
              and plan["activity"] == activity(root), "review drift")
    else:
        check(not any((root/name).exists() for name in ("PAUSED", "INTERRUPTED", "Project/W1", "Project/W2"))
              and not any((root/"Evidence"/name).exists() for name in
                          ("control.json", "definition.json", "scheduler.lock", "heartbeat.json", "attempts", "runner")),
              "independent recovery required")
    lead = state["lead"].get(task)
    legacy = bool(plan and lead and not owner and not marker.get("Layout") and lead["state"] == "completed")
    if legacy:
        submit = read(root/"Evidence"/"submit.json")
        job = read(root/"Evidence"/"assignment.json")
        owner = job["owner"]
        check(submit["owner"] == owner and submit["id"] == job["id"] == task
              and Path(job["recovery"]) == root/"Evidence", "legacy identity")
        if task not in state["handoffs"]:
            release = read(root/"Evidence"/"release.json")
            check(release["owner"] == owner and release["id"] == task and release["commit"] == lead["commit"]
                  and re.fullmatch("[a-f0-9]{40}", lead["commit"]), "legacy release")
    if lead:
        check(owner and lead["owner"] == owner, "other owner")
        status = lead["state"]
        if status in ("queued", "blocked", "withdrawn") and not lead.get("execution"):
            check(status == "withdrawn" or not lead.get("root"), "bound execution")
            created = datetime.fromisoformat(marker["CreatedUtc"]).timestamp()
            check(lead["at"] >= created, "old queue predates new grant")
            return status, budget.checksum(lead)
        check(status == "completed" or (status in ("ready", "review", "proof-retained")
              and lead.get("retained")), "unreleased request")
    proof = state["handoffs"].get(task)
    if task in state["handoffs"]:
        row = proof["released"]
        check(owner and row["owner"] == owner and row["id"] == task
              and all(row[k] == proof["worker"][k] for k in ("commit", "id", "owner", "recovery", "root", "branch"))
              and re.fullmatch("[0-9a-f]{40}", row["commit"]) and not row["changes"]
              and proof["gate"]["mode"] == "Handoff" and proof["gate"]["validator"] == "GWF-01"
              and Path(row["recovery"]) == root/"Evidence", "delivery mismatch")
        if lead:
            check(lead["retained"]["head"] == row["commit"] and lead["root"] == row["root"],
                  "retained delivery mismatch")
        return "released", budget.checksum(proof)
    check(plan and (not lead or legacy), "no verified release")
    return plan["reason"], budget.checksum(plan)


def exclusive(stack, root, marker, reviewed):
    import managed_scratch as locks
    for path in (root/"stage.lock", root/"Evidence"/"scheduler.lock"):
        if path == root/"stage.lock" and marker.get("Layout") == 2 or path.exists():
            h = locks.handle(plain(path), 0x80000000, 0, 0)
            if path.name == "stage.lock":
                guard = stack.enter_context(os.fdopen(msvcrt.open_osfhandle(h, os.O_RDONLY | os.O_BINARY), "rb"))
                check(guard.read(9) in (b"", b"finished"), "interrupted launch")
            else:
                stack.callback(locks.kernel.CloseHandle, locks.w.HANDLE(h))
    for folder in (root/"Project", root/"Project"/"W1", root/"Project"/"W2"):
        file = folder/"Temp"/"UnityLockfile"
        if file.exists():
            check(reviewed and plain(file).stat().st_size == 0 and file.stat().st_nlink == 1,
                  "editor lock")
            h = locks.handle(file, 0x80000000, 0, 0)
            stack.callback(locks.kernel.CloseHandle, locks.w.HANDLE(h))
        database = folder/"Library"/"SourceAssetDB-lock"
        if database.exists():
            h = locks.handle(plain(database), 0x80000000, 0, 0)
            stack.callback(locks.kernel.CloseHandle, locks.w.HANDLE(h))
    check(not list((root/"Evidence").glob("*.starting")) and not (root/".starting").exists(),
          "start pending")


def liveness():
    for attempt in range(2):
        try:
            return {s.split()[0].lower() for s in storage.processes()}
        except (OSError, storage.subprocess.CalledProcessError):
            if attempt:
                raise
            time.sleep(.25)


def record(root, marker, decision):
    target = budget.capacity_file(root)
    target.parent.mkdir(exist_ok=True)
    plain(target.parent)
    reason, basis = decision
    proof = dict(policy="capacity-v1", run=root.name, marker=digest(root/"ACTIVE.json"),
                 task=marker["Task"], owner=marker["Owner"], peak=marker["EstimatedBytes"],
                 reason=reason, basis=basis, at=time.time())
    proof["checksum"] = budget.checksum(proof)
    # Exclusive creation. A torn receipt is never credited or overwritten.
    with target.with_suffix(".intent").open("xb") as stream:
        stream.write(proof["checksum"].encode())
        stream.flush()
        os.fsync(stream.fileno())
    with target.open("xb") as stream:
        stream.write(json.dumps(proof).encode())
        stream.flush()
        os.fsync(stream.fileno())
    check(budget.retired(root, marker, proof["marker"]), "readback")


def sync(plans, apply=False):
    initial = snapshot()
    pending, results = {}, {}
    with ExitStack() as locks:
        for root in plain(BASE).iterdir():
            run = root.name
            if not re.fullmatch(HEX, run) or plans is not None and run not in plans:
                continue
            try:
                marker = read(root/"ACTIVE.json")
                if plans is None and (marker.get("CapacityPolicy") != "capacity-v1"
                                      or not marker.get("AssignmentOwner")):
                    continue
                if (root/"COMPLETE.json").exists() or budget.retired(root, marker, digest(root/"ACTIVE.json")):
                    results[run] = "already closed"
                    continue
                plan = plans.get(run) if plans else None
                check(marker["Owner"].casefold() == (os.environ["USERDOMAIN"] + "\\" + os.environ["USERNAME"]).casefold(), "account mismatch")
                decision = disposition(root, marker, initial, plan)
                exclusive(locks, root, marker, plan is not None)
                pending[run] = marker, decision, plan, digest(root/"ACTIVE.json")
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                results[run] = "hold " + str(exc)
        if pending:
            busy = liveness()
            time.sleep(.25)
            busy |= liveness()
            current = snapshot()
            for run, (marker, decision, plan, fingerprint) in pending.items():
                root = BASE/run
                try:
                    nested = plan.get("fixtures", {}).get("runs", []) if plan else []
                    check(not busy.intersection([run, *nested]), "writer reference")
                    check(marker == storage.identity(root) and fingerprint == digest(root/"ACTIVE.json"), "changed")
                    row = budget.reservation(root, set())
                    check(row and not row["LiveChildren"] and not row["Uncertain"], "nested or uncertain")
                    check(decision == disposition(root, marker, current, plan), "decision drift")
                    if apply:
                        record(root, marker, decision)
                    results[run] = ("closed " if apply else "eligible ") + decision[0]
                except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                    results[run] = "hold " + str(exc)
    for run in plans or {}:
        results.setdefault(run, "hold missing")
    return results


if __name__ == "__main__":
    mode, plan, expected = sys.argv[1:]
    rows = None
    if plan:
        path = plain(Path(plan))
        raw = path.read_bytes()
        data = json.loads(raw)
        check(budget.hashlib.sha256(raw).hexdigest() == expected and data["policy"] == "capacity-v1", "unreviewed plan")
        rows = {row["run"]: row for row in data["rows"]}
        check(len(rows) == len(data["rows"]), "duplicate plan")
    print(json.dumps(sync(rows, mode == "apply")))
