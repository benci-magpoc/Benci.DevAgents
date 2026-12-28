"""Read-only exact scratch preview. No production delete operation."""
import argparse
import ctypes
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validation_storage as storage
from storage_budget import REPARSE, UNSAFE

check = storage.check


def only_stream(path):
    class Stream(ctypes.Structure):
        _fields_ = [("length", ctypes.c_longlong), ("name", ctypes.c_wchar * 296)]
    kernel = storage.KERNEL
    kernel.FindFirstStreamW.restype = ctypes.c_void_p
    info = Stream()
    handle = ctypes.c_void_p(kernel.FindFirstStreamW(str(path), 0, ctypes.byref(info), 0))
    check(handle.value != ctypes.c_void_p(-1).value, "stream discovery failed")
    try:
        check(info.name == "::$DATA" and not kernel.FindNextStreamW(handle, ctypes.byref(info))
              and ctypes.get_last_error() == 38, "additional or unknown stream")
    finally:
        kernel.FindClose(handle)


def preview(run, owner, expected):
    check(re.fullmatch("[a-f0-9]{32}", run), "invalid run")
    root = storage.plain(Path(storage.CONFIG["ValidationRoot"]) / run)
    marker = storage.identity(root)
    check(marker.get("Layout") == 2 and marker.get("AssignmentOwner") == owner and owner
          and marker["OutputKind"] == "Project", "wrong owner or layout")
    with storage.plain(root/"stage.lock").open("rb") as guard:
        check(guard.read() in (b"", b"finished"), "interrupted stage")
        seal = storage.completion(root)
        tag = root/"Evidence/scratch.json"
        check(storage.digest(tag) == expected == seal["evidence"]["scratch.json"][1], "tag drift")
        plan = json.loads(tag.read_bytes())
        check(plan["owner"] == owner and plan["run"] == run and plan["marker"] == seal["marker"]
              and plan["producer"] == seal["revision"] and plan["reproducible"] is True
              and plan["files"], "unverified provenance")
        scratch = storage.plain(root/"Scratch")
        actual = {}
        for item in scratch.iterdir():
            info = item.lstat()
            check(re.fullmatch(r"generated-[a-f0-9]{32}\.tmp", item.name)
                  and not info.st_file_attributes & (REPARSE | UNSAFE)
                  and item.is_file() and info.st_nlink == 1 and info.st_birthtime_ns >= scratch.stat().st_birthtime_ns,
                  "foreign, linked or retained content")
            only_stream(item)
            actual[item.name] = [info.st_ino, info.st_size, info.st_mtime_ns, storage.digest(item)]
        check(plan["files"] == actual and set(actual) == {p.name for p in scratch.iterdir()},
              "membership or content changed")
        check(storage.completion(root) == seal, "completion changed")
        return dict(run=run, owner=owner, files=actual, removalAuthorized=False,
                    next="Preserve pending verified separate recovery and exact owner authority")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("owner")
    parser.add_argument("manifest_sha256")
    args = parser.parse_args()
    print(json.dumps(preview(args.run, args.owner, args.manifest_sha256)))
