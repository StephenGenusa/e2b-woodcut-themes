#!/usr/bin/env python3
"""Generate the grub4dos theme config for the E2B stick.

Writes, with CRLF line endings:
  build/stick/E2B/_ISO/MyE2B.cfg          (owner settings + random theme + stepped splash)
  build/stick/E2B/_ISO/menu_defaults.txt  (shows the menu background when the Main Menu appears)
  build/stick/E2B/_ISO/nodelay.txt       (E2B's documented switch: grldr's built-in menu skips the blue
                                          'EASY2BOOT' banner and its ~4 s pause when this file exists)

Output depends only on themes.json, the templates and the two force options, so it is deterministic.

Usage: build_config.py [--force-theme ID] [--force-gmode 1024]
(both force options are for QEMU testing only)
"""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TEMPLATES = ROOT / "templates"
OUT = ROOT / "build" / "stick" / "E2B" / "_ISO"
THEME_ROOT = "/_ISO/e2b_themes"  # partition-absolute, as grub4dos sees it
RESOLUTIONS = ("800", "1024")

# Per resolution: footer HELPTEXT position (HBTM=YYXX) and the clock column. The footer goes on the
# line after grub4dos's 4 menu-help lines + 1 message line (tophelp+5): 36 at 800, 46 at 1024 (the
# owner's existing 1024 value). The clock sits over the dark art panel (col 74 at 800, x1.28 at 1024).
FOOTER = {"800": "3601", "1024": "4601"}
CLOCK_COL = {"800": 74, "1024": 95}

# Only its existence matters: the menu embedded in E2B's /grldr runs
# 'if exist /_ISO/nodelay.txt configfile /menu.lst' before drawing its blue banner (see eBook #1).
NODELAY = ("Created by install.py (E2B themes).\n"
           "While this file exists grldr skips the blue EASY2BOOT banner and goes straight to the themed splash.\n")


def load_spec():
    return json.loads((ROOT / "themes.json").read_text())


def hx(colour):
    """'#2F6F6A' -> '0x2f6f6a' (grub4dos 24-bit colour)."""
    return "0x" + colour.lstrip("#").lower()


def hl64(bar, text):
    """64-bit highlight colour 0x00BBBBBB00TTTTTT: background bar + foreground text."""
    return "0x00" + bar.lstrip("#").lower() + "00" + text.lstrip("#").lower()


def layout_block(res, lay):
    lines = [f":layout_{res}"]
    lines += [f"set {k}={lay[k]}" for k in ("rstart", "menuw", "topstart", "noitems", "tophelp")]
    lines += [
        "# heading on the line above the menu box, under the baked title",
        f"set HEADPOS={lay['topstart'] - 1:02d}00",
        f"set HBTM={FOOTER[res]}",
        f"set TCLKX={CLOCK_COL[res]}",
    ]
    if res != RESOLUTIONS[-1]:
        lines.append("goto :layout_done")
    return lines


def theme_block(t):
    tid = t["id"]
    d = f"{THEME_ROOT}/{tid}"
    lines = [
        f":theme_{tid}",
        f"# {tid}: {t['name']}",
        f"set TID={tid}",
        f"set HCOLOUR={hx(t['ink'])}",
        f"set FCOLOUR={hx(t['help_text'])}",
        f"color normal={hx(t['ink'])} highlight={hl64(t['hl_bar'], t['hl_text'])} "
        f"helptext={hx(t['help_text'])} standard={hx(t['ink'])} border={hx(t['accent'])}",
        f"set TCLOCK={hx(t['paper'])}",
        f'if "%GMODE%"=="1024" goto :{tid}_1024',
    ]
    for res in RESOLUTIONS:
        lines += [
            f":{tid}_{res}",
            f"set TSPL0={d}/splash_{res}_0.jpg",
            f"set TSPL1={d}/splash_{res}_1.jpg",
            f"set MYWBMP={d}/splash_{res}_2.jpg",
            f"set THEMEBG={d}/menu_{res}.jpg",
            "goto :theme_done",
        ]
    return lines


