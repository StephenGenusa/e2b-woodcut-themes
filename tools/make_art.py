#!/usr/bin/env python3
"""Generate the SVG art sources in src/ (deterministic: every random choice is seeded).

The SVGs are committed; build_images.py only reads them. Re-run this after changing it:

    .venv/bin/python tools/make_art.py

Each art panel is drawn in its own "design space" and placed on the 800x600 sheet scaled by S
about the right-middle anchor (AX, AY) (see place()). The owner widened the legacy menu to 62
columns, so the panel had to narrow from x 462 to x >= 536 at 800: rather than crop, the whole
composition is scaled (S = 0.77) and the design space is extended vertically (YA..YB) so the
block still runs from the top of the screen to the bottom. Design x 466 lands at screen x ~541.
The ink filter is applied outside the scaling, so the ink texture keeps its screen size.
The art panels are transparent outside the block; nothing is printed on the paper side.

Print vocabulary used here:
  gouge()    a tapered carved mark (pointed ends, belly in the middle), in paper colour
  ribbon()   an engraved line whose width swells and thins along its length
  hatch()    tonal hatching made of ribbons; width follows a light/shade function
  carved_*   outlines with small hand-cut irregularities instead of perfect geometry
"""
import math
import random
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"

S = 0.77                                  # design space -> screen scale
AX, AY = 800.0, 300.0                     # anchor: right edge, vertical middle
YA = AY - AY / S - 6                      # design y that lands just above the screen top (~-96)
YB = AY + (600 - AY) / S + 6              # ... and just below the bottom (~696)
XR = 806                                  # design x past the right edge


def place(body):
    """Wrap design-space content so it lands on the 800x600 sheet."""
    return (f'<g transform="matrix({S} 0 0 {S} {AX * (1 - S):.2f} {AY * (1 - S):.2f})">'
            f'{body}</g>')


# ----------------------------------------------------------------------------- helpers

def n(v):
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def path_d(points, close=True):
    p = points
    d = "M" + " L".join(f"{n(x)} {n(y)}" for x, y in p)
    return d + ("Z" if close else "")


def gouge(x0, y0, x1, y1, w, bend=0.0, entry=0.42):
    """A tapered carved mark from (x0,y0) to (x1,y1), max width ~w."""
    dx, dy = x1 - x0, y1 - y0
    L = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / L, dx / L
    mx, my = x0 + dx * entry, y0 + dy * entry
    c1 = (mx + nx * (w + bend), my + ny * (w + bend))
    c2 = (mx - nx * (w - bend), my - ny * (w - bend))
    return (f"M{n(x0)} {n(y0)}Q{n(c1[0])} {n(c1[1])} {n(x1)} {n(y1)}"
            f"Q{n(c2[0])} {n(c2[1])} {n(x0)} {n(y0)}Z")


def ribbon(points, widths, taper=0.0):
    """Polygon of a line through points with per-point widths. taper: px over which ends point."""
    if len(points) < 2:
        return ""
    # cumulative length for tapering
    cum = [0.0]
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        cum.append(cum[-1] + math.hypot(bx - ax, by - ay))
    total = cum[-1]
    left, right = [], []
    for i, (x, y) in enumerate(points):
        if i == 0:
            dx, dy = points[1][0] - x, points[1][1] - y
        elif i == len(points) - 1:
            dx, dy = x - points[i - 1][0], y - points[i - 1][1]
        else:
            dx, dy = points[i + 1][0] - points[i - 1][0], points[i + 1][1] - points[i - 1][1]
        L = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / L, dx / L
        w = widths[i]
        if taper > 0:
            e = min(cum[i], total - cum[i])
            if e < taper:
                w *= max(0.0, e / taper) ** 0.6
        h = w / 2
        left.append((x + nx * h, y + ny * h))
        right.append((x - nx * h, y - ny * h))
    return path_d(left + right[::-1])


def hatch(inside, width_fn, angle_deg, spacing, bounds, step=1.2, min_w=0.22, taper=2.5,
          rng=None, jitter=0.0, phase=0.0, warp=None):
    """Hatching lines at angle inside region; returns list of path d strings.

    inside(x, y) -> bool ; width_fn(x, y) -> width in px ; bounds = (x0, y0, x1, y1).
    warp(x, y, t) -> (x, y) optionally bends each line (t = line offset).
    """
    a = math.radians(angle_deg)
    ux, uy = math.cos(a), math.sin(a)         # along the line
    vx, vy = -uy, ux                          # across lines
    x0, y0, x1, y1 = bounds
    corners = [(x0, y0), (x1, y0), (x0, y1), (x1, y1)]
    ts = [cx * vx + cy * vy for cx, cy in corners]
    ss = [cx * ux + cy * uy for cx, cy in corners]
    out = []
    t = min(ts) + phase % spacing
    while t <= max(ts):
        run_p, run_w = [], []
        s = min(ss)
        tj = t + (rng.uniform(-jitter, jitter) if rng and jitter else 0.0)
        while s <= max(ss) + step:
            x, y = ux * s + vx * tj, uy * s + vy * tj
            if warp:
                x, y = warp(x, y, tj)
            ok = x0 <= x <= x1 and y0 <= y <= y1 and inside(x, y)
            w = width_fn(x, y) if ok else 0.0
            if rng:
                w *= rng.uniform(0.88, 1.12)
            if ok and w >= min_w:
                run_p.append((x, y))
                run_w.append(w)
            else:
                if len(run_p) >= 2:
                    out.append(ribbon(run_p, run_w, taper))
                run_p, run_w = [], []
            s += step
        if len(run_p) >= 2:
            out.append(ribbon(run_p, run_w, taper))
        t += spacing
    return out


def carved_circle(cx, cy, r, rng, amp=0.6, k=64, nicks=0):
    pts = []
    ph = [rng.uniform(0, 6.28) for _ in range(3)]
    nick_at = {rng.randrange(k) for _ in range(nicks)}
    for i in range(k):
        a = 2 * math.pi * i / k
        rr = r + amp * (0.6 * math.sin(3 * a + ph[0]) + 0.3 * math.sin(7 * a + ph[1])
                        + 0.25 * math.sin(13 * a + ph[2])) + rng.uniform(-amp, amp) * 0.35
        if i in nick_at:
            rr -= amp * 2.2
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return path_d(pts)


def carved_poly(points, rng, amp=0.5, sub=6):
    """Subdivide a polygon's edges and jitter the points slightly."""
    out = []
    for (ax, ay), (bx, by) in zip(points, points[1:] + points[:1]):
        for i in range(sub):
            t = i / sub
            j = amp if i else amp * 0.4
            out.append((ax + (bx - ax) * t + rng.uniform(-j, j), ay + (by - ay) * t + rng.uniform(-j, j)))
    return path_d(out)


def quad_pts(p0, c, p1, k=40):
    return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * c[0] + t * t * p1[0],
             (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * c[1] + t * t * p1[1])
            for t in (i / k for i in range(k + 1))]


