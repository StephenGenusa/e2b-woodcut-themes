"""Install the built theme files onto the Easy2Boot stick, with backup and restore.

Usage: install.py [--dry-run] [--restore] [--rebuild] [--force-theme c1|d|e] [--force-gmode 1024]
"""
import argparse
import json
import os
import shutil
import sys
from pathlib import Path

import e2bstick

ROOT = Path(__file__).resolve().parent
SRC_ROOT = ROOT / "build" / "stick"
BACKUP_ROOT = ROOT / "backup"
THEME_IDS = ("c1", "d", "e")

SENTINELS = {"E2B": "_ISO/e2b/grub/menu.lst", "E2B_PTN2": "grubfmx64.efi"}


class Refusal(RuntimeError):
    pass


def check_target(parts):
    for label, rel in SENTINELS.items():
        if label not in parts or not (Path(parts[label]) / rel).is_file():
            raise Refusal(f"refusing: {label}/{rel} not found - this does not look like the Easy2Boot stick")


def _load_manifest(backup_root):
    p = backup_root / "manifest.json"
    if p.exists():
        return json.loads(p.read_text())
    return {"created": []}


def _save_manifest(backup_root, manifest):
    backup_root.mkdir(parents=True, exist_ok=True)
    (backup_root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


def _atomic_backup(dst, bak):
    """Copy dst to bak via a sibling .part file, verified, then renamed into place."""
    bak.parent.mkdir(parents=True, exist_ok=True)
    part = bak.with_name(bak.name + ".part")
    if part.exists():
        part.unlink()  # stale leftover from an interrupted run
    shutil.copyfile(dst, part)
    if part.stat().st_size != Path(dst).stat().st_size:
        part.unlink()
        raise RuntimeError(f"backup of {dst} is incomplete")
    os.replace(part, bak)


def _check_key(key):
    p = Path(key)
    if not key or p.is_absolute() or ".." in p.parts or "\\" in key:
        raise ValueError(f"unsafe path in manifest: {key!r}")


def _files(src_root, label):
    base = Path(src_root) / label
    if not base.is_dir():
        return
    for p in sorted(base.rglob("*")):
        if p.is_file():
            yield p.relative_to(base).as_posix()


def install(src_root, parts, backup_root, dry_run=False):
    """Copy src_root/<LABEL>/... onto the stick; returns a list of action lines."""
    check_target(parts)
    src_root, backup_root = Path(src_root), Path(backup_root)
    manifest = _load_manifest(backup_root)
    created = manifest.setdefault("created", [])
    actions = []
    for label in parts:
        for rel in _files(src_root, label):
            key = f"{label}/{rel}"
            src, dst = src_root / label / rel, Path(parts[label]) / rel
            bak = backup_root / label / rel
            if dst.exists():
                if not bak.exists() and key not in created:
                    actions.append(f"backup  {key}")
                    if not dry_run:
                        _atomic_backup(dst, bak)
                actions.append(f"replace {key}")
            else:
                if key not in created:
                    created.append(key)
                    if not dry_run:
                        _save_manifest(backup_root, manifest)  # record before creating
                actions.append(f"create  {key}")
            if not dry_run:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)
    if not dry_run:
        _save_manifest(backup_root, manifest)
        os.sync()
    return actions


def restore(parts, backup_root, dry_run=False):
    check_target(parts)
    backup_root = Path(backup_root)
    manifest = _load_manifest(backup_root)
    for key in manifest.get("created", []):
        _check_key(key)
    actions = []
    for label in parts:
        base = backup_root / label
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*")):
            if p.is_file() and p.name.endswith(".part"):
                if not dry_run:
                    p.unlink()  # stale partial backup, never a real original
            elif p.is_file():
                rel = p.relative_to(base).as_posix()
                actions.append(f"restore {label}/{rel}")
                if not dry_run:
                    dst = Path(parts[label]) / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(p, dst)
    for key in manifest.get("created", []):
        label, _, rel = key.partition("/")
        if label not in parts:
            continue
        dst = Path(parts[label]) / rel
        if dst.exists():
            actions.append(f"delete  {key}")
            if not dry_run:
                dst.unlink()
        if not dry_run:
            root = Path(parts[label])
            d = dst.parent
            while d != root and d.is_dir() and not any(d.iterdir()):
                d.rmdir()
                d = d.parent
    if not dry_run:
        os.sync()
    return actions


def _build_steps(args):
    """Build steps run before a real install. Add new builders here (one line each)."""
    import build_agfm
    import build_config
    import build_images

    def images():
        missing = [t for t in THEME_IDS
                   if not any(build_images.theme_dir(t).glob("*.jpg"))
                   or not (build_images.grubfm_dir(t) / "background.png").exists()]
        if args.rebuild or missing:
            for t in THEME_IDS:
                build_images.build(t)

    return [images, lambda: build_config.build(args.force_theme, args.force_gmode),
            lambda: build_agfm.build(args.force_theme)]


def main(argv=None):
    ap = argparse.ArgumentParser(description="Install E2B themes with backup/restore")
    ap.add_argument("--dry-run", action="store_true", help="list actions, write nothing")
    ap.add_argument("--restore", action="store_true", help="put the original files back")
    ap.add_argument("--rebuild", action="store_true", help="rebuild images even if present")
    ap.add_argument("--force-theme", metavar="ID", choices=list(THEME_IDS))
    ap.add_argument("--force-gmode", choices=["1024"])
    args = ap.parse_args(argv)
    try:
        parts = e2bstick.find_partitions()
        if args.restore:
            actions = restore(parts, BACKUP_ROOT, args.dry_run)
        else:
            if not args.dry_run:
                for step in _build_steps(args):
                    step()
            actions = install(SRC_ROOT, parts, BACKUP_ROOT, args.dry_run)
    except (e2bstick.StickNotFound, Refusal, ValueError) as e:
        print(f"install.py: {e}", file=sys.stderr)
        return 2
    print("\n".join(actions))
    print(f"{len(actions)} actions{' (dry run, nothing written)' if args.dry_run else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
