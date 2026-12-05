#!/bin/bash
# qemu.sh - boot this Easy2Boot USB stick in QEMU from Linux.
#
# Finds the disk this script lives on, unmounts its partitions, boots the
# whole disk in QEMU, then mounts the partitions again when QEMU exits.
#
# By default the VM writes to a throwaway overlay (QEMU -snapshot), so nothing
# done inside the VM touches the stick. Use --write to let it change the stick.
#
# Usage: ./qemu.sh [--uefi] [--secureboot] [--write] [-m MB] [--dry-run]
#   --uefi        boot with UEFI firmware (OVMF) instead of legacy BIOS; tests agFM
#   --secureboot  UEFI with Secure Boot on and Microsoft keys enrolled
#   --write       write to the stick for real (no snapshot)
#   -m MB         VM memory in MB (default 4096)
#   --dry-run     show the disk and the QEMU command, change nothing

set -euo pipefail

UEFI=0 SECUREBOOT=0 SNAPSHOT=1 MEM=4096 DRYRUN=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --uefi) UEFI=1 ;;
    --secureboot) UEFI=1; SECUREBOOT=1 ;;
    --write) SNAPSHOT=0 ;;
    -m) MEM="${2:?-m needs a size in MB}"; shift ;;
    --dry-run) DRYRUN=1 ;;
    -h|--help) sed -n '2,15{s/^# \{0,1\}//;p}' "$0"; exit 0 ;;
    *) echo "Unknown option: $1 (try --help)" >&2; exit 2 ;;
  esac
  shift
done

die() { echo "ERROR: $*" >&2; exit 1; }

# Work out which disk we are on while the script is still on the stick.
if [[ -z "${E2B_DISK:-}" ]]; then
  self=$(realpath "$0")
  part=$(findmnt -no SOURCE -T "$self") || die "cannot find the partition holding $self"
  parent=$(lsblk -no PKNAME "$part" | head -1)
  [[ -n "$parent" ]] || die "cannot find the disk that $part belongs to"
  export E2B_DISK="/dev/$parent"
  # Run on from a temp copy so the stick's partitions can be unmounted.
  if [[ $DRYRUN -eq 0 ]]; then
    tmp=$(mktemp /tmp/e2b-qemu.XXXXXX.sh)
    cp "$self" "$tmp"
    cd /
    export E2B_SELF_COPY="$tmp"
    exec bash "$tmp" \
      $([[ $UEFI -eq 1 ]] && echo --uefi) \
      $([[ $SECUREBOOT -eq 1 ]] && echo --secureboot) \
      $([[ $SNAPSHOT -eq 0 ]] && echo --write) \
      -m "$MEM"
  fi
fi
DISK="$E2B_DISK"

# Refuse anything that is not a removable or USB disk, or that holds the running system.
read -r tran rm size model < <(lsblk -dno TRAN,RM,SIZE,MODEL "$DISK")
[[ "$tran" == usb || "$rm" == 1 ]] || die "$DISK is not a USB or removable disk ($tran, RM=$rm)"
if lsblk -nro MOUNTPOINT "$DISK" | grep -qxE '/|/boot|/boot/efi|/home|/usr'; then
  die "$DISK holds a system mount point; refusing"
fi

# QEMU command.
args=(-name "E2B test" -m "$MEM" -vga std)
[[ -e /dev/kvm ]] && args+=(-enable-kvm -cpu host)
drive="file=$DISK,format=raw,if=ide,index=0,media=disk"
[[ $SNAPSHOT -eq 1 ]] && drive+=",snapshot=on"
args+=(-drive "$drive")

VARS=""
if [[ $UEFI -eq 1 ]]; then
  OVMF=/usr/share/OVMF
  if [[ $SECUREBOOT -eq 1 ]]; then
    code=$OVMF/OVMF_CODE_4M.secboot.fd vars_src=$OVMF/OVMF_VARS_4M.ms.fd
    args+=(-machine q35,smm=on -global driver=cfi.pflash01,property=secure,value=on)
  else
    code=$OVMF/OVMF_CODE_4M.fd vars_src=$OVMF/OVMF_VARS_4M.fd
    args+=(-machine q35)
  fi
  [[ -f $code && -f $vars_src ]] || die "OVMF firmware not found in $OVMF (install the ovmf package)"
  VARS=$(mktemp /tmp/e2b-ovmf-vars.XXXXXX.fd)
  cp "$vars_src" "$VARS"
  args+=(-drive "if=pflash,format=raw,readonly=on,file=$code" -drive "if=pflash,format=raw,file=$VARS")
fi

echo "Disk:     $DISK  $size  $model"
echo "Firmware: $([[ $UEFI -eq 1 ]] && echo UEFI || echo legacy BIOS)$([[ $SECUREBOOT -eq 1 ]] && echo ', Secure Boot on')"
echo "Writes:   $([[ $SNAPSHOT -eq 1 ]] && echo 'discarded (snapshot)' || echo 'GO TO THE STICK')"
echo "Command:  sudo qemu-system-x86_64 $(printf "%q " "${args[@]}")"
if [[ $DRYRUN -eq 1 ]]; then
  [[ -n "$VARS" ]] && rm -f "$VARS"
  exit 0
fi

read -r -p "Unmount $DISK and boot it? [y/N] " ok
[[ "$ok" == [yY]* ]] || { rm -f "$VARS" "${E2B_SELF_COPY:-}"; exit 0; }

# Unmount every mounted partition, and remount them on exit.
mounted=$(lsblk -nro NAME,MOUNTPOINT "$DISK" | awk '$2 != "" {print "/dev/" $1}')
cleanup() {
  for p in $mounted; do udisksctl mount -b "$p" >/dev/null 2>&1 || true; done
  rm -f "$VARS" "${E2B_SELF_COPY:-}"
}
trap cleanup EXIT
sync
for p in $mounted; do
  udisksctl unmount -b "$p" >/dev/null 2>&1 || sudo umount "$p" || die "cannot unmount $p"
done

sudo qemu-system-x86_64 "${args[@]}"
