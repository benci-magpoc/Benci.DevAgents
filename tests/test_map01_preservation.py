"""Contract tests for the sole reviewed write set. Uses no real game checkout."""
from pathlib import Path
import copy
import hashlib
import json
import sys
import uuid

project = Path(sys.argv[1]).resolve(strict=True)
assert project.name == "Project" and (project.parent / "ACTIVE.json").is_file()
suite = project / ("map01-" + uuid.uuid4().hex)
suite.mkdir()
directory = Path(__file__).resolve().parents[1] / "procedures/continuity"
module = directory / "check.py"
code = module.read_text(encoding="utf8").split("\ntry:\n    sys.exit(main())")[0]
ns = {"__file__": str(module)}
sys.argv = ["check.py", str(suite), "preflight", "id=MVR-08-10", "intake="]
exec(compile(code, str(module), "exec"), ns)
proof = (directory / "map01-preservation.json").read_bytes()
review = json.loads(proof)
key = review["task"]
config = {k: review[k] for k in ("anchor", "destination")}
config["name"] = review["repository"]
task = {k: review[k] for k in ("owner", "baseline", "branch")}
task.update(id=key, paths=list({x["path"] for x in review["local"]}))
inventory = []
entries = {task["baseline"]: {}}
for k, ref in (("root", config["destination"]), ("source", task["branch"])):
    inventory.append(dict(worktree=review[k], branch="refs/heads/" + ref, HEAD=task["baseline"]))
for row in review["local"] + review["committed"]:
    item = dict(worktree=row["worktree"], branch="refs/heads/" + row["branch"], HEAD=row["head"])
    if item not in inventory:
        inventory.append(item)
    entries[task["baseline"]][row["path"]] = ("100644", row.get("production", row.get("destinationBlob")))
    entries.setdefault(row["head"], {})[row["path"]] = ("100644", row["blob"])
ns.update(ROOT=Path(review["source"]), worktrees=lambda: iter(inventory), tree=entries.get,
          ancestor=lambda a, b: a == b, records_only=lambda a, b: a == b)


def validate(subject=task, identity=config):
    return ns["preserved_writes"]({key: subject}, identity, task["baseline"])


def refuse(fn):
    try:
        fn()
    except (ValueError, KeyError):
        return
    raise AssertionError("unexpected permission")


assert ns["preserved_writes"]({}, config, "") == ({}, None)
assert validate() == (review, task["baseline"])
for field in ("id", "branch", "owner", "baseline", "paths"):
    refuse(lambda: validate(dict(task, **{field: [] if field == "paths" else "changed"})))
for field in ("anchor", "destination"):
    refuse(lambda: validate(identity=dict(config, **{field: "changed"})))
for row in inventory:
    field = "HEAD" if row["worktree"] not in (review["root"], review["source"]) else "worktree"
    old = row[field]
    row[field] = "moved"
    refuse(validate)
    row[field] = old
ns["__file__"] = str(suite / "check.py")
(suite / "map01-preservation.json").write_bytes(proof + b" ")
refuse(validate)
ns["__file__"] = str(module)
ns["write_review"] = review
approved, branches = {}, set()
ns["add_preservation_checks"](approved, branches)
assert len(approved) == 9 and len(branches) == 3
refuse(lambda: ns["add_preservation_checks"](approved, branches))
for k, pin in review["historical"].items():
    old = {"supersededBy": pin["successor"]}
    items = {key: task, pin["successor"]: old}
    assert ns["preserved_successor"](k, old, "other", items) is old
    for path in pin["paths"]:
        assert ns["preserved_successor"](k, old, path, items) is task
        refuse(lambda: ns["preserved_successor"](k, {}, path, items))
row = copy.deepcopy(review["local"][0])
path = row["path"]
local = suite / path
local.parent.mkdir(parents=True)
local.write_bytes(b"preserved")
row.update(sha256=hashlib.sha256(local.read_bytes()).hexdigest(), worktree=suite.as_posix())
item = {"HEAD": row["head"], "branch": "refs/heads/" + row["branch"]}
ns["git"] = lambda cmd, *a, **kw: (row["blob"].encode() if cmd == "hash-object" else
    b"".join(("p\0a\0" + attr + "\0").encode() for attr in ["unspecified"] * 3 + row["textAttributes"]))
verify = ns["verify_dependency"]
verify(row, suite, item, {path: row["state"]})
for state in ("M ", "MM", "D ", "UU", ""):
    refuse(lambda: verify(row, suite, item, {path: state}))
ns["write_review"] = {"local": [row]}
ns["recheck_preservation"]()
local.write_bytes(b"other data")
refuse(lambda: verify(row, suite, item, {path: row["state"]}))
refuse(ns["recheck_preservation"])
print("PASS authority, owner, source, checkout, branch, stage, raw bytes, late drift and successor bounds")
