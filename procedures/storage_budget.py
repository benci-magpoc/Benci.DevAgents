"""Conservative NTFS peak accounting. Called under the creator's admission mutex."""
import ctypes as c
import hashlib
from itertools import islice
import json
import os
from pathlib import Path
import re
import stat
import sys

kernel = c.WinDLL("kernel32", use_last_error=True)
kernel.CreateFileW.restype = c.c_void_p
REPARSE = stat.FILE_ATTRIBUTE_REPARSE_POINT
UNSAFE = REPARSE | stat.FILE_ATTRIBUTE_COMPRESSED | stat.FILE_ATTRIBUTE_SPARSE_FILE


class StandardInfo(c.Structure):
    _fields_ = [("allocation", c.c_int64), ("length", c.c_int64),
                ("links", c.c_uint32), ("pending", c.c_byte), ("directory", c.c_byte)]


def allocation(path, seen):
    info = path.lstat()
    key = (info.st_dev, info.st_ino)
    if (not stat.S_ISREG(info.st_mode) or info.st_file_attributes & UNSAFE or
            info.st_nlink != 1 or not info.st_ino or key in seen):
        return 0
    # READ_ATTRIBUTES, share read/write/delete, OPEN_EXISTING, OPEN_REPARSE_POINT.
    handle = c.c_void_p(kernel.CreateFileW(str(path), 0x80, 7, None, 3, 0x200000, None))
    if handle.value == c.c_void_p(-1).value:
        return 0
    try:
        data = StandardInfo()
        if not kernel.GetFileInformationByHandleEx(handle, 1, c.byref(data), c.sizeof(data)):
            return 0
        after = path.lstat()
        if (data.links != 1 or data.pending or data.directory or after.st_file_attributes & UNSAFE
                or not os.path.samestat(info, after) or after.st_size != data.length):
            return 0
        seen.add(key)
        return max(0, min(data.length, data.allocation))
    finally:
        kernel.CloseHandle(handle)


def legacy_index(root):
    """Advisory names only. Never trust persisted sizes or credits."""
    config = json.loads(Path(__file__).with_name("ValidationStorage.json").read_bytes())
    if root != Path(config["ValidationRoot"]):
        return {}
    try:
        base = Path(config["ManagementRoot"])
        for ancestor in (*reversed(base.parents), base):
            plain(ancestor)
        file = plain(base / "legacy-allocation-v1.json")
        if file.stat().st_size > 8*1024*1024 or file.stat().st_nlink != 1:
            return {}
        data = json.loads(file.read_bytes())
        return data if isinstance(data,dict) else {}
    except (OSError,ValueError):
        return {}


def indexed_files(run, hints):
    if not isinstance(hints,list):
        return
    for name in hints[:128]:
        if not isinstance(name,str) or not re.fullmatch(r"(Project|Evidence)/[\w ./()+@-]+",name):
            continue
        parts = name.split("/")
        if any(not p or p.endswith((" ", ".")) or getattr(os.path, "isreserved", lambda part: Path(part).is_reserved())(p) for p in parts):
            continue
        try:
            path = run
            for part in parts:
                path = plain(path / part)
            if path.resolve(strict=True) == path and path.is_file():
                yield path
        except (OSError,ValueError):
            continue


def consumed(run, peak, seen, hints=None):
    # Sample bounded, disjoint locations. No recursive walk, cached credit or nested roots.
    total = 0
    for file in indexed_files(run, hints):
        try:
            total += allocation(file, seen)
            if total >= peak:
                return peak
        except OSError:
            continue
    folders = ["Evidence", "Project"]
    for project in ("Project", "Project/W1", "Project/W2"):
        folders.extend([project + "/Library", project + "/Library/DataStore"])
    for name in folders:
        try:
            folder = run
            for part in name.split("/"):
                folder /= part
                if folder.lstat().st_file_attributes & REPARSE:
                    raise OSError("linked")
            with os.scandir(folder) as entries:
                for entry in islice(entries, 128):
                    if entry.stat(follow_symlinks=False).st_size >= 4096:
                        total += allocation(Path(entry.path), seen)
                        if total >= peak:
                            return peak
        except OSError:
            continue  # Unproven allocation keeps its full charge.
    return total


