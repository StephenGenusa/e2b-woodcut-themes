import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import bootshot  # noqa: E402


def test_qemu_args_legacy_readonly_snapshot():
    args = bootshot.build_qemu_args("/dev/sdz", False, "/tmp/q.sock", None)
    joined = " ".join(args)
    # QEMU 6.2 rejects snapshot=on+readonly=on on one drive; snapshot discards writes
    assert "snapshot=on" in joined
    assert "pflash" not in joined


def test_qemu_args_uefi_has_ovmf():
    args = bootshot.build_qemu_args("/dev/sdz", True, "/tmp/q.sock", "/tmp/vars.fd")
    pflash = [a for a in args if "if=pflash" in a]
    assert len(pflash) == 2
    code = [a for a in pflash if "OVMF_CODE" in a]
    assert len(code) == 1 and "readonly=on" in code[0]
    assert any("/tmp/vars.fd" in a for a in pflash)


def test_unreadable_disk_message(capsys):
    with pytest.raises(SystemExit) as e:
        bootshot.main(["--disk", "/nonexistent/sdz", "--out", "/tmp/unused-shots"])
    assert e.value.code == 2
    out = capsys.readouterr()
    assert "setfacl" in out.out + out.err


def test_parse_keys():
    assert bootshot.parse_keys("down@12.0,ret@13.5,esc@16") == [
        ("down", 12.0), ("ret", 13.5), ("esc", 16.0)]
    assert bootshot.parse_keys("") == []
    with pytest.raises(ValueError):
        bootshot.parse_keys("down")
