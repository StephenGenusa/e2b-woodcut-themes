<h1 align="center">Easy2Boot Woodcut Themes</h1>

<p align="center">
  Three woodcut-style themes for an <a href="https://easy2boot.xyz">Easy2Boot</a> USB stick,
  with a different one picked at random on every boot.
</p>

<p align="center">
  <a href="https://github.com/StephenGenusa/e2b-woodcut-themes/actions/workflows/tests.yml"><img alt="tests" src="https://github.com/StephenGenusa/e2b-woodcut-themes/actions/workflows/tests.yml/badge.svg"></a>
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-2f6f6a">
  <img alt="Python 3" src="https://img.shields.io/badge/python-3-1b2a3a">
  <img alt="Platform: Linux" src="https://img.shields.io/badge/platform-Linux-a87b22">
  <img alt="Easy2Boot v2.21" src="https://img.shields.io/badge/Easy2Boot-v2.21-161616">
  <img alt="agFM 1.A4" src="https://img.shields.io/badge/agFM-1.A4-55606b">
</p>

<p align="center">
  <img src="docs/img/slideshow.gif" width="800" alt="Slideshow: splash and main menu for each of the three themes">
</p>

The themes cover both boot paths: the legacy BIOS menu (grub4dos) and the UEFI file manager
(agFM). Each boot shows a splash with a stepped loading bar, then the menu on a matching
background with matching colours.

| Machine Heart (`c1`) | Orbital Horizon (`d`) | Brass Orbit Core (`e`) |
|:---:|:---:|:---:|
| ![Machine Heart menu](docs/img/c1_menu.png) | ![Orbital Horizon menu](docs/img/d_menu.png) | ![Brass Orbit Core menu](docs/img/e_menu.png) |

The images above come from `build_images.py --preview`, which draws a sample menu over the
real backgrounds using the same layout numbers the stick uses.

> [!WARNING]
> This project writes to your Easy2Boot stick and patches its `grldr` boot loader in place.
> Originals are backed up first and every step can be undone, but try `--dry-run` before
> anything else. It is an independent project, not affiliated with or endorsed by Easy2Boot.

## Features

- **Random theme on every boot**, for both the legacy and UEFI menus.
- **Splash with a loading bar** that replaces Easy2Boot's blue banner and its 5-second wait.
- **Quiet startup**: an optional `grldr` patch hides the grub4dos text that prints before the menu.
- **800x600 and 1024x768** layouts; the config falls back to 1024 when a machine has no 800x600 mode.
- **Safe install**: files are backed up once before they are replaced, every created file is
  recorded in a manifest, and `--restore` puts everything back.
- **Generated art**: the woodcut panels are drawn by a script, so they can be changed and re-rendered.

## Requirements

- Linux, with the stick mounted. It is found by its partition labels, `E2B` (NTFS) and
  `E2B_PTN2` (FAT32), never by device name.
- Python 3 (developed on 3.13), with `pillow` and `pytest` (see `requirements.txt`).
- `rsvg-convert` (package `librsvg2-bin`) to render the images.
- Optional, for testing: `qemu-system-x86_64`, plus the `ovmf` package for UEFI.

Tested with Easy2Boot v2.21, grub4dos 0.4.6a and agFM 1.A4.

## Quick start

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