def plain(path):
    if path.lstat().st_file_attributes & REPARSE:
        raise ValueError(f"Linked admission {path}")
    return path


CLASSES = ("Project", "Scratch", "Evidence", "Review", "Builds")


def child_grants(run):
    project = plain(run / "Project")
    children = {}
    for tag in project.glob(".validation-part-*.json"):
        part = json.loads(plain(tag).read_bytes())
        base = Path(part["Root"])
        key = part["Run"]
        if (not re.fullmatch("[a-f0-9]{32}", key) or tag.name != f".validation-part-{key}.json"
                or part["ParentRun"] != run.name or type(part["Bytes"]) is not int or part["Bytes"] <= 0
                or not base.is_relative_to(project) or ".." in base.parts or base.name != "CodexValidation"):
            raise ValueError("Invalid child grant")
        children[base/key] = part["Bytes"]
    return children


def measure(run, seen):
    """New runs only. Charge clusters, credit only proven exclusive bytes."""
    totals = dict.fromkeys(CLASSES, 0)
    paid = held = live = 0
    children = child_grants(run)
    for name in CLASSES:
        pending = [plain(run / name)]
        while pending:
            with os.scandir(plain(pending.pop())) as entries:
                for entry in entries:
                    info = entry.stat(follow_symlinks=False)
                    if info.st_file_attributes & REPARSE:
                        raise ValueError(f"Linked job content {entry.path}")
                    path = Path(entry.path)
                    if path in children:
                        limit = children.pop(path)
                        usage = dict.fromkeys(CLASSES, 0)
                        active = reservation(path, seen, usage)
                        marker = json.loads(plain(path/"ACTIVE.json").read_bytes())
                        if marker.get("Layout") != 2 or marker["EstimatedBytes"] != limit:
                            raise ValueError("Unknown nested allocation")
                        if active:
                            if active["Uncertain"]:
                                raise ValueError("Unverified child")
                            live += 1
                            paid += active["Consumed"]
                            held += max(0, limit - active["Actual"])
                        for kind, size in usage.items():
                            totals[kind] += size
                        continue
                    if path.parent == run/"Project" and path.match(".validation-part-*.json"):
                        continue  # control metadata
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(Path(entry.path))
                        continue
                    if not stat.S_ISREG(info.st_mode):
                        raise ValueError("Unexpected job content")
                    # Count shared, sparse and locked files conservatively, never as credit.
                    totals[name] += (info.st_size + 4095) // 4096 * 4096
                    if info.st_size >= 4096:
                        paid += allocation(Path(entry.path), seen)
    if children:
        raise ValueError("Missing child grant")
    return totals, paid, held, live


def capacity_file(path):
    config = json.loads(Path(__file__).with_name("ValidationStorage.json").read_bytes())
    if path.parent != Path(config["ValidationRoot"]) or not re.fullmatch("[0-9a-f]{32}", path.name):
        raise ValueError("Primary grants only")
    folder = Path(config["ManagementRoot"]) / "Capacity-v1"
    for parent in reversed(folder.parents):
        plain(parent)
    return folder / (path.name + ".json")


