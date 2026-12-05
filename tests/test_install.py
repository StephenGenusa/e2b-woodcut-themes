import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import install  # noqa: E402


def w(p: Path, data: bytes):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)


def tree_hash(*roots: Path) -> str:
    h = hashlib.sha256()
    for r in roots:
        for p in sorted(r.rglob("*")):
            h.update(str(p.relative_to(r)).encode())
            if p.is_file():
                h.update(p.read_bytes())
            else:
                h.update(b"<dir>")
    return h.hexdigest()


@pytest.fixture
def world(tmp_path):
    e2b, ptn2 = tmp_path / "stick" / "E2B", tmp_path / "stick" / "E2B_PTN2"
    w(e2b / "_ISO" / "e2b" / "grub" / "menu.lst", b"core")
    w(e2b / "_ISO" / "MyE2B.cfg", b"ORIGINAL CFG")
    w(ptn2 / "grubfmx64.efi", b"efi")
    src = tmp_path / "src"
    w(src / "E2B" / "_ISO" / "MyE2B.cfg", b"NEW CFG")
    w(src / "E2B" / "_ISO" / "menu_defaults.txt", b"NEW DEFAULTS")
    w(src / "E2B" / "_ISO" / "e2b_themes" / "c1" / "a.jpg", b"jpg")
    w(src / "E2B_PTN2" / "boot" / "grubfm" / "themes" / "e2b_c1" / "background.png", b"png")
    return {"src": src, "parts": {"E2B": e2b, "E2B_PTN2": ptn2},
            "backup": tmp_path / "backup", "e2b": e2b, "ptn2": ptn2}


def run(world, dry=False):
    return install.install(world["src"], world["parts"], world["backup"], dry)


def test_backs_up_then_overwrites(world):
    run(world)
    cfg = world["e2b"] / "_ISO" / "MyE2B.cfg"
    assert cfg.read_bytes() == b"NEW CFG"
    assert (world["backup"] / "E2B" / "_ISO" / "MyE2B.cfg").read_bytes() == b"ORIGINAL CFG"
    m = json.loads((world["backup"] / "manifest.json").read_text())
    assert "E2B/_ISO/menu_defaults.txt" in m["created"]
    assert "E2B/_ISO/MyE2B.cfg" not in m["created"]
    assert (world["ptn2"] / "boot/grubfm/themes/e2b_c1/background.png").read_bytes() == b"png"


def test_second_install_keeps_first_originals(world):
    run(world)
    w(world["src"] / "E2B" / "_ISO" / "MyE2B.cfg", b"NEWER CFG")
    run(world)
    assert (world["e2b"] / "_ISO" / "MyE2B.cfg").read_bytes() == b"NEWER CFG"
    assert (world["backup"] / "E2B" / "_ISO" / "MyE2B.cfg").read_bytes() == b"ORIGINAL CFG"
    m = json.loads((world["backup"] / "manifest.json").read_text())
    assert len(m["created"]) == len(set(m["created"]))
    assert "E2B/_ISO/MyE2B.cfg" not in m["created"]


def test_restore_is_byte_identical(world):
    before = tree_hash(world["e2b"], world["ptn2"])
    run(world)
    assert tree_hash(world["e2b"], world["ptn2"]) != before
    run(world)
    install.restore(world["parts"], world["backup"])
    assert tree_hash(world["e2b"], world["ptn2"]) == before
    assert not (world["e2b"] / "_ISO" / "menu_defaults.txt").exists()
    assert not (world["e2b"] / "_ISO" / "e2b_themes").exists()


def test_refuses_non_e2b_target(world):
    (world["e2b"] / "_ISO" / "e2b" / "grub" / "menu.lst").unlink()
    with pytest.raises(install.Refusal):
        run(world)
    with pytest.raises(install.Refusal):
        install.restore(world["parts"], world["backup"])
    assert not world["backup"].exists()
    (world["e2b"] / "_ISO" / "e2b" / "grub" / "menu.lst").write_bytes(b"x")
    (world["ptn2"] / "grubfmx64.efi").unlink()
    with pytest.raises(install.Refusal):
        run(world)


def test_dry_run_changes_nothing(world):
    before = tree_hash(world["e2b"], world["ptn2"])
    actions = run(world, dry=True)
    assert actions
    assert tree_hash(world["e2b"], world["ptn2"]) == before
    assert not world["backup"].exists()


def test_interrupted_backup_is_ignored(world):
    before = tree_hash(world["e2b"], world["ptn2"])
    stale = world["backup"] / "E2B" / "_ISO" / "MyE2B.cfg.part"
    w(stale, b"ORIG")  # truncated leftover, no final backup
    run(world)
    assert (world["backup"] / "E2B" / "_ISO" / "MyE2B.cfg").read_bytes() == b"ORIGINAL CFG"
    assert not stale.exists()
    w(stale, b"junk")
    install.restore(world["parts"], world["backup"])
    assert tree_hash(world["e2b"], world["ptn2"]) == before
    assert not stale.exists()


@pytest.mark.parametrize("bad", ["../evil", "E2B/../../evil", "/etc/passwd"])
def test_restore_rejects_unsafe_manifest(world, bad):
    run(world)
    m = world["backup"] / "manifest.json"
    d = json.loads(m.read_text())
    d["created"].append(bad)
    m.write_text(json.dumps(d))
    with pytest.raises(ValueError):
        install.restore(world["parts"], world["backup"])
