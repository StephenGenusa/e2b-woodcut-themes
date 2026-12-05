import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import build_config  # noqa: E402
import build_images  # noqa: E402

SPEC = json.loads((ROOT / "themes.json").read_text())
IDS = [t["id"] for t in SPEC["themes"]]
LAYOUT = SPEC["layout"]
STICK_E2B = ROOT / "build" / "stick" / "E2B"
CFG = STICK_E2B / "_ISO" / "MyE2B.cfg"
DEFAULTS = STICK_E2B / "_ISO" / "menu_defaults.txt"
JPG_RE = re.compile(r"(/_ISO/[^\s\"]+?\.jpg)", re.I)


@pytest.fixture(scope="module", autouse=True)
def images():
    for tid in IDS:
        d = build_images.theme_dir(tid)
        if not (d / "splash_1024_2.jpg").exists():
            build_images.build(tid)


def generate(**kw):
    build_config.build(**kw)
    return CFG.read_bytes(), DEFAULTS.read_bytes()


def text(raw):
    return raw.decode("ascii").replace("\r\n", "\n")


def code_lines(raw):
    """Non-comment, non-blank lines."""
    return [ln for ln in text(raw).split("\n") if ln.strip() and not ln.lstrip().startswith("#")]


def blocks(raw):
    """Map batch label -> list of code lines up to the next label."""
    out, cur = {}, None
    for ln in code_lines(raw):
        if ln.startswith(":"):
            cur = ln[1:].strip()
            out[cur] = []
        elif cur is not None:
            out[cur].append(ln)
    return out


def assert_crlf(raw):
    assert raw.count(b"\n") == raw.count(b"\r\n")
    assert b"\r\r" not in raw


def test_first_line_bat_crlf():
    cfg, dfl = generate()
    assert cfg.startswith(b"!BAT\r\n")
    assert_crlf(cfg)
    assert_crlf(dfl)


def test_no_animate_or_stamp():
    cfg, _ = generate()
    for ln in text(cfg).split("\n"):
        assert not re.match(r"^\s*set (ANIMATE|ANIMFD3|STAMP\d)=", ln, re.I), ln


def test_keeps_owner_settings():
    cfg, _ = generate()
    t = text(cfg)
    for s in ("vbeprobe", "set EXTOFF=1", "set NOHELPER=1", "date&time=yyyy-MM-dd  HH:mm:ss",
              'cat --locate="800 x 600" (md)0x220+5 > nul || set GMODE=1024',
              'if "%LANG%"=="" set LANG=ENG', "set KBD="):
        assert s in t, s


def test_three_theme_branches_and_paths():
    cfg, dfl = generate()
    t = text(cfg)
    for tid in IDS:
        assert f"e2b_themes/{tid}/" in t
    paths = set(JPG_RE.findall(t)) | set(JPG_RE.findall(text(dfl)))
    assert len(paths) == 3 * 2 * 4  # themes x resolutions x (menu + 3 splash steps)
    for p in paths:
        assert (STICK_E2B / p.lstrip("/")).is_file(), p


def test_1024_branch_uses_1024_assets():
    cfg, _ = generate()
    b = blocks(cfg)
    k1024 = [k for k in b if k.endswith("_1024")]
    k800 = [k for k in b if k.endswith("_800")]
    assert len(k1024) == len(k800) == len(IDS) + 1  # one per theme + the layout block
    for keys, res, other in ((k1024, "1024", "800"), (k800, "800", "1024")):
        for k in keys:
            body = "\n".join(b[k])
            for p in JPG_RE.findall(body):
                assert f"_{res}" in p and f"_{other}" not in p, (k, p)
        lay = "\n".join(b[f"layout_{res}"])
        for var, val in LAYOUT[res].items():
            assert re.search(rf"\bset {var}={val}\b", lay), (res, var)
        for var, val in LAYOUT[other].items():
            if LAYOUT[other][var] != LAYOUT[res][var]:
                assert not re.search(rf"\bset {var}={val}\b", lay), (res, var)
    # the branch to the 1024 blocks follows the final GMODE (after the vbeprobe fallback)
    t = text(cfg)
    assert t.index("|| set GMODE=1024") < t.index('if "%GMODE%"=="1024" goto :layout_1024')


def test_force_theme():
    cfg, _ = generate(force_theme="d")
    t = text(cfg)
    assert "e2b_themes/d/" in t
    assert "e2b_themes/c1" not in t and "e2b_themes/e/" not in t
    assert "@random" not in t
    with pytest.raises(ValueError):
        build_config.build(force_theme="zz")