def checksum(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def retired(path, marker, digest):
    try:
        receipt = capacity_file(path)
        plain(receipt.parent)
        if plain(receipt).stat().st_nlink != 1 or receipt.stat().st_size > 16384:
            return False
        proof = json.loads(receipt.read_bytes())
        intent = plain(receipt.with_suffix(".intent"))
        return (intent.stat().st_nlink == 1 and intent.stat().st_size == 64
                and intent.read_text() == proof.pop("checksum") == checksum(proof) and proof["policy"] == "capacity-v1"
                and proof["run"] == path.name and proof["marker"] == digest
                and proof["task"] == marker["Task"] and proof["owner"] == marker["Owner"]
                and proof["peak"] == marker["EstimatedBytes"]
                and proof["reason"] in ("released", "queued", "blocked", "withdrawn",
                                        "reviewed", "cancelled", "abandoned")
                and re.fullmatch("[0-9a-f]{64}", proof["basis"]) is not None)
    except (OSError, TypeError, AttributeError, KeyError, ValueError):
        return False  # Without a valid disposition, keep the full outstanding charge.


def reservation(path, seen, usage=None, index=None):
    raw = plain(plain(path) / "ACTIVE.json").read_bytes()
    marker = json.loads(raw)
    peak = marker.get("EstimatedBytes", 0)
    if (marker["Run"] != path.name or marker["InitialState"] != "Active" or
            marker["CleanupAuthorized"] is not False or not marker["Owner"] or
            Path(marker.get("ValidationRoot", path.parent)) != path.parent or
            type(peak) is not int or not 0 <= peak <= 10 * 1024**4):
        raise ValueError(f"Invalid admission {path}")
    managed = marker.get("Layout") == 2
    if "Layout" in marker and not managed:
        raise ValueError("Unknown job layout")
    uncertain = False
    try:
        totals, written, held, live = measure(path, seen) if managed else ({}, 0, 0, 0)
    except (OSError, ValueError, KeyError, TypeError):
        held = live = 0
        # Never follow links or credit an incomplete sample. Isolate the affected run.
        totals, written, uncertain = {"Project": peak}, 0, True
    scratch = totals.get("Project", 0) + totals.get("Scratch", 0)
    if managed and usage is not None:
        for name, size in totals.items():
            usage[name] += size
    seal = path / "COMPLETE.json"
    digest = hashlib.sha256(raw).hexdigest()
    try:
        plain(seal)
    except FileNotFoundError:
        pass
    else:
        proof = json.loads(seal.read_bytes())
        if (proof["run"] != path.name or proof["marker"] != digest or
                proof["task"] != marker["Task"] or proof["owner"] != marker["Owner"] or
                not proof["evidence"] or not re.fullmatch("[0-9a-f]{40}", proof["revision"])):
            raise ValueError(f"Unverified completion {path}")
        return None
    if not uncertain and not live and retired(path, marker, digest):
        return None  # Retained classes still count. The old run can no longer obtain Reuse.
    # Interrupted issuance or damaged proof keeps the charge and blocks stale Reuse.
    try:
        certificate = capacity_file(path)
        if os.path.lexists(certificate) or os.path.lexists(certificate.with_suffix(".intent")):
            uncertain = True
    except (OSError, ValueError, KeyError):
        pass  # Nested roots have no independent disposition store.
    paid = min(peak, written) if managed else consumed(path, peak, seen, (index or {}).get(digest)) if peak else 0
    # Evidence-only workloads have no scratch grant. Project remains protected.
    grant = peak if managed and marker["OutputKind"] == "Project" else 0
    return dict(Run=path.name, Task=marker["Task"], AssignmentOwner=marker.get("AssignmentOwner"),
                Marker=digest, Peak=peak, Consumed=paid, Remaining=peak-paid,
                Classes=totals, Uncertain=uncertain, ChildHeld=held, LiveChildren=live,
                ScratchOutstanding=min(peak-paid, max(0, grant-scratch)), Actual=sum(totals.values()))


def inventory(root):
    seen = set()
    rows = []
    index = legacy_index(root)
    usage = dict.fromkeys(CLASSES, 0)
    for path in plain(root).iterdir():
        if re.fullmatch("[0-9a-fA-F]{32}", path.name):
            row = reservation(path, seen, usage, index)
            if row:
                rows.append(row)
    return dict(Classes=usage, ScratchBytes=usage["Project"] + usage["Scratch"] +
                sum(x["ScratchOutstanding"] for x in rows), Reservations=rows, EstimatedPeakBytes=sum(x["Peak"] for x in rows),
                ConsumedBytes=sum(x["Consumed"] for x in rows),
                ReservedBytes=sum(x["Remaining"] for x in rows))


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    if sys.argv[2:] == ["--parent"]:
        row = reservation(folder, set())
        if row and row["Uncertain"]:
            row = None
        # A descendant cannot renew partitions below a retired primary grant.
        for parent in folder.parents:
            if parent.parent.name == "CodexValidation" and re.fullmatch(r"[0-9a-f]{32}", parent.name):
                ancestor = reservation(parent, set())
                if not ancestor or ancestor["Uncertain"]:
                    row = None
                    break
        print(json.dumps(row))
    else:
        print(json.dumps(inventory(folder)))
