import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import patch_grldr  # noqa: E402

OFF = 0x2073
SIG = b"GRUB4DOS 0.4.6a"


def make(tmp_path, byte=2, sig=True, name="grldr"):
    data = bytearray(b"\xaa" * 0x3000)
    if sig:
        data[0x100:0x100 + len(SIG)] = SIG
    data[OFF] = byte
    p = tmp_path / name
    p.write_bytes(bytes(data))
    return p


def test_patches_02_to_00(tmp_path):
    p = make(tmp_path)
    orig = p.read_bytes()
    bak = tmp_path / "bak"
    assert patch_grldr.patch_file(p, bak, False) == "patched"
    new = p.read_bytes()
    assert new[OFF] == 0 and new[:OFF] == orig[:OFF] and new[OFF + 1:] == orig[OFF + 1:]
    assert (bak / "grldr.orig").read_bytes() == orig


def test_second_run_reports_already(tmp_path):
    p = make(tmp_path)
    bak = tmp_path / "bak"
    patch_grldr.patch_file(p, bak, False)
    assert patch_grldr.patch_file(p, bak, False) == "already"
    assert (bak / "grldr.orig").read_bytes()[OFF] == 2  # backup not clobbered


def test_refuses_unexpected_byte(tmp_path):
    p = make(tmp_path, byte=5)
    before = p.read_bytes()
    assert patch_grldr.patch_file(p, tmp_path / "bak", False) == "refused"
    assert p.read_bytes() == before
    assert not (tmp_path / "bak").exists()


def test_refuses_without_signature(tmp_path):
    p = make(tmp_path, sig=False)
    before = p.read_bytes()
    assert patch_grldr.patch_file(p, tmp_path / "bak", False) == "refused"
    assert p.read_bytes() == before


def test_restore_puts_02_back(tmp_path):
    p = make(tmp_path)
    orig = p.read_bytes()
    bak = tmp_path / "bak"
    patch_grldr.patch_file(p, bak, False)
    assert patch_grldr.restore_file(p, bak, False) == "restored"
    assert p.read_bytes() == orig


def test_restore_without_backup_refused(tmp_path):
    p = make(tmp_path, byte=0)
    assert patch_grldr.restore_file(p, tmp_path / "bak", False) == "refused"
    assert p.read_bytes()[OFF] == 0


def test_dry_run_unchanged(tmp_path):
    p = make(tmp_path)
    before = p.read_bytes()
    bak = tmp_path / "bak"
    assert patch_grldr.patch_file(p, bak, True) == "patched"
    assert p.read_bytes() == before
    assert not bak.exists()


# ----------------------------------------------------------------------------- "If hangup" patch
# Real layout (E2B v2.21 /grldr at 0x7c16, grldr_046 at 0x713a): a printf format string, so the
# number is "%d", followed by " \0":  "\r\nIf hangup, use 'geometry --lba1sector (%d)' at the ... menu. \0"
HANG = b"If hangup, use 'geometry --lba1sector (%d)' at the beginning of preset menu."
HOFF = 0x2800


def make_h(tmp_path, hang=HANG, byte=2, sig=True, name="grldr", extra=b""):
    p = make(tmp_path, byte=byte, sig=sig, name=name)
    data = bytearray(p.read_bytes())
    blob = b"\r\n" + hang + b" \x00"
    data[HOFF:HOFF + len(blob)] = blob
    data += extra
    p.write_bytes(bytes(data))
    return p


def test_hangup_patch_nuls_first_two_bytes(tmp_path):
    p = make_h(tmp_path)
    orig = p.read_bytes()
    bak = tmp_path / "bak"
    assert patch_grldr.patch_hangup(p, bak, False) == "patched"
    new = p.read_bytes()
    i = HOFF + 2
    assert new[i:i + 2] == b"\0\0" and new[:i] == orig[:i] and new[i + 2:] == orig[i + 2:]
    assert (bak / "grldr.orig").read_bytes() == orig


def test_hangup_second_run_already(tmp_path):
    p = make_h(tmp_path)
    bak = tmp_path / "bak"
    patch_grldr.patch_hangup(p, bak, False)
    before = p.read_bytes()
    assert patch_grldr.patch_hangup(p, bak, False) == "already"
    assert p.read_bytes() == before
    assert HANG in (bak / "grldr.orig").read_bytes()  # backup not clobbered


def test_hangup_already_is_two_nuls_then_rest(tmp_path):
    p = make_h(tmp_path, hang=b"\0\0" + HANG[2:])
    before = p.read_bytes()
    assert patch_grldr.patch_hangup(p, tmp_path / "bak", False) == "already"
    assert p.read_bytes() == before
    assert not (tmp_path / "bak").exists()


