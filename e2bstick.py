"""Locate the Easy2Boot stick by filesystem label (read-only; uses lsblk)."""
import json
import subprocess
from pathlib import Path

LABELS = ("E2B", "E2B_PTN2")


class StickNotFound(RuntimeError):
    pass


def _lsblk() -> str:
    return subprocess.run(
        ["lsblk", "-J", "-o", "LABEL,MOUNTPOINT,FSTYPE"],
        check=True, capture_output=True, text=True).stdout


def _walk(devs):
    for d in devs:
        yield d
        yield from _walk(d.get("children") or [])


def find_partitions() -> dict:
    found = {}
    for d in _walk(json.loads(_lsblk()).get("blockdevices", [])):
        if d.get("label") in LABELS:
            found.setdefault(d["label"], d.get("mountpoint"))
    result = {}
    for label in LABELS:
        if label not in found:
            raise StickNotFound(f"partition labelled {label} not found")
        if not found[label]:
            raise StickNotFound(f"partition labelled {label} is not mounted")
        result[label] = Path(found[label])
    return result
