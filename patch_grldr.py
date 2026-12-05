"""Re-runnable grub4dos silent-startup patches for E2B's grldr files (never the MBR).

[msg-byte]  debug msg 2 -> 0. Equivalent of Sample_MyE2B.cfg:
            cat --locate=\\x02 --replace=\\x00 --skip=0x2073 --length=1
[hangup]    blank the "If hangup, use 'geometry --lba1sector (%d)' ..." line. Equivalent of E2B's
            _ISO/docs/PatchMe: cat --locate="If hangup" --number=1 --replace=\\0\\0 ()/grldr
            In the file it is a printf format ("(%d)", shown as "(128)"), preceded by CR LF and
            followed by " \\0". Patched means its first two bytes "If" are NUL.
Only grub4dos 0.4.6a is patched; anything else is refused.
"""
import argparse
import os
import shutil
import sys
from pathlib import Path

import e2bstick

ROOT = Path(__file__).resolve().parent
BACKUP_DIR = ROOT / "backup" / "grldr"
OFFSET = 0x2073
ORIGINAL, PATCHED = 0x02, 0x00
SIGNATURE = b"GRUB4DOS 0.4.6a"
TARGETS = ("grldr", "_ISO/e2b/grub/grldr_046")
HANGUP = b"If hangup, use 'geometry --lba1sector (%d)' at the beginning of preset menu."
HANGUP_DONE = b"\0\0" + HANGUP[2:]


def _atomic_backup(src: Path, bak: Path):
    bak.parent.mkdir(parents=True, exist_ok=True)
    part = bak.with_name(bak.name + ".part")
    if part.exists():
        part.unlink()
    shutil.copyfile(src, part)
    if part.stat().st_size != src.stat().st_size:
        part.unlink()
        raise RuntimeError(f"backup of {src} is incomplete")
    os.replace(part, bak)


def _byte_at(data: bytes):
    return data[OFFSET] if len(data) > OFFSET else None


def _write_byte(path: Path, value: int):
    with open(path, "r+b") as f:
        f.seek(OFFSET)
        f.write(bytes([value]))
        f.flush()
        os.fsync(f.fileno())


def patch_file(path: Path, backup_dir: Path, dry_run: bool) -> str:
    """Return 'patched' (or would-patch when dry_run), 'already' or 'refused'."""
    data = Path(path).read_bytes()
    if SIGNATURE not in data:
        return "refused"
    b = _byte_at(data)
    if b == PATCHED:
        return "already"
    if b != ORIGINAL:
        return "refused"
    bak = Path(backup_dir) / (Path(path).name + ".orig")
    if not bak.exists() and _hangup_state(data)[0] == "patched":
        return "refused"  # no original backup and the file is no longer the original
    if dry_run:
        return "patched"
    if not bak.exists():
        _atomic_backup(Path(path), bak)
    _write_byte(Path(path), PATCHED)
    return "patched"


def restore_file(path: Path, backup_dir: Path, dry_run: bool) -> str:
    """Return 'restored', 'already' (not patched) or 'refused'."""
    data = Path(path).read_bytes()
    b = _byte_at(data)
    if b == ORIGINAL:
        return "already"
    bak = Path(backup_dir) / (Path(path).name + ".orig")
    if b != PATCHED or not bak.is_file():
        return "refused"
    bdata = bak.read_bytes()
    if SIGNATURE not in bdata or _byte_at(bdata) != ORIGINAL:
        return "refused"
    if not dry_run:
        _write_byte(Path(path), ORIGINAL)
    return "restored"


def _hangup_state(data: bytes):
    """('original', offset) / ('patched', offset) when exactly one form is present and the
    other is absent; otherwise (None, None)."""
    n_orig, n_done = data.count(HANGUP), data.count(HANGUP_DONE)
    if n_orig == 1 and n_done == 0:
        return "original", data.index(HANGUP)
    if n_orig == 0 and n_done == 1:
        return "patched", data.index(HANGUP_DONE)
    return None, None


def _write_at(path: Path, offset: int, value: bytes):
    with open(path, "r+b") as f:
        f.seek(offset)
        f.write(value)
        f.flush()
        os.fsync(f.fileno())


def patch_hangup(path: Path, backup_dir: Path, dry_run: bool) -> str:
    """Blank the "If hangup" line. Return 'patched' (or would-patch when dry_run), 'already' or
    'refused'. The whole-file .orig backup is only made from an untouched file (msg byte still
    original); an existing .orig is never replaced."""
    data = Path(path).read_bytes()
    if SIGNATURE not in data:
        return "refused"
    state, off = _hangup_state(data)
    if state == "patched":
        return "already"
    if state != "original":
        return "refused"
    bak = Path(backup_dir) / (Path(path).name + ".orig")
    if not bak.exists() and _byte_at(data) != ORIGINAL:
        return "refused"  # no original backup and the file is no longer the original
    if dry_run:
        return "patched"
    if not bak.exists():
        _atomic_backup(Path(path), bak)
    _write_at(Path(path), off, b"\0\0")
    return "patched"


def restore_hangup(path: Path, backup_dir: Path, dry_run: bool) -> str:
    """Put "If" back. Return 'restored', 'already' (not patched) or 'refused'."""
    data = Path(path).read_bytes()
    state, off = _hangup_state(data)
    if state == "original":
        return "already"
    bak = Path(backup_dir) / (Path(path).name + ".orig")
    if state != "patched" or not bak.is_file():
        return "refused"
    bdata = bak.read_bytes()
    if SIGNATURE not in bdata or _hangup_state(bdata)[0] != "original":
        return "refused"
    if not dry_run:
        _write_at(Path(path), off, HANGUP[:2])
    return "restored"


# (tag, patch, restore) in the order they are applied
PATCHES = (("msg-byte", patch_file, restore_file), ("hangup", patch_hangup, restore_hangup))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Patch grldr for silent grub4dos startup")
    ap.add_argument("--dry-run", action="store_true", help="report only, write nothing")
    ap.add_argument("--restore", action="store_true", help="put the original bytes back")
    args = ap.parse_args(argv)
    try:
        root = e2bstick.find_partitions()["E2B"]
        refused = False
        for rel in TARGETS:
            p = root / rel
            if not p.is_file():
                print(f"{p}: skipped (missing)")
                continue
            for tag, patch, restore in PATCHES:
                if args.restore:
                    r = restore(p, BACKUP_DIR, args.dry_run)
                    if r == "restored" and args.dry_run:
                        r = "would restore"
                else:
                    r = patch(p, BACKUP_DIR, args.dry_run)
                    if r == "patched" and args.dry_run:
                        r = "would patch"
                if r == "refused":
                    reason = ("backup missing or invalid, or file not patched"
                              if args.restore else "unrecognised grub4dos build, bytes or backup state")
                    r = f"refused ({reason})"
                    refused = True
                print(f"{p} [{tag}]: {r}")
        return 1 if refused else 0
    except (e2bstick.StickNotFound, OSError, RuntimeError) as e:
        print(f"patch_grldr.py: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