.venv/bin/python install.py --dry-run     # show what would change
.venv/bin/python install.py               # build and copy to the stick
.venv/bin/python patch_grldr.py           # optional: hide the grub4dos startup text
```

Other install options:

```sh
.venv/bin/python install.py --rebuild         # also re-render all images (about 25 s)
.venv/bin/python install.py --force-theme d   # testing only: always use one theme
```

## What it puts on the stick

Partition 1 (`E2B`):

| Path | Change |
|---|---|
| `/_ISO/MyE2B.cfg` | Replaced. Picks the theme, shows the splash, sets colours and the 62-column menu (78 at 1024x768). |
| `/_ISO/menu_defaults.txt` | New. Swaps the splash for the menu background when the menu appears. |
| `/_ISO/nodelay.txt` | New. Skips Easy2Boot's blue banner screen and its wait. |
| `/_ISO/e2b_themes/<c1\|d\|e>/` | New. Menu backgrounds and splash frames for each theme. |
| `/grldr`, `/_ISO/e2b/grub/grldr_046` | Patched, only if you run `patch_grldr.py`. |

Partition 2 (`E2B_PTN2`):

| Path | Change |
|---|---|
| `/boot/grubfm/startup_menu.txt` | New. A copy of agFM's `startup_default.cfg` with the theme block changed to a random pick. |
| `/boot/grubfm/themes/e2b_<c1\|d\|e>/` | New. The agFM theme files, background and icons. |

Your original `MyE2B.cfg` is saved to `backup/E2B/_ISO/MyE2B.cfg`, and every created file is
listed in `backup/manifest.json`. Keep the `backup/` folder: restore depends on it.

`templates/MyE2B.cfg.tmpl` replaces your own `MyE2B.cfg`, so copy any settings you rely on
into the template's settings section before installing.

## Restore

```sh
.venv/bin/python install.py --restore       # put back MyE2B.cfg, delete every created file
.venv/bin/python patch_grldr.py --restore   # undo both grldr patches
```

## The grldr patch

grub4dos prints startup text before Easy2Boot's config runs. `patch_grldr.py` hides it by
patching `/grldr` and `/_ISO/e2b/grub/grldr_046` in place:

- **msg-byte**: at offset `0x2073`, byte `0x02` becomes `0x00` (silent startup, as described
  in Easy2Boot's `_ISO/Sample_MyE2B.cfg`).
- **hangup**: the first two bytes of the string `If hangup, use 'geometry --lba1sector (%d)'...`
  become NULs, the same change Easy2Boot's own PatchMe makes.

The MBR is never touched. Before the first patch, each file is backed up to
`backup/grldr/<name>.orig`. Each patch reports `patched`, `already` or `refused`. `refused`
means the bytes are not what the script expects, usually a newer grub4dos build, and nothing
is changed.

**An Easy2Boot update replaces grldr and brings the text back.** After an update:

```sh
.venv/bin/python patch_grldr.py --dry-run   # "would patch" means the update undid it
.venv/bin/python patch_grldr.py
```

The old `.orig` backups then belong to the previous grldr. Move `backup/grldr/` aside before
patching if you want restore to return the new build. If the themes vanish after an update,
re-run `install.py`.

## Changing the themes

| File | Purpose |
|---|---|
| `themes.json` | Theme names, colours and menu layout numbers. |
| `tools/make_art.py` | Generates the art into `src/art_*.svg`. Edit the generator, not the SVGs. |
| `build_images.py` | Renders backgrounds and splash frames. `--preview` writes `build/preview/`. |
| `build_config.py`, `build_agfm.py` | Build the grub4dos config and the agFM themes from `templates/`. |
| `mockups/` | The early design mockups the themes grew from. |

## Testing

```sh
.venv/bin/pytest -q
```

The tests rewrite `build/`, so re-run `install.py` afterwards if you need a specific build on
the stick. The agFM tests are skipped when no stick is mounted.

To boot the real stick in QEMU, set `E2B_DISK` to the stick's device. Writes are discarded
unless you pass `--write`:

```sh
E2B_DISK=/dev/sdX tools/qemu.sh --dry-run   # show the disk and the QEMU command
E2B_DISK=/dev/sdX tools/qemu.sh             # legacy BIOS
E2B_DISK=/dev/sdX tools/qemu.sh --uefi      # UEFI (agFM)
```

`tools/qemu.sh` can also be copied to the root of the stick and run from there; it then finds
the disk by itself.

`tools/bootshot.py` boots the stick headless and saves a screenshot every half second. It
needs read access to the device, which lasts until the stick is next replugged:

```sh
sudo setfacl -m u:$USER:r /dev/sdX
.venv/bin/python tools/bootshot.py --seconds 30 --out shots/test          # legacy
.venv/bin/python tools/bootshot.py --uefi --seconds 30 --out shots/test-uefi
```

## Known limits

- The loading bar has 3 fixed steps, not real progress. The first two show almost together.
- The theme in use is remembered across F8 reloads in grub4dos memory at `(md)0x1000`. If
  something overwrites it, the colours may re-roll after F8. This is cosmetic only.
- The footer help line no longer shows `www.easy2boot.xyz`.
- agFM: long entry names are clipped at the list edge. Only 1024x768 and UEFI64 were tested.
- The 62-column layout had limited QEMU testing: 8 random legacy boots and no UEFI re-check.

## License

[MIT](LICENSE). Easy2Boot, grub4dos and agFM belong to their own authors; none of their
files are included here.
