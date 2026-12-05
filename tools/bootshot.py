#!/usr/bin/env python3
"""Boot the real E2B stick read-only in headless QEMU and capture screenshots.

The VM uses snapshot=on, so nothing is ever written to the stick.
"""
import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

OVMF = Path("/usr/share/OVMF")
OVMF_CODE = OVMF / "OVMF_CODE_4M.fd"
OVMF_VARS = OVMF / "OVMF_VARS_4M.fd"


def build_qemu_args(disk, uefi, qmp_sock, vars_file):
    args = ["-name", "E2B shot", "-display", "none", "-vga", "std", "-m", "2048"]
    if os.access("/dev/kvm", os.R_OK | os.W_OK):
        args += ["-enable-kvm", "-cpu", "host"]
    # QEMU 6.2 rejects snapshot=on together with readonly=on; snapshot discards writes
    args += ["-drive",
             f"file={disk},format=raw,if=ide,index=0,media=disk,snapshot=on"]
    if uefi:
        args += ["-machine", "q35",
                 "-drive", f"if=pflash,format=raw,readonly=on,file={OVMF_CODE}",
                 "-drive", f"if=pflash,format=raw,file={vars_file}"]
    args += ["-qmp", f"unix:{qmp_sock},server,nowait"]
    return args


def drop_cache(disk):
    """Forget the block device's cached pages before booting it.

    The stick's NTFS partition is mounted with the kernel ntfs3 driver, whose writes do not update
    the page cache of /dev/sdX. Without this, QEMU (which reads /dev/sdX through that cache) boots
    whatever was cached by an earlier run: Task 7's first boot showed the old, un-themed stick.
    POSIX_FADV_DONTNEED needs no root and only drops clean pages, so it is safe after sync.
    """
    try:
        fd = os.open(disk, os.O_RDONLY)
    except OSError:
        return
    try:
        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
    finally:
        os.close(fd)


def parse_keys(spec):
    keys = []
    for item in filter(None, (s.strip() for s in (spec or "").split(","))):
        name, sep, at = item.partition("@")
        if not sep or not name:
            raise ValueError(f"bad key item {item!r}: use keyname@seconds")
        keys.append((name, float(at)))
    return sorted(keys, key=lambda k: k[1])


def find_disk():
    import e2bstick
    part = e2bstick.find_partitions()["E2B"]
    src = subprocess.run(["findmnt", "-no", "SOURCE", "-T", str(part)],
                         check=True, capture_output=True, text=True).stdout.strip()
    parent = subprocess.run(["lsblk", "-no", "PKNAME", src], check=True,
                            capture_output=True, text=True).stdout.split()[0]
    return f"/dev/{parent}"


class Qmp:
    def __init__(self, path, timeout=20):
        self.sock = socket.socket(socket.AF_UNIX)
        end = time.time() + timeout
        while True:
            try:
                self.sock.connect(path)
                break
            except OSError:
                if time.time() > end:
                    raise
                time.sleep(0.1)
        self.f = self.sock.makefile("rw")
        self.f.readline()  # greeting
        self.cmd("qmp_capabilities")

    def cmd(self, name, **arguments):
        self.f.write(json.dumps({"execute": name, "arguments": arguments}) + "\n")
        self.f.flush()
        while True:
            msg = json.loads(self.f.readline())
            if "return" in msg:
                return msg["return"]
            if "error" in msg:
                raise RuntimeError(msg["error"])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--uefi", action="store_true")
    ap.add_argument("--seconds", type=float, default=40)
    ap.add_argument("--every", type=float, default=0.5)
    ap.add_argument("--keys", default="", help="keyname@seconds,... (QMP qcodes)")
    ap.add_argument("--disk", help="override disk, e.g. /dev/sdk")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    keys = parse_keys(a.keys)

    disk = a.disk or find_disk()
    if not os.access(disk, os.R_OK):
        print(f"cannot read {disk}\nrun:  sudo setfacl -m u:$USER:r {disk}", file=sys.stderr)
        sys.exit(2)

    from PIL import Image
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="bootshot."))
    sock = tmp / "qmp.sock"
    vars_file = None
    if a.uefi:
        vars_file = tmp / "vars.fd"
        shutil.copy(OVMF_VARS, vars_file)
    subprocess.run(["sync"])
    drop_cache(disk)
    proc = subprocess.Popen(["qemu-system-x86_64"] + build_qemu_args(
        disk, a.uefi, sock, vars_file), stdout=subprocess.DEVNULL)
    frames = []
    try:
        q = Qmp(str(sock))
        t0 = time.time()
        n = 0
        pending = list(keys)
        while True:
            t = time.time() - t0
            if t > a.seconds:
                break
            while pending and pending[0][1] <= t:
                q.cmd("send-key", keys=[{"type": "qcode", "data": pending.pop(0)[0]}])
            ppm = tmp / "f.ppm"
            q.cmd("screendump", filename=str(ppm))
            name = f"frame_{n:04d}.png"
            Image.open(ppm).save(out / name)
            frames.append({"file": name, "t": round(t, 2)})
            n += 1
            time.sleep(max(0, t0 + n * a.every - time.time()))
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(tmp, ignore_errors=True)
    (out / "frames.json").write_text(json.dumps(frames, indent=1))
    print(f"{len(frames)} frames in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