def block_outline(rng, top_x, bot_x, ctrl_x, notches=9):
    """The cut edge of the lino block: right part is the canvas edge, left edge hand-cut."""
    edge = quad_pts((bot_x, YB), (ctrl_x, (YA + YB) / 2), (top_x, YA), k=120)
    pts = [(top_x - 1, YA - 4), (XR, YA - 4), (XR, YB + 4), (bot_x, YB + 4)]
    notch_idx = set(rng.sample(range(5, 115), notches))
    ph = rng.uniform(0, 6.28)
    for i, (x, y) in enumerate(edge):
        x += 0.9 * math.sin(y / 23 + ph) + 0.5 * math.sin(y / 7.3 + 2 * ph) + rng.uniform(-0.45, 0.45)
        if i in notch_idx:
            x += rng.uniform(1.8, 3.2)          # a small chip cut into the edge
        pts.append((x, y))
    return path_d(pts), edge


def edge_x_at(edge, y):
    """x of the block's left edge at height y (edge is sampled top->bottom reversed)."""
    best = min(edge, key=lambda p: abs(p[1] - y))
    return best[0]


def dist_seg(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0 if L2 == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def dist_polylines(px, py, lines):
    best = 1e9
    for ln in lines:
        for a, b in zip(ln, ln[1:]):
            d = dist_seg(px, py, a[0], a[1], b[0], b[1])
            if d < best:
                best = d
    return best


def gouge_sweeps(rng, count, seed_fn, dir_fn, ok_fn, per=(3, 6), length=(6, 16), width=(0.7, 1.6),
                 gap=(2.6, 4.2)):
    """Clusters of near-parallel carved marks (how a gouge clears a background)."""
    out = []
    tries = 0
    while len(out) < count and tries < count * 40:
        tries += 1
        sx, sy = seed_fn()
        a = dir_fn(sx, sy)
        ux, uy = math.cos(a), math.sin(a)
        vx, vy = -uy, ux
        k = rng.randint(*per)
        g = rng.uniform(*gap)
        base_len = rng.uniform(*length)
        curve = rng.uniform(-0.09, 0.09)
        for j in range(k):
            off = (j - (k - 1) / 2) * g
            L = base_len * rng.uniform(0.6, 1.15) * (1 - 0.35 * abs(off) / (g * k))
            sh = rng.uniform(-2.5, 2.5)
            cx, cy = sx + vx * off + ux * sh, sy + vy * off + uy * sh
            x0, y0 = cx - ux * L / 2, cy - uy * L / 2
            x1, y1 = cx + ux * L / 2, cy + uy * L / 2
            if not (ok_fn(x0, y0) and ok_fn(x1, y1) and ok_fn(cx, cy)):
                continue
            out.append(gouge(x0, y0, x1, y1, rng.uniform(*width), bend=curve * L,
                             entry=rng.uniform(0.3, 0.5)))
    return out


def arc_pts(cx, cy, r, a0, a1, step=2.0):
    k = max(2, int(abs(a1 - a0) * r / step))
    return [(cx + r * math.cos(a0 + (a1 - a0) * i / k), cy + r * math.sin(a0 + (a1 - a0) * i / k))
            for i in range(k + 1)]


def ellipse_pt(cx, cy, rx, ry, rot_deg, t):
    r = math.radians(rot_deg)
    x, y = rx * math.cos(t), ry * math.sin(t)
    return (cx + x * math.cos(r) - y * math.sin(r), cy + x * math.sin(r) + y * math.cos(r))


def dashed_gouges(points, rng, dash=(3.5, 6.5), gap=(3.0, 5.0), w=(0.9, 1.4)):
    """Turn a polyline into a row of short carved dashes."""
    cum = [0.0]
    for a, b in zip(points, points[1:]):
        cum.append(cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))

    def at(s):
        for i in range(1, len(cum)):
            if cum[i] >= s:
                t = (s - cum[i - 1]) / ((cum[i] - cum[i - 1]) or 1)
                a, b = points[i - 1], points[i]
                return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        return points[-1]

    out, s = [], rng.uniform(0, 2)
    while s < cum[-1]:
        L = rng.uniform(*dash)
        e = min(cum[-1], s + L)
        p0, p1 = at(s), at(e)
        out.append(gouge(p0[0], p0[1], p1[0], p1[1], rng.uniform(*w), entry=0.45))
        s = e + rng.uniform(*gap)
    return out


def star(x, y, size, rng, w=None):
    """A carved four-point star: four tapered gouges cut outward from the centre."""
    w = w or max(0.7, size * 0.16)
    rot = rng.uniform(-0.15, 0.15)
    return [gouge(x, y, x + size * math.cos(rot + k * math.pi / 2), y + size * math.sin(rot + k * math.pi / 2),
                  w, entry=0.18) for k in range(4)]


def P(d, fill, extra=""):
    return f'<path d="{d}" fill="{fill}"{extra}/>' if d else ""


def group(paths, fill, extra=""):
    paths = [p for p in paths if p]
    if not paths:
        return ""
    body = "".join(f'<path d="{d}"/>' for d in paths)
    return f'<g fill="{fill}"{extra}>{body}</g>'


def svg_doc(body, defs=""):
    return ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            'width="800" height="600" viewBox="0 0 800 600">\n'
            f'<defs>{defs}</defs>\n{body}\n</svg>\n')


# ----------------------------------------------------------------------------- common.svg