def pick_random(themes):
    ids = [t["id"] for t in themes]
    lines = [
        "set T=",
        "set R=0",
        "errorcheck off",
        'if "%DONEMENU%"=="1" goto :theme_recall',
        ":theme_roll",
        f"# T = %@random% (0-32767) mod {len(ids)}. In a call-ed batch file '%%' is a literal '%' (modulo).",
        "# QEMU (Task 7) checked grub4dos set /a: '%R% %% 3', '/', '&' and '>>' work; '%R%*3' gives 0. The",
        "# first version ('&3', re-roll on 3) picked c1 in 11 of 18 boots, so it was replaced.",
        "set /a R=%@random% > nul",
        f"set /a T=%R% %% {len(ids)} > nul",
        "goto :theme_map",
        ":theme_recall",
    ]
    lines += [f'cat --locate="E2BTHEME={tid}." (md)0x1000+1 > nul && set T={i}'
              for i, tid in enumerate(ids)]
    lines += [
        'if "%T%"=="" goto :theme_roll',
        ":theme_map",
        "errorcheck on",
    ]
    # T=0 (or anything unexpected) falls through to the first theme
    lines += [f'if "%T%"=="{i}" goto :theme_{tid}' for i, tid in enumerate(ids) if i]
    return lines


def render_cfg(spec, force_theme=None, force_gmode=None):
    themes = spec["themes"]
    if force_theme is not None:
        chosen = [t for t in themes if t["id"] == force_theme]
        if not chosen:
            raise ValueError(f"unknown theme {force_theme!r}; expected one of "
                             f"{[t['id'] for t in themes]}")
        pick = [f"# Forced theme (test build: build_config.py --force-theme {force_theme})"]
        themes = chosen
    else:
        pick = pick_random(themes)
    if force_gmode not in (None, "1024"):
        raise ValueError(f"force_gmode must be None or '1024', not {force_gmode!r}")
    force = ["# Forced 1024x768 (test build: build_config.py --force-gmode 1024)",
             "set GMODE=1024"] if force_gmode else []

    layouts = []
    for res in RESOLUTIONS:
        layouts += layout_block(res, spec["layout"][res])
    blocks = []
    for t in themes:
        blocks += theme_block(t)

    tmpl = (TEMPLATES / "MyE2B.cfg.tmpl").read_text()
    return substitute(tmpl, {"FORCE_GMODE": force, "LAYOUTS": layouts, "PICK": pick,
                             "THEMES": blocks})


def substitute(tmpl, values):
    """Replace each line that is exactly @@KEY@@ with the given lines (none = line removed)."""
    out = []
    for ln in tmpl.splitlines():
        key = ln.strip()
        if key.startswith("@@") and key.endswith("@@"):
            out += values.pop(key[2:-2])
        else:
            out.append(ln)
    if values:
        raise ValueError(f"template is missing placeholders {sorted(values)}")
    text = "\n".join(out) + "\n"
    if "@@" in text:
        raise ValueError("unreplaced placeholder in template")
    return text


def write_crlf(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.replace("\r\n", "\n").replace("\n", "\r\n").encode("ascii")
    path.write_bytes(data)


def build(force_theme=None, force_gmode=None):
    spec = load_spec()
    cfg = render_cfg(spec, force_theme, force_gmode)
    defaults = substitute((TEMPLATES / "menu_defaults.txt.tmpl").read_text(), {})
    write_crlf(OUT / "MyE2B.cfg", cfg)
    write_crlf(OUT / "menu_defaults.txt", defaults)
    write_crlf(OUT / "nodelay.txt", NODELAY)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--force-theme", metavar="ID", help="always use this theme (testing)")
    ap.add_argument("--force-gmode", choices=["1024"], help="force 1024x768 (testing)")
    args = ap.parse_args(argv)
    build(args.force_theme, args.force_gmode)
    print(f"wrote MyE2B.cfg, menu_defaults.txt and nodelay.txt in {OUT}")


if __name__ == "__main__":
    main()