@pytest.mark.parametrize("kw", [
    dict(hang=HANG.replace(b"(%d)", b"(128)")),               # different string
    dict(hang=b"X\0" + HANG[2:]),                              # half patched / foreign bytes
    dict(sig=False),                                           # not grub4dos 0.4.6a
    dict(extra=b"\r\n" + HANG + b" \x00"),                     # string found twice
])
def test_hangup_refused(tmp_path, kw):
    p = make_h(tmp_path, **kw)
    before = p.read_bytes()
    assert patch_grldr.patch_hangup(p, tmp_path / "bak", False) == "refused"
    assert p.read_bytes() == before
    assert not (tmp_path / "bak").exists()


def test_hangup_does_not_back_up_an_already_patched_file(tmp_path):
    """No backup yet and the msg byte is already patched: the file is not the original, refuse."""
    p = make_h(tmp_path, byte=0)
    before = p.read_bytes()
    assert patch_grldr.patch_hangup(p, tmp_path / "bak", False) == "refused"
    assert p.read_bytes() == before
    assert not (tmp_path / "bak").exists()


def test_hangup_uses_existing_orig_backup(tmp_path):
    """msg-byte patch first (makes grldr.orig), then hangup: the .orig stays the pristine file."""
    p = make_h(tmp_path)
    orig = p.read_bytes()
    bak = tmp_path / "bak"
    assert patch_grldr.patch_file(p, bak, False) == "patched"
    assert patch_grldr.patch_hangup(p, bak, False) == "patched"
    assert (bak / "grldr.orig").read_bytes() == orig
    new = p.read_bytes()
    assert new[OFF] == 0 and new[HOFF + 2:HOFF + 4] == b"\0\0"


def test_hangup_dry_run_unchanged(tmp_path):
    p = make_h(tmp_path)
    before = p.read_bytes()
    bak = tmp_path / "bak"
    assert patch_grldr.patch_hangup(p, bak, True) == "patched"
    assert p.read_bytes() == before
    assert not bak.exists()


def test_hangup_restore(tmp_path):
    p = make_h(tmp_path)
    orig = p.read_bytes()
    bak = tmp_path / "bak"
    patch_grldr.patch_file(p, bak, False)
    patch_grldr.patch_hangup(p, bak, False)
    assert patch_grldr.restore_hangup(p, bak, True) == "restored"      # dry run
    assert p.read_bytes()[HOFF + 2:HOFF + 4] == b"\0\0"
    assert patch_grldr.restore_hangup(p, bak, False) == "restored"
    assert patch_grldr.restore_file(p, bak, False) == "restored"
    assert p.read_bytes() == orig
    assert patch_grldr.restore_hangup(p, bak, False) == "already"


def test_hangup_restore_without_backup_refused(tmp_path):
    p = make_h(tmp_path, hang=b"\0\0" + HANG[2:])
    before = p.read_bytes()
    assert patch_grldr.restore_hangup(p, tmp_path / "bak", False) == "refused"
    assert p.read_bytes() == before


def test_main_reports_each_patch(tmp_path, monkeypatch, capsys):
    root = tmp_path / "E2B"
    (root / "_ISO/e2b/grub").mkdir(parents=True)
    a = make_h(root, name="grldr")
    b = make_h(root / "_ISO/e2b/grub", name="grldr_046")
    monkeypatch.setattr(patch_grldr.e2bstick, "find_partitions", lambda: {"E2B": root})
    monkeypatch.setattr(patch_grldr, "BACKUP_DIR", tmp_path / "bak")
    before = (a.read_bytes(), b.read_bytes())
    assert patch_grldr.main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert f"{a} [msg-byte]: would patch" in out and f"{a} [hangup]: would patch" in out
    assert f"{b} [hangup]: would patch" in out
    assert (a.read_bytes(), b.read_bytes()) == before
    assert patch_grldr.main([]) == 0
    assert patch_grldr.main([]) == 0
    out = capsys.readouterr().out
    assert f"{a} [msg-byte]: already" in out and f"{b} [hangup]: already" in out
    assert patch_grldr.main(["--restore"]) == 0
    assert (a.read_bytes(), b.read_bytes()) == before


def test_msg_patch_does_not_back_up_hangup_patched_file(tmp_path):
    """No backup yet and the hangup line is already blanked: the file is not the original, refuse."""
    p = make_h(tmp_path, hang=b"\0\0" + HANG[2:])
    before = p.read_bytes()
    assert patch_grldr.patch_file(p, tmp_path / "bak", False) == "refused"
    assert p.read_bytes() == before
    assert not (tmp_path / "bak").exists()