def common_svg():
    """Shared defs. Colours here are neutral; paper colour is supplied by the composer.

    paperGrain  : fine tooth + soft mottling, multiplied over the whole sheet (art included,
                  so the carved paper-coloured areas carry the same grain as the margin)
    paperFibre  : long horizontal fibres
    ink         : what happens to ink on a hand-pulled block print -- wobbly cut edges, fine edge
                  roughness, pin-hole speckle where ink didn't take, and uneven ink density
    inkLight    : the same, gentler, for small type
    rough       : the mockups' edge roughness, kept for reference/small marks
    """
    defs = """
<filter id="paperGrain" x="0" y="0" width="100%" height="100%" color-interpolation-filters="sRGB">
  <feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves="3" seed="4" result="tooth"/>
  <feColorMatrix in="tooth" type="matrix" result="toothC"
    values="0 0 0 0 0.42  0 0 0 0 0.35  0 0 0 0 0.25  0.36 0 0 0 -0.15"/>
  <feTurbulence type="fractalNoise" baseFrequency="0.006 0.009" numOctaves="3" seed="17" result="mott"/>
  <feColorMatrix in="mott" type="matrix" result="mottC"
    values="0 0 0 0 0.50  0 0 0 0 0.42  0 0 0 0 0.30  0.16 0 0 0 -0.06"/>
  <feMerge><feMergeNode in="mottC"/><feMergeNode in="toothC"/></feMerge>
</filter>
<filter id="paperFibre" x="0" y="0" width="100%" height="100%" color-interpolation-filters="sRGB">
  <feTurbulence type="fractalNoise" baseFrequency="0.010 0.30" numOctaves="2" seed="9" result="f"/>
  <feColorMatrix in="f" type="matrix"
    values="0 0 0 0 0.50  0 0 0 0 0.42  0 0 0 0 0.30  0.13 0 0 0 -0.06"/>
</filter>
<filter id="ink" x="-3%" y="-3%" width="106%" height="106%" color-interpolation-filters="sRGB">
  <feTurbulence type="fractalNoise" baseFrequency="0.03" numOctaves="2" seed="7" result="wob"/>
  <feDisplacementMap in="SourceGraphic" in2="wob" scale="2.6" xChannelSelector="R" yChannelSelector="G" result="w1"/>
  <feTurbulence type="fractalNoise" baseFrequency="0.6" numOctaves="2" seed="2" result="edge"/>
  <feDisplacementMap in="w1" in2="edge" scale="1.15" xChannelSelector="R" yChannelSelector="G" result="w2"/>
  <feTurbulence type="fractalNoise" baseFrequency="0.75" numOctaves="2" seed="13" result="sp"/>
  <feColorMatrix in="sp" type="matrix" result="spm"
    values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  -34 0 0 0 28.2"/>
  <feTurbulence type="fractalNoise" baseFrequency="0.32 0.22" numOctaves="2" seed="21" result="mt"/>
  <feColorMatrix in="mt" type="matrix" result="mtm"
    values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  -0.7 0 0 0 1.42"/>
  <feTurbulence type="fractalNoise" baseFrequency="0.012 0.02" numOctaves="2" seed="31" result="st"/>
  <feColorMatrix in="st" type="matrix" result="stm"
    values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  -0.45 0 0 0 1.27"/>
  <feComposite in="spm" in2="mtm" operator="arithmetic" k1="1" result="m1"/>
  <feComposite in="m1" in2="stm" operator="arithmetic" k1="1" result="mask"/>
  <feComposite in="w2" in2="mask" operator="in"/>
</filter>
<filter id="inkLight" x="-3%" y="-10%" width="106%" height="120%" color-interpolation-filters="sRGB">
  <feTurbulence type="fractalNoise" baseFrequency="0.5" numOctaves="2" seed="3" result="edge"/>
  <feDisplacementMap in="SourceGraphic" in2="edge" scale="0.9" xChannelSelector="R" yChannelSelector="G" result="w"/>
  <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" seed="19" result="sp"/>
  <feColorMatrix in="sp" type="matrix" result="spm"
    values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  -22 0 0 0 15.4"/>
  <feTurbulence type="fractalNoise" baseFrequency="0.03 0.08" numOctaves="2" seed="23" result="mt"/>
  <feColorMatrix in="mt" type="matrix" result="mtm"
    values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  -1.2 0 0 0 1.62"/>
  <feComposite in="spm" in2="mtm" operator="arithmetic" k1="1" result="mask"/>
  <feComposite in="w" in2="mask" operator="in"/>
</filter>
<filter id="rough"><feTurbulence baseFrequency="0.6" numOctaves="2" seed="2"/><feDisplacementMap in="SourceGraphic" scale="2.2"/></filter>
<pattern id="hatch" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(35)"><rect width="5" height="2.2" fill="currentColor"/></pattern>
<pattern id="hatchFine" width="3.4" height="3.4" patternUnits="userSpaceOnUse" patternTransform="rotate(-25)"><rect width="3.4" height="1.1" fill="currentColor"/></pattern>
<pattern id="hatchH" width="4" height="4" patternUnits="userSpaceOnUse"><rect width="4" height="1.6" fill="currentColor"/></pattern>
"""
    return svg_doc("<!-- shared defs only; see build_images.compose() -->", defs)


# ----------------------------------------------------------------------------- C1