def test_force_gmode():
    cfg, _ = generate(force_gmode="1024")
    lines = code_lines(cfg)
    i = lines.index('cat --locate="800 x 600" (md)0x220+5 > nul || set GMODE=1024')
    assert lines[i + 1] == "set GMODE=1024"
    normal, _ = generate()
    assert "set GMODE=1024\n" not in text(normal).replace("|| set GMODE=1024\n", "")
    with pytest.raises(ValueError):
        build_config.build(force_gmode="800")


def test_deterministic():
    a = generate(force_theme="e", force_gmode="1024")
    b = generate(force_theme="e", force_gmode="1024")
    assert a == b
    assert generate() == generate()


def test_splash_only_on_first_load():
    """Every splashimage / graphics-mode call in MyE2B.cfg is skipped on an F8 reload (DONEMENU=1)."""
    cfg, _ = generate()
    for ln in code_lines(cfg):
        if re.search(r"\b(splashimage|graphicsmode|Fn\.70|Fn\.5)\b", ln) or "THEMESPL=1" in ln:
            assert ln.startswith('if not "%DONEMENU%"=="1" '), ln


def test_heading_and_colours():
    cfg, _ = generate(force_theme="e")
    t = text(cfg)
    assert "set HEADING=MAIN MENU  %VER%  %B64%" in t
    e = next(x for x in SPEC["themes"] if x["id"] == "e")
    hx = lambda k: "0x" + e[k].lstrip("#").lower()  # noqa: E731
    assert f"set HCOLOUR={hx('ink')}" in t
    assert f"set FCOLOUR={hx('help_text')}" in t
    assert f"highlight=0x00{e['hl_bar'][1:].lower()}00{e['hl_text'][1:].lower()}" in t
    assert "set redir=1" in t and "set redirp=1" in t
    assert re.search(r"^set MYWBMP=/_ISO/e2b_themes/e/splash_800_2\.jpg$", t, re.M)


def test_menu_defaults_guarded():
    _, dfl = generate()
    lines = code_lines(dfl)
    sp = [ln for ln in lines if "splashimage" in ln]
    assert len(sp) == 1
    assert re.match(r'^if "%THEMESPL%"=="1" splashimage %THEMEBG% > nul && set THEMESPL=\s*$', sp[0])


def test_owner_settings_before_any_drawing():
    """A failing splashimage must never skip the owner's settings (Task 7 review item)."""
    cfg, _ = generate()
    lines = code_lines(cfg)
    first_draw = min(i for i, ln in enumerate(lines) if re.search(r"\b(splashimage|graphicsmode)\b", ln))
    for s in ("set HEADING=", "set EXTOFF=1", "set NOHELPER=1", "set KBD=", "set HELPTEXT=", "setmenu --string="):
        assert any(i < first_draw for i, ln in enumerate(lines) if ln.startswith(s)), s


def test_vbeprobe_runs_with_messages_on():
    """The grldr patch (debug msg=0) empties vbeprobe output; the probe must run with msg on (QEMU, Task 7)."""
    cfg, _ = generate()
    lines = code_lines(cfg)
    i = next(i for i, ln in enumerate(lines) if "vbeprobe" in ln)
    assert lines[i - 1].startswith("debug msg=1")
    assert lines[i + 1].startswith("debug msg=0")


def test_footer_fits_cream_side():
    cfg, _ = generate()
    ht = next(ln for ln in code_lines(cfg) if ln.startswith("set HELPTEXT="))
    shown = ht[len("set HELPTEXT="):].replace("%^LANG%", "ENG").replace("\\x20", " ")
    col = int(build_config.FOOTER["800"][2:])  # HBTM=YYXX
    assert col + len(shown) - 1 < 67  # 800: text left of col 67 / x 536 (the stricter of the two)


def test_nodelay_written():
    build_config.build()
    assert (build_config.OUT / "nodelay.txt").is_file()


def test_theme_slot_write_and_recall_match():
    """The F8 recall reads the same (md) slot the first load writes (0x1000: 0xb000 was clobbered in QEMU)."""
    cfg, _ = generate()
    t = text(cfg)
    w = re.findall(r"^write (\(md\)0x[0-9a-f]+\+1) E2BTHEME=", t, re.M)
    r = set(re.findall(r'^cat --locate="E2BTHEME=\w+\." (\(md\)0x[0-9a-f]+\+1)', t, re.M))
    assert w == ["(md)0x1000+1"] and r == {"(md)0x1000+1"}


def test_random_pick_is_modulo():
    """%@random% mod N via '%%' (QEMU: '*' in set /a gives 0, the old re-roll loop was biased)."""
    cfg, _ = generate()
    lines = code_lines(cfg)
    assert "set /a R=%@random% > nul" in lines
    assert f"set /a T=%R% %% {len(IDS)} > nul" in lines
    assert not any("*" in ln for ln in lines if ln.startswith("set /a"))