def art_c1():
    rng = random.Random(101)
    INK, TEAL, PAPER = "#161616", "#2f6f6a", "#f3ebd8"
    CX, CY = 640, 300
    block_d, edge = block_outline(rng, top_x=481, bot_x=467, ctrl_x=481, notches=12)

    # the buses keep their old screen heights (design y spread out by 1/S); the two left traces
    # run up/down beside the gear and then break out through the block's cut edge
    traces = [
        [(620, 200), (620, 58), (650, 28), (806, 28)],
        [(632, 200), (632, 64), (660, 36), (806, 36)],
        [(644, 200), (644, 70), (670, 44), (806, 44)],
        [(656, 200), (656, 88), (690, 54), (760, 54)],
        [(620, 400), (620, 542), (650, 572), (806, 572)],
        [(632, 400), (632, 536), (660, 564), (806, 564)],
        [(644, 400), (644, 530), (670, 556), (806, 556)],
        [(656, 400), (656, 512), (690, 546), (760, 546)],
        [(540, 288), (510, 288), (494, 272), (494, 90), (476, 72), (440, 72)],
        [(540, 300), (502, 300), (488, 314), (488, 512), (470, 530), (440, 530)],
        [(740, 288), (806, 288)],
        [(740, 300), (770, 300), (790, 320), (790, 440)],
        [(740, 312), (760, 312), (776, 328), (776, 392)],
        [(600, -40), (600, -96)],
        [(600, 640), (600, 700)],
    ]
    vias = [(760, 54), (760, 546), (790, 440), (776, 392), (600, -40), (600, 640)]

    def in_block(x, y, margin=5):
        return x > edge_x_at(edge, y) + margin and YA - 2 < y < YB + 2 and x < 802

    # --- background gouges: a broken halo hugging the gear, then sweeps that follow it round
    def tangential(x, y):
        return math.atan2(y - CY, x - CX) + math.pi / 2 + rng.uniform(-0.18, 0.18)

    def bg_ok(x, y):
        r = math.hypot(x - CX, y - CY)
        return (in_block(x, y, 7) and r > 170 and dist_polylines(x, y, traces) > 6.5
                and min(math.hypot(x - vx, y - vy) for vx, vy in vias) > 13)

    def halo_seed():
        a = rng.uniform(0, 2 * math.pi)
        r = rng.uniform(176, 196)
        return CX + r * math.cos(a), CY + r * math.sin(a)

    def far_seed():
        return rng.uniform(470, 800), rng.uniform(YA, YB)

    halo = []
    for i in range(120):                       # broken ring cut right around the teeth
        if rng.random() < 0.22:
            continue
        a = 2 * math.pi * i / 120 + rng.uniform(-0.02, 0.02)
        r = 165 + rng.uniform(-2.2, 2.2)
        L = rng.uniform(4.0, 11.0)
        x0, y0 = CX + r * math.cos(a), CY + r * math.sin(a)
        da = L / r
        x1, y1 = CX + r * math.cos(a + da), CY + r * math.sin(a + da)
        if bg_ok(x0, y0) or math.hypot(x0 - CX, y0 - CY) > 160:
            if dist_polylines(x0, y0, traces) > 5 and dist_polylines(x1, y1, traces) > 5:
                halo.append(gouge(x0, y0, x1, y1, rng.uniform(1.6, 2.3), entry=0.4))
    sweeps = gouge_sweeps(rng, 70, halo_seed, tangential, bg_ok, per=(1, 3), length=(16, 34),
                          width=(1.4, 2.3), gap=(5.5, 8.0))
    sweeps += gouge_sweeps(rng, 60, far_seed, tangential, bg_ok, per=(1, 3), length=(12, 26),
                           width=(1.1, 1.9), gap=(6.0, 9.0))
    # edge clearing: short vertical cuts along the cut edge of the block
    edge_cuts = []
    for _ in range(62):
        y = rng.uniform(YA + 4, YB - 4)
        x = edge_x_at(edge, y) + rng.uniform(4, 9)
        L = rng.uniform(8, 18)
        if bg_ok(x, y) and bg_ok(x, y + L):
            edge_cuts.append(gouge(x, y, x + rng.uniform(-0.8, 0.8), y + L, rng.uniform(1.2, 2.0)))

    # --- gear
    def in_gear(x, y):
        dx, dy = x - CX, y - CY
        r = math.hypot(dx, dy)
        if r < 127.5:
            return True
        if r > 151.5:
            return False
        a = math.atan2(dy, dx) + math.pi / 2           # teeth at multiples of 30 deg from top
        k = round(a / (math.pi / 6))
        da = a - k * math.pi / 6
        u = r * math.sin(da)                            # offset across the tooth
        half = 16.5 - (r - 122) * 0.15
        return abs(u) < half

    def half(r):
        return 16.5 - (r - 122) * 0.15

    gear_pts = []
    span = math.pi / 6
    for k in range(12):
        base = -math.pi / 2 + k * span
        j = lambda: rng.uniform(-0.45, 0.45)  # noqa: E731
        ab = math.asin(half(127.5) / 127.5)
        at = math.asin(half(151.5) / 151.5)
        # valley arc from the previous tooth to this one
        for i in range(1, 5):
            a = base - span + ab + (span - 2 * ab) * i / 5
            gear_pts.append((CX + (127.5 + j()) * math.cos(a), CY + (127.5 + j()) * math.sin(a)))
        for a, r in ((base - ab, 127.5), (base - at, 150.2), (base - at + 0.018, 151.6),
                     (base + at - 0.018, 151.6), (base + at, 150.2), (base + ab, 127.5)):
            gear_pts.append((CX + (r + j()) * math.cos(a), CY + (r + j()) * math.sin(a)))
    gear_d = path_d(gear_pts)

    LX, LY = -0.62, -0.78                               # light from the upper left

    def gear_shade(x, y):
        dx, dy = (x - CX) / 152, (y - CY) / 152
        s = -(dx * LX + dy * LY)                        # -1 lit .. +1 shadow
        return 0.3 + 1.55 * max(0.0, (s + 0.7) / 1.7) ** 1.3

    def gear_ring(x, y):
        return in_gear(x, y) and math.hypot(x - CX, y - CY) > 101

    gear_hatch = hatch(gear_ring, gear_shade, 35, 3.1, (CX - 155, CY - 155, CX + 155, CY + 155),
                       rng=rng, jitter=0.25, taper=2.0)
    # cross-hatch in the deepest shadow only
    gear_cross = hatch(gear_ring, lambda x, y: max(0, gear_shade(x, y) - 1.0) * 1.5, -40, 3.6,
                       (CX - 155, CY - 155, CX + 155, CY + 155), rng=rng, min_w=0.3, taper=3)
    # carved highlights on the lit rim of the ring and the lit faces of the teeth
    rim_pts = arc_pts(CX, CY, 124.0, math.radians(165), math.radians(282), 1.5)
    rim_hi = [ribbon(rim_pts, [0.6 + 1.3 * math.sin(math.pi * i / (len(rim_pts) - 1)) for i in range(len(rim_pts))],
                     taper=10)]
    rim2 = arc_pts(CX, CY, 104.0, math.radians(175), math.radians(270), 1.5)
    rim_hi.append(ribbon(rim2, [0.4 + 0.8 * math.sin(math.pi * i / (len(rim2) - 1)) for i in range(len(rim2))],
                         taper=8))
    tooth_hi = []
    for k in range(12):
        base = -math.pi / 2 + k * math.pi / 6
        mid = (math.cos(base), math.sin(base))
        lit = -(mid[0] * LX + mid[1] * LY)
        if lit > 0.05:
            a = base - 0.068
            p0 = (CX + 131 * math.cos(a), CY + 131 * math.sin(a))
            p1 = (CX + 148 * math.cos(a + 0.012), CY + 148 * math.sin(a + 0.012))
            tooth_hi.append(gouge(*p0, *p1, 0.6 + 0.9 * lit, entry=0.5))
            a2 = base + 0.03
            q0 = (CX + 149.3 * math.cos(base - 0.055), CY + 149.3 * math.sin(base - 0.055))
            q1 = (CX + 149.3 * math.cos(a2), CY + 149.3 * math.sin(a2))
            if lit > 0.45:
                tooth_hi.append(gouge(*q0, *q1, 0.5 + 0.5 * lit, entry=0.5))

    inner_disc = carved_circle(CX, CY, 99, rng, amp=0.5, nicks=2)
    bearing = []
    for ring_r, cnt in ((90.5, 64),):
        for i in range(cnt):
            a = 2 * math.pi * (i + rng.uniform(-0.1, 0.1)) / cnt
            p0 = (CX + ring_r * math.cos(a), CY + ring_r * math.sin(a))
            p1 = (CX + ring_r * math.cos(a + 0.05), CY + ring_r * math.sin(a + 0.05))
            bearing.append(gouge(*p0, *p1, rng.uniform(0.7, 1.1), entry=0.5))
    # shadow carving inside the disc: short concentric cuts on the lower right
    disc_cuts = []
    for i in range(40):
        a = rng.uniform(-0.3, 1.9)
        r = rng.uniform(80, 86)
        da = rng.uniform(0.06, 0.13)
        p0 = (CX + r * math.cos(a), CY + r * math.sin(a))
        p1 = (CX + r * math.cos(a + da), CY + r * math.sin(a + da))
        disc_cuts.append(gouge(*p0, *p1, rng.uniform(0.5, 0.9)))

    # --- chip
    pins = []
    for i in (-40, -20, 0, 20, 40):
        for sgn in (-1, 1):
            for vert in (True, False):
                a0, a1 = sgn * 56, sgn * (75 + rng.uniform(-1.2, 1.2))
                w0, w1 = 3.4, 2.6
                if vert:
                    p = [(CX + i + rng.uniform(-.3, .3), CY + a0), (CX + i + rng.uniform(-.3, .3), CY + a1)]
                else:
                    p = [(CX + a0, CY + i + rng.uniform(-.3, .3)), (CX + a1, CY + i + rng.uniform(-.3, .3))]
                pts = [(p[0][0] + (p[1][0] - p[0][0]) * t / 6, p[0][1] + (p[1][1] - p[0][1]) * t / 6) for t in range(7)]
                pins.append(ribbon(pts, [w0 + (w1 - w0) * t / 6 for t in range(7)], taper=1.4))
    frame = carved_poly([(CX - 55, CY - 55), (CX + 55, CY - 55), (CX + 55, CY + 55), (CX - 55, CY + 55)], rng, 0.45)
    die = carved_poly([(CX - 45, CY - 45), (CX + 45, CY - 45), (CX + 45, CY + 45), (CX - 45, CY + 45)], rng, 0.4)
    core = carved_poly([(CX - 20, CY - 20), (CX + 20, CY - 20), (CX + 20, CY + 20), (CX - 20, CY + 20)], rng, 0.35)

    def die_in(x, y):
        return (abs(x - CX) < 43.5 and abs(y - CY) < 43.5 and not (abs(x - CX) < 23 and abs(y - CY) < 23)
                and math.hypot(x - (CX - 34), y - (CY - 34)) > 7.5)

    def die_w(x, y):
        s = ((x - CX) * 0.7 + (y - CY) * 0.7) / 62
        return 0.95 - 0.45 * (s + 1) / 2                # cream lines thin out toward the shadow

    die_hatch = hatch(die_in, die_w, -25, 3.3, (CX - 45, CY - 45, CX + 45, CY + 45), rng=rng, taper=1.5)

    def core_in(x, y):
        return abs(x - CX) < 19 and abs(y - CY) < 19

    core_hatch = hatch(core_in, lambda x, y: 0.2 + 0.8 * max(0, ((x - CX) + (y - CY)) / 38 + 0.2),
                       45, 2.9, (CX - 20, CY - 20, CX + 20, CY + 20), rng=rng, min_w=0.3, taper=1.5)
    core_hi = [gouge(CX - 16, CY - 17, CX + 12, CY - 17, 1.1, entry=0.3),
               gouge(CX - 17, CY - 15, CX - 17, CY + 10, 1.0, entry=0.3)]
    pin1 = carved_circle(CX - 34, CY - 34, 4.2, rng, amp=0.3, k=20)

    # --- traces and vias
    trace_d = []
    for t in traces:
        pts = []
        for a, b in zip(t, t[1:]):
            k = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / 6))
            pts += [(a[0] + (b[0] - a[0]) * i / k, a[1] + (b[1] - a[1]) * i / k) for i in range(k)]
        pts.append(t[-1])
        trace_d.append(ribbon(pts, [2.15 + rng.uniform(-0.25, 0.25) for _ in pts], taper=0))
    via_svg = ""
    for vx, vy in vias:
        via_svg += (f'<path d="{carved_circle(vx, vy, 7.6, rng, 0.35, 24)}" fill="{TEAL}"/>'
                    f'<path d="{carved_circle(vx, vy, 4.4, rng, 0.3, 20)}" fill="{INK}"/>'
                    f'<path d="{carved_circle(vx, vy, 2.0, rng, 0.2, 12)}" fill="{PAPER}"/>')
    # small SMD parts riding the buses
    smd = ""
    for (x, y, vert) in ((700, 150, False), (522, 410, True), (720, 452, False)):
        w, h = (12, 6) if not vert else (6, 12)
        smd += (f'<path d="{carved_poly([(x - w / 2, y - h / 2), (x + w / 2, y - h / 2), (x + w / 2, y + h / 2), (x - w / 2, y + h / 2)], rng, 0.3, 3)}" fill="{PAPER}"/>')
        if vert:
            smd += f'<path d="{carved_poly([(x - 2, y - 3), (x + 2, y - 3), (x + 2, y + 3), (x - 2, y + 3)], rng, 0.2, 2)}" fill="{INK}"/>'
        else:
            smd += f'<path d="{carved_poly([(x - 3, y - 2), (x + 3, y - 2), (x + 3, y + 2), (x - 3, y + 2)], rng, 0.2, 2)}" fill="{INK}"/>'

    # stray ink beside the block: the uncut lino margin catching a little ink (kept right of
    # design x 470 so nothing lands left of screen x 536)
    strays = []
    for _ in range(14):
        y = rng.uniform(YA + 10, YB - 10)
        x = edge_x_at(edge, y) - rng.uniform(3, 7)
        if x < 470 or 50 < y < 95 or 505 < y < 550:
            continue
        strays.append(gouge(x, y, x + rng.uniform(-1, 1), y + rng.uniform(2, 6), rng.uniform(0.4, 0.8)))

    body = f"""
<clipPath id="c1-blk"><path d="{block_d}"/></clipPath>
<g id="art" filter="url(#ink)">{place(f"""
  <path d="{block_d}" fill="{INK}"/>
  <g clip-path="url(#c1-blk)">
    {group(halo + sweeps + edge_cuts, PAPER)}
    {group(trace_d, PAPER)}
    {via_svg}
    <path d="{gear_d}" fill="{TEAL}"/>
    {group(gear_hatch + gear_cross, INK)}
    {group(rim_hi + tooth_hi, PAPER)}
    <path d="{inner_disc}" fill="{INK}"/>
    {group(bearing + disc_cuts, PAPER)}
    {group(pins, PAPER)}
    <path d="{frame}" fill="{PAPER}"/>
    <path d="{die}" fill="{INK}"/>
    {group(die_hatch, PAPER)}
    <path d="{core}" fill="{TEAL}"/>
    {group(core_hatch, INK)}
    {group(core_hi, PAPER)}
    <path d="{pin1}" fill="{PAPER}"/>
  </g>
  {group(strays, INK)}""")}
</g>"""
    return svg_doc(body)


# ----------------------------------------------------------------------------- D

def art_d():
    rng = random.Random(202)
    NAVY, BRASS, PAPER = "#1b2a3a", "#a87b22", "#efe6d0"
    # design space: the planet's centre sits just below the screen bottom (screen y ~604), the sun
    # keeps its old screen height; rings, nodes and links move down with the planet (DY)
    DY = 52
    PX, PY, PR = 800, 640 + DY, 200                  # planet
    SX, SY = 560, 50                                 # sun
    block_d, edge = block_outline(rng, top_x=481, bot_x=467, ctrl_x=481, notches=12)
    RINGS = (250, 310, 380, 460)
    nodes = [(x, y + DY, r) for x, y, r in
             [(583, 515, 6), (609, 396, 8), (658, 288, 7), (746, 335, 5), (760, 182, 6), (512, 396, 6)]]
    links = [[(x, y + DY) for x, y in ln] for ln in
             [[(583, 515), (609, 396), (658, 288), (760, 182)], [(609, 396), (746, 335)], [(512, 396), (609, 396)]]]

    def in_block(x, y, m=4):
        return x > edge_x_at(edge, y) + m

    # --- stars
    stars, star_pos = [], []
    big = [(652, 62, 9), (532, -40, 7), (720, 200, 6), (514, 268, 5.5), (772, -12, 5), (700, -70, 4.5)]
    for x, y, s in big:
        stars += star(x, y, s, rng)
        for k in range(4):                           # short diagonal glints
            a = math.pi / 4 + k * math.pi / 2
            stars.append(gouge(x, y, x + s * 0.42 * math.cos(a), y + s * 0.42 * math.sin(a), 0.5, entry=0.2))
        star_pos.append((x, y))
    tries = 0
    while len(star_pos) < 92 and tries < 5000:
        tries += 1
        x, y = rng.uniform(476, 796), rng.uniform(YA + 6, 470)
        r = math.hypot(x - PX, y - PY)
        if not in_block(x, y, 8) or r < 262 or math.hypot(x - SX, y - SY) < 58:
            continue
        if any(math.hypot(x - a, y - b) < 15 for a, b in star_pos):
            continue
        if any(abs(r - R) < 5 for R in RINGS) or dist_polylines(x, y, links) < 7:
            continue
        star_pos.append((x, y))
        roll = rng.random()
        if roll < 0.18:
            stars += star(x, y, rng.uniform(2.6, 4.2), rng, w=0.55)
        else:
            rr = rng.uniform(0.55, 1.35)
            stars.append(carved_circle(x, y, rr, rng, amp=0.15, k=8))

    # --- sky gouges: carved arcs concentric with the planet, densest near the horizon
    sky = []
    r = PR + 16
    while r < 900:
        a = math.pi + 0.02
        density = 0.95 * math.exp(-(r - PR - 16) / 95.0)
        while a < 1.5 * math.pi:
            L = rng.uniform(8, 22) * (1 + (r - 216) / 400)
            da = L / r
            x0, y0 = PX + r * math.cos(a), PY + r * math.sin(a)
            x1, y1 = PX + r * math.cos(a + da), PY + r * math.sin(a + da)
            xm, ym = PX + r * math.cos(a + da / 2), PY + r * math.sin(a + da / 2)
            ok = (rng.random() < density and in_block(x0, y0, 6) and in_block(x1, y1, 6)
                  and all(abs(r - R) > 4.5 for R in RINGS)
                  and min(math.hypot(xm - nx, ym - ny) - nr for nx, ny, nr in nodes) > 6
                  and dist_polylines(xm, ym, links) > 4.5
                  and math.hypot(xm - SX, ym - SY) > 50
                  and all(math.hypot(xm - a2, ym - b2) > 6 for a2, b2 in star_pos[:5]))
            if ok:
                w = rng.uniform(0.65, 1.2) * (1.2 if r < 240 else 1.0)
                sky.append(gouge(x0, y0, x1, y1, w, entry=rng.uniform(0.3, 0.55)))
            a += da + rng.uniform(2.5, 9) / r
        r += rng.uniform(5.2, 6.6)

    # --- orbit rings: engraved lines whose width swells and thins
    rings = []
    for i, R in enumerate(RINGS):
        pts = arc_pts(PX, PY, R, math.pi, 1.5 * math.pi, 2.0)
        ph = rng.uniform(0, 6.28)
        ws = [1.75 + 0.55 * math.sin(k / 23 + ph) + 0.25 * math.sin(k / 7 + 2 * ph) for k in range(len(pts))]
        rings.append(ribbon(pts, ws))
    # finer companion lines just inside two of the rings
    for R in (306.5, 456.0):
        pts = arc_pts(PX, PY, R, math.pi, 1.5 * math.pi, 2.0)
        rings += dashed_gouges(pts, rng, dash=(6, 14), gap=(2, 4), w=(0.5, 0.7))

    # --- network links as rows of tiny cuts; nodes as brass beads with a carved highlight
    link_cuts = []
    for ln in links:
        pts = []
        for a, b in zip(ln, ln[1:]):
            k = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / 2))
            pts += [(a[0] + (b[0] - a[0]) * i / k, a[1] + (b[1] - a[1]) * i / k) for i in range(k)]
        pts.append(ln[-1])
        pts = [p for p in pts if min(math.hypot(p[0] - nx, p[1] - ny) - nr for nx, ny, nr in nodes) > 3]
        # split where we removed points under nodes
        seg = [pts[0]]
        for p, q in zip(pts, pts[1:]):
            if math.hypot(q[0] - p[0], q[1] - p[1]) > 3:
                if len(seg) > 1:
                    link_cuts += dashed_gouges(seg, rng, dash=(3.0, 4.4), gap=(3.0, 4.0), w=(1.1, 1.4))
                seg = [q]
            else:
                seg.append(q)
        if len(seg) > 1:
            link_cuts += dashed_gouges(seg, rng, dash=(3.0, 4.4), gap=(3.0, 4.0), w=(1.1, 1.4))
    node_svg = ""
    for x, y, rr in nodes:
        node_svg += (f'<path d="{carved_circle(x, y, rr + 2.2, rng, 0.3, 28)}" fill="{PAPER}"/>'
                     f'<path d="{carved_circle(x, y, rr, rng, 0.3, 28)}" fill="{BRASS}"/>')
        hi = arc_pts(x, y, rr * 0.55, math.radians(190), math.radians(265), 0.6)
        node_svg += f'<path d="{ribbon(hi, [0.9] * len(hi), taper=1.5)}" fill="{PAPER}"/>'
        node_svg += f'<path d="{carved_circle(x + rr * 0.15, y + rr * 0.15, max(1.0, rr * 0.22), rng, 0.1, 10)}" fill="{NAVY}"/>'

    # --- planet: cream disc with engraved latitude lines (limb-darkened), banded
    def p_in(x, y):
        return math.hypot(x - PX, y - PY) < PR - 3.5

    bands = [(-95, 9, 1.6), (-48, 14, 2.0), (-150, 7, 1.3)]

    def p_w(x, y):
        dx, dy = x - PX, y - PY
        rr = math.hypot(dx, dy) / PR
        w = 0.35 + 1.9 * rr ** 4
        # shade toward the lower right (away from the sun)
        w += 0.5 * max(0, (dx / PR + 0.2))
        lat = dy - 0.18 * dx                              # tilted bands
        for c, s, k in bands:
            w += k * math.exp(-((lat - c) / s) ** 2)
        return min(w, 3.4)

    def p_warp(x, y, t):
        dx = (x - PX) / PR
        return x, y + 16 * dx * dx

    planet_lines = hatch(p_in, p_w, 0, 4.0, (PX - PR, PY - PR - 20, PX, YB), rng=rng, step=1.5,
                         taper=6, warp=p_warp)
    # glints of reflected light carved on the lit limb
    limb = []
    for i in range(26):
        a = math.radians(rng.uniform(186, 266))
        rr = PR - rng.uniform(9, 16)
        da = rng.uniform(0.02, 0.05)
        limb.append(gouge(PX + rr * math.cos(a), PY + rr * math.sin(a),
                          PX + rr * math.cos(a + da), PY + rr * math.sin(a + da), rng.uniform(0.5, 0.9)))
    rim_pts = arc_pts(PX, PY, PR, math.pi - 0.1, 1.5 * math.pi + 0.1, 1.5)
    rim = ribbon(rim_pts, [4.6 + 1.1 * math.sin(k / 31) + rng.uniform(-0.2, 0.2) for k in range(len(rim_pts))])
    atmos = []
    for R, w in ((PR + 7.5, (0.9, 1.4)), (PR + 12.5, (0.6, 1.0))):
        atmos += dashed_gouges(arc_pts(PX, PY, R, math.pi - 0.1, 1.5 * math.pi + 0.1, 2), rng,
                               dash=(8, 22), gap=(2, 5), w=w)

    # --- sun: brass disc with engraved shading, a halo ring and carved rays
    sun = carved_circle(SX, SY, 26, rng, 0.4, 48)

    def s_in(x, y):
        return math.hypot(x - SX, y - SY) < 25

    def s_w(x, y):
        dx, dy = (x - SX) / 26, (y - SY) / 26
        return max(0.0, 0.2 + 1.3 * (dx * 0.62 + dy * 0.78))

    sun_hatch = hatch(s_in, s_w, 30, 2.8, (SX - 26, SY - 26, SX + 26, SY + 26), rng=rng, min_w=0.28, taper=2)
    sun_hi = [ribbon(arc_pts(SX, SY, 20, math.radians(195), math.radians(255), 0.8),
                     [1.2] * len(arc_pts(SX, SY, 20, math.radians(195), math.radians(255), 0.8)), taper=4)]
    halo_pts = arc_pts(SX, SY, 34, 0, 2 * math.pi, 1.5)
    halo = ribbon(halo_pts, [1.25 + 0.35 * math.sin(k / 9) for k in range(len(halo_pts))])
    rays = []
    for k in range(32):
        a = 2 * math.pi * k / 32 + rng.uniform(-0.02, 0.02)
        L = (14 if k % 2 == 0 else 8) * rng.uniform(0.85, 1.1)
        r0 = 39
        rays.append(gouge(SX + r0 * math.cos(a), SY + r0 * math.sin(a),
                          SX + (r0 + L) * math.cos(a), SY + (r0 + L) * math.sin(a),
                          1.15 if k % 2 == 0 else 0.8, entry=0.25))

    body = f"""
<clipPath id="d-blk"><path d="{block_d}"/></clipPath>
<g id="art" filter="url(#ink)">{place(f"""
  <path d="{block_d}" fill="{NAVY}"/>
  <g clip-path="url(#d-blk)">
    {group(sky + stars, PAPER)}
    {group(rings, BRASS)}
    {group(link_cuts, PAPER)}
    {node_svg}
    <path d="{carved_circle(PX, PY, PR + 1, rng, 0.5, 120)}" fill="{PAPER}"/>
    {group(planet_lines, NAVY)}
    {group(limb + atmos, PAPER)}
    <path d="{rim}" fill="{BRASS}"/>
    {group(rays, PAPER)}
    <path d="{halo}" fill="{BRASS}"/>
    <path d="{sun}" fill="{BRASS}"/>
    {group(sun_hatch, NAVY)}
    {group(sun_hi, PAPER)}
  </g>""")}
</g>"""
    return svg_doc(body)


# ----------------------------------------------------------------------------- E

def art_e():
    rng = random.Random(303)
    NAVY, BRASS, PAPER = "#1b2a3a", "#a87b22", "#efe6d0"
    CX, CY = 640, 300
    block_d, edge = block_outline(rng, top_x=481, bot_x=467, ctrl_x=481, notches=12)

    def in_block(x, y, m=4):
        return x > edge_x_at(edge, y) + m

    # --- woodblock rays: wedges of fine radial cuts fanning from the core
    wedges = [(-62, -57), (-37, -31), (-17, -10), (20, 26), (50, 57), (103, 109), (152, 160), (198, 205),
              (240, 246), (285, 292)]
    rays = []
    for a0, a1 in wedges:
        cnt = 15
        for i in range(cnt):
            a = math.radians(a0 + (a1 - a0) * (i + 0.5) / cnt + rng.uniform(-0.3, 0.3))
            r0, r1 = 64 + rng.uniform(0, 20), 600
            pts = []
            rr = r0
            while rr < r1:
                x, y = CX + rr * math.cos(a), CY + rr * math.sin(a)
                if not (in_block(x, y, 6) and YA - 2 < y < YB + 2 and x < 803):
                    break
                pts.append((x, y))
                rr += 3
            if len(pts) > 3:
                ws = [0.12 + 0.36 * min(1, k / 70) for k in range(len(pts))]
                rays.append(ribbon(pts, [w * rng.uniform(0.9, 1.1) for w in ws], taper=8))

    # --- orbits
    ORB = [(-28, BRASS), (28, BRASS)]
    RX, RY = 150, 58
    orbit_svg = ""
    for rot, col in ORB:
        pts = [ellipse_pt(CX, CY, RX, RY, rot, 2 * math.pi * k / 360) for k in range(361)]
        ph = rng.uniform(0, 6.28)
        ws = [5.0 + 1.0 * math.sin(2 * math.pi * k / 360 * 2 + ph) for k in range(361)]
        orbit_svg += f'<path d="{ribbon(pts, ws)}" fill="{col}"/>'
        # an engraved line running inside the brass band, broken where the band thins
        inner = [ellipse_pt(CX, CY, RX, RY, rot, 2 * math.pi * k / 360) for k in range(361)]
        cut = []
        for k in range(361):
            if ws[k] > 5.5:
                cut.append(inner[k])
            elif len(cut) > 4:
                orbit_svg += f'<path d="{ribbon(cut, [0.6] * len(cut), taper=6)}" fill="{NAVY}"/>'
                cut = []
            else:
                cut = []
        if len(cut) > 4:
            orbit_svg += f'<path d="{ribbon(cut, [0.6] * len(cut), taper=6)}" fill="{NAVY}"/>'
    vpts = [ellipse_pt(CX, CY, RX, RY, 90, 2 * math.pi * k / 360) for k in range(361)]
    v_orbit = dashed_gouges(vpts, rng, dash=(5, 7), gap=(4, 5), w=(1.2, 1.6))

    node_pos = [(771, 230, 7), (509, 370, 7), (530, 215, 6), (750, 385, 6), (640, 150, 5)]
    node_svg = ""
    for x, y, rr in node_pos:
        node_svg += (f'<path d="{carved_circle(x, y, rr + 2.4, rng, 0.3, 28)}" fill="{BRASS}"/>'
                     f'<path d="{carved_circle(x, y, rr, rng, 0.3, 28)}" fill="{PAPER}"/>')
        node_svg += f'<path d="{carved_circle(x + 1.2, y + 1.2, rr * 0.45, rng, 0.15, 14)}" fill="{NAVY}"/>'
        hi = arc_pts(x, y, rr * 0.45 + 1.4, math.radians(80), math.radians(170), 0.6)
        node_svg += f'<path d="{ribbon(hi, [0.7] * len(hi), taper=1)}" fill="{BRASS}"/>'

    # --- traces off the right edge, as in C1
    traces = [
        [(560, 8), (590, -22), (806, -22)],
        [(590, 18), (612, -4), (806, -4)],
        [(618, 26), (632, 12), (806, 12)],
        [(560, 592), (590, 622), (806, 622)],
        [(590, 582), (612, 604), (806, 604)],
        [(618, 574), (632, 588), (806, 588)],
    ]
    trace_d = []
    for t in traces:
        pts = []
        for a, b in zip(t, t[1:]):
            k = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / 6))
            pts += [(a[0] + (b[0] - a[0]) * i / k, a[1] + (b[1] - a[1]) * i / k) for i in range(k)]
        pts.append(t[-1])
        trace_d.append(ribbon(pts, [2.1 + rng.uniform(-0.25, 0.25) for _ in pts]))
    via_svg = ""
    for t in traces:
        vx, vy = t[0]
        via_svg += (f'<path d="{carved_circle(vx, vy, 6.6, rng, 0.3, 24)}" fill="{PAPER}"/>'
                    f'<path d="{carved_circle(vx, vy, 5.0, rng, 0.3, 24)}" fill="{BRASS}"/>'
                    f'<path d="{carved_circle(vx, vy, 1.7, rng, 0.15, 12)}" fill="{NAVY}"/>')

    # --- background gouges between the rays, flowing round the core
    ray_lines = []
    for a0, a1 in wedges:
        for a in (a0, (a0 + a1) / 2, a1):
            ar = math.radians(a)
            ray_lines.append([(CX + 60 * math.cos(ar), CY + 60 * math.sin(ar)),
                              (CX + 600 * math.cos(ar), CY + 600 * math.sin(ar))])

    def ang_in_wedge(x, y):
        a = math.degrees(math.atan2(y - CY, x - CX)) % 360
        for a0, a1 in wedges:
            lo, hi = (a0 - 3) % 360, (a1 + 3) % 360
            if (lo <= a <= hi) if lo <= hi else (a >= lo or a <= hi):
                return True
        return False

    def on_orbit(x, y, pad):
        for rot in (-28, 28, 90):
            r = math.radians(-rot)
            dx, dy = x - CX, y - CY
            u = dx * math.cos(r) - dy * math.sin(r)
            v = dx * math.sin(r) + dy * math.cos(r)
            q = math.hypot(u / RX, v / RY)
            if abs(q - 1) * min(RX, RY) * 1.6 < pad:
                return True
        return False

    def bg_ok(x, y):
        r = math.hypot(x - CX, y - CY)
        return (in_block(x, y, 8) and YA - 1 < y < YB + 1 and x < 801 and r > 70 and not ang_in_wedge(x, y)
                and not on_orbit(x, y, 7) and dist_polylines(x, y, traces) > 6
                and min(math.hypot(x - a, y - b) - rr for a, b, rr in node_pos) > 7
                and min(math.hypot(x - t[0][0], y - t[0][1]) for t in traces) > 11
                and not (abs(x - CX) < 62 and abs(y - CY) < 62))

    def seed():
        return rng.uniform(470, 800), rng.uniform(YA, YB)

    def tang(x, y):
        return math.atan2(y - CY, x - CX) + math.pi / 2 + rng.uniform(-0.2, 0.2)

    bg = gouge_sweeps(rng, 100, seed, tang, bg_ok, per=(1, 3), length=(14, 30), width=(1.2, 2.0),
                      gap=(5.5, 8.0))
    # a carved ring cleared right around the chip (the "glow" of the core)
    core_ring = []
    for i in range(90):
        a = 2 * math.pi * i / 90
        r = 66 + rng.uniform(-1, 1)
        x0, y0 = CX + r * math.cos(a), CY + r * math.sin(a)
        x1, y1 = CX + r * math.cos(a + 0.05), CY + r * math.sin(a + 0.05)
        if not on_orbit(x0, y0, 5):
            core_ring.append(gouge(x0, y0, x1, y1, rng.uniform(0.9, 1.3), entry=0.45))

    # --- chip
    pins = []
    for i in (-24, -8, 8, 24):
        for sgn in (-1, 1):
            for vert in (True, False):
                a0, a1 = sgn * 39, sgn * (52 + rng.uniform(-1, 1))
                if vert:
                    p = [(CX + i, CY + a0), (CX + i + rng.uniform(-.3, .3), CY + a1)]
                else:
                    p = [(CX + a0, CY + i), (CX + a1, CY + i + rng.uniform(-.3, .3))]
                pts = [(p[0][0] + (p[1][0] - p[0][0]) * t / 5, p[0][1] + (p[1][1] - p[0][1]) * t / 5) for t in range(6)]
                pins.append(ribbon(pts, [3.0 - 0.5 * t / 5 for t in range(6)], taper=1.2))
    frame = carved_poly([(CX - 38, CY - 38), (CX + 38, CY - 38), (CX + 38, CY + 38), (CX - 38, CY + 38)], rng, 0.4)
    die = carved_poly([(CX - 31, CY - 31), (CX + 31, CY - 31), (CX + 31, CY + 31), (CX - 31, CY + 31)], rng, 0.35)
    core = carved_poly([(CX - 13, CY - 13), (CX + 13, CY - 13), (CX + 13, CY + 13), (CX - 13, CY + 13)], rng, 0.3)

    def die_in(x, y):
        return abs(x - CX) < 29.5 and abs(y - CY) < 29.5 and not (abs(x - CX) < 16 and abs(y - CY) < 16)

    die_hatch = hatch(die_in, lambda x, y: 0.9 - 0.4 * (((x - CX) + (y - CY)) / 60 + 1) / 2, -25, 3.2,
                      (CX - 31, CY - 31, CX + 31, CY + 31), rng=rng, taper=1.5)
    core_hatch = hatch(lambda x, y: abs(x - CX) < 12 and abs(y - CY) < 12,
                       lambda x, y: 0.15 + 0.85 * max(0, ((x - CX) + (y - CY)) / 24 + 0.2), 45, 2.7,
                       (CX - 13, CY - 13, CX + 13, CY + 13), rng=rng, min_w=0.3, taper=1.2)
    pin1 = carved_circle(CX - 23, CY - 23, 3.0, rng, 0.2, 14)

    body = f"""
<clipPath id="e-blk"><path d="{block_d}"/></clipPath>
<g id="art" filter="url(#ink)">{place(f"""
  <path d="{block_d}" fill="{NAVY}"/>
  <g clip-path="url(#e-blk)">
    {group(rays, PAPER)}
    {group(bg + core_ring, PAPER)}
    {group(trace_d, PAPER)}
    {via_svg}
    {group(v_orbit, PAPER)}
    {orbit_svg}
    {node_svg}
    {group(pins, PAPER)}
    <path d="{frame}" fill="{PAPER}"/>
    <path d="{die}" fill="{NAVY}"/>
    {group(die_hatch, PAPER)}
    <path d="{core}" fill="{BRASS}"/>
    {group(core_hatch, NAVY)}
    <path d="{pin1}" fill="{PAPER}"/>
  </g>""")}
</g>"""
    return svg_doc(body)


def main():
    SRC.mkdir(exist_ok=True)
    (SRC / "common.svg").write_text(common_svg())
    (SRC / "art_c1.svg").write_text(art_c1())
    (SRC / "art_d.svg").write_text(art_d())
    (SRC / "art_e.svg").write_text(art_e())
    for f in ("common.svg", "art_c1.svg", "art_d.svg", "art_e.svg"):
        print(f, (SRC / f).stat().st_size, "bytes")


if __name__ == "__main__":
    main()
