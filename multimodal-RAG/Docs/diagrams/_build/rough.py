"""Hand-drawn drawing primitives for the multimodal RAG architecture diagram."""

from __future__ import annotations

import html
import math
import random

# ---------- palette (matches the reference whiteboard diagram) ----------
INK = "#151515"
INK2 = "#111111"
MUTED = "#6b7280"
SOFT = "#8a94a6"
GREEN_D = "#2b8a3e"
CYAN_D = "#0b7285"
VIOLET_D = "#5f3dc4"
ORANGE_D = "#c2410c"
BLUE_D = "#1864ab"

PASTEL = {
    "yellow": ("#ffec99", "#f4d35e", "#8a6d00"),
    "green": ("#b2f2bb", "#8ce99a", "#2b8a3e"),
    "violet": ("#d0bfff", "#b197fc", "#5f3dc4"),
    "orange": ("#ffd8a8", "#ffc078", "#c2410c"),
    "blue": ("#a5d8ff", "#74c0fc", "#1864ab"),
    "cyan": ("#c5f6fa", "#66d9e8", "#0b7285"),
}


def esc(s: str) -> str:
    return html.escape(s, quote=True)


def _smooth_closed(pts):
    n = len(pts)
    d = [f"M {pts[0][0]:.1f} {pts[0][1]:.1f}"]
    for i in range(n):
        p0 = pts[(i - 1) % n]
        p1 = pts[i]
        p2 = pts[(i + 1) % n]
        p3 = pts[(i + 2) % n]
        c1 = (p1[0] + (p2[0] - p0[0]) / 6.0, p1[1] + (p2[1] - p0[1]) / 6.0)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6.0, p2[1] - (p3[1] - p1[1]) / 6.0)
        d.append(f"C {c1[0]:.1f} {c1[1]:.1f} {c2[0]:.1f} {c2[1]:.1f} {p2[0]:.1f} {p2[1]:.1f}")
    return " ".join(d) + " Z"


def _smooth_open(pts):
    n = len(pts)
    d = [f"M {pts[0][0]:.1f} {pts[0][1]:.1f}"]
    for i in range(n - 1):
        p0 = pts[max(i - 1, 0)]
        p1 = pts[i]
        p2 = pts[i + 1]
        p3 = pts[min(i + 2, n - 1)]
        c1 = (p1[0] + (p2[0] - p0[0]) / 6.0, p1[1] + (p2[1] - p0[1]) / 6.0)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6.0, p2[1] - (p3[1] - p1[1]) / 6.0)
        d.append(f"C {c1[0]:.1f} {c1[1]:.1f} {c2[0]:.1f} {c2[1]:.1f} {p2[0]:.1f} {p2[1]:.1f}")
    return " ".join(d)


def rr_path(x, y, w, h, r=16, amp=1.25, step=70, seed=1):
    """Wobbly rounded rectangle, closed smooth path."""
    R = random.Random(seed)
    r = min(r, w / 2, h / 2)
    pts = []

    def edge(p0, p1, nx, ny):
        length = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        n = max(2, int(round(length / step)))
        for i in range(1, n):
            t = i / n
            j = R.uniform(-amp, amp)
            pts.append((p0[0] + (p1[0] - p0[0]) * t + nx * j, p0[1] + (p1[1] - p0[1]) * t + ny * j))

    def corner(cx, cy, rad, a0, a1):
        n = 3
        for i in range(n + 1):
            a = math.radians(a0 + (a1 - a0) * i / n)
            rr = rad + R.uniform(-amp * 0.8, amp * 0.8)
            pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))

    corner(x + r, y + r, r, 180, 270)
    edge((x + r, y), (x + w - r, y), 0, 1)
    corner(x + w - r, y + r, r, 270, 360)
    edge((x + w, y + r), (x + w, y + h - r), 1, 0)
    corner(x + w - r, y + h - r, r, 0, 90)
    edge((x + w - r, y + h), (x + r, y + h), 0, 1)
    corner(x + r, y + h - r, r, 90, 180)
    edge((x, y + h - r), (x, y + r), 1, 0)
    return _smooth_closed(pts)


def ell_path(cx, cy, rx, ry=None, amp=1.0, n=16, seed=1):
    ry = rx if ry is None else ry
    R = random.Random(seed)
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        j = R.uniform(-amp, amp)
        pts.append((cx + (rx + j) * math.cos(a), cy + (ry + j) * math.sin(a)))
    return _smooth_closed(pts)


def arrow(x1, y1, x2, y2, sw=2.5, color=INK, head=True, seed=1, curve=1.2,
          head_len=11, head_ang=26, tail=False):
    R = random.Random(seed)
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy) or 1
    nx, ny = -dy / L, dx / L
    off = R.uniform(-curve, curve)
    mx, my = (x1 + x2) / 2 + nx * off, (y1 + y2) / 2 + ny * off
    d = [f"M {x1:.1f} {y1:.1f} Q {mx:.1f} {my:.1f} {x2:.1f} {y2:.1f}"]
    base = math.atan2(dy, dx)
    if head:
        for s in (-1, 1):
            a = base + math.pi + s * math.radians(head_ang)
            hx = x2 + head_len * math.cos(a)
            hy = y2 + head_len * math.sin(a)
            d.append(f"M {x2:.1f} {y2:.1f} L {hx:.1f} {hy:.1f}")
    if tail:
        for s in (-1, 1):
            a = base + s * math.radians(head_ang)
            hx = x1 + head_len * math.cos(a)
            hy = y1 + head_len * math.sin(a)
            d.append(f"M {x1:.1f} {y1:.1f} L {hx:.1f} {hy:.1f}")
    return (f'<path d="{" ".join(d)}" fill="none" stroke="{color}" stroke-width="{sw}" '
            f'stroke-linecap="round" stroke-linejoin="round"/>')


def sparkle(cx, cy, r, color, sw=1.5):
    k = 0.2 * r
    d = (f"M {cx:.1f} {cy - r:.1f} "
         f"C {cx + k:.1f} {cy - 2 * k:.1f} {cx + 2 * k:.1f} {cy - k:.1f} {cx + r:.1f} {cy:.1f} "
         f"C {cx + 2 * k:.1f} {cy + k:.1f} {cx + k:.1f} {cy + 2 * k:.1f} {cx:.1f} {cy + r:.1f} "
         f"C {cx - k:.1f} {cy + 2 * k:.1f} {cx - 2 * k:.1f} {cy + k:.1f} {cx - r:.1f} {cy:.1f} "
         f"C {cx - 2 * k:.1f} {cy - k:.1f} {cx - k:.1f} {cy - 2 * k:.1f} {cx:.1f} {cy - r:.1f} Z")
    return f'<path d="{d}" fill="{color}" stroke="{INK}" stroke-width="{sw}" stroke-linejoin="round"/>'


def underline(x1, y1, x2, y2, color="#4dabf7", sw=8, seed=3):
    """Marker underline: one slightly wavy stroke."""
    R = random.Random(seed)
    n = 4
    pts = []
    for i in range(n + 1):
        t = i / n
        pts.append((x1 + (x2 - x1) * t, y1 + (y2 - y1) * t + R.uniform(-1.6, 1.6)))
    d = _smooth_open(pts)
    return (f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}" '
            f'stroke-linecap="round" opacity="0.86"/>')


def text(x, y, s, size=15, fill=INK2, anchor="start", cls=None, extra=""):
    sw = max(0.2, round(size * 0.018, 2))
    cls_attr = f' class="{cls}"' if cls else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" '
            f'text-anchor="{anchor}" stroke="{fill}" stroke-width="{sw}" paint-order="stroke" '
            f'stroke-linejoin="round"{cls_attr} {extra}>{esc(s)}</text>')


def rich_text(x, y, spans, anchor="start"):
    """spans: list of dicts {t, size, fill, dx}"""
    out = [f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}">']
    for sp in spans:
        size = sp.get("size", 16)
        fill = sp.get("fill", INK2)
        sw = max(0.2, round(size * 0.018, 2))
        dx = sp.get("dx", 0)
        ls = sp.get("ls")
        attrs = f'font-size="{size}" fill="{fill}" stroke="{fill}" stroke-width="{sw}" paint-order="stroke" stroke-linejoin="round"'
        if dx:
            attrs += f' dx="{dx}"'
        if ls:
            attrs += f' letter-spacing="{ls}"'
        out.append(f'<tspan {attrs}>{esc(sp["t"])}</tspan>')
    out.append("</text>")
    return "".join(out)


# ---------- hand-drawn icons (local coordinates, centre 0,0) ----------

BUBBLE = ("M -17 -9 Q -17 -15 -10 -15 H 10 Q 17 -15 17 -9 V 2 Q 17 8 10 8 H 2 "
          "L -6 16 L -6 8 H -10 Q -17 8 -17 2 Z")

ICONS = {
    "upload": (
        '<path d="M -15 6 V 13 H 15 V 6"/>'
        '<path d="M 0 10 V -13"/>'
        '<path d="M -8 -5 L 0 -13 L 8 -5"/>'
    ),
    "extract": (
        '<path d="M -10 -15 H 4 L 11 -8 V 15 H -10 Z"/>'
        '<path d="M 4 -15 V -8 H 11"/>'
        '<path d="M -5 -2 H 6 M -5 3 H 6 M -5 8 H 2"/>'
    ),
    "normalise": (
        '<rect x="-15" y="-11" width="30" height="22" rx="2"/>'
        '<path d="M -15 -4 H 15 M -2 -4 V 11 M 8 -4 V 11"/>'
    ),
    "caption": (
        f'<path d="{BUBBLE}" fill="#ffffff"/>'
        '<circle cx="-7" cy="-3" r="1.7" fill="#151515" stroke="none"/>'
        '<circle cx="0" cy="-3" r="1.7" fill="#151515" stroke="none"/>'
        '<circle cx="7" cy="-3" r="1.7" fill="#151515" stroke="none"/>'
    ),
    "embed": (
        '<path d="M -11 -7 L 2 -11 L 11 -1 L 8 10 L -4 7 Z" stroke-width="1.6"/>'
        '<circle cx="-11" cy="-7" r="2.8" fill="#151515" stroke="none"/>'
        '<circle cx="2" cy="-11" r="2.8" fill="#151515" stroke="none"/>'
        '<circle cx="11" cy="-1" r="2.8" fill="#151515" stroke="none"/>'
        '<circle cx="-4" cy="7" r="2.8" fill="#151515" stroke="none"/>'
        '<circle cx="8" cy="10" r="2.8" fill="#151515" stroke="none"/>'
    ),
    "upsert": (
        '<ellipse cx="0" cy="-10" rx="12" ry="4.6"/>'
        '<path d="M -12 -10 V 9 Q 0 15 12 9 V -10"/>'
        '<path d="M -12 -1 Q 0 5 12 -1"/>'
        '<path d="M 0 -16 V -25 M -5 -21 L 0 -26 L 5 -21" stroke-width="2.4"/>'
    ),
    "question": (
        f'<path d="{BUBBLE}" fill="#ffffff"/>'
        '<path d="M -6 -5 Q -6 -11 0 -11 Q 6 -11 6 -6 Q 6 -1 0 0 V 1" stroke-width="2.4"/>'
        '<circle cx="0" cy="6" r="1.8" fill="#151515" stroke="none"/>'
    ),
    "search": (
        '<circle cx="-4" cy="-4" r="11"/>'
        '<path d="M 4.5 4.5 L 15 15" stroke-width="2.6"/>'
    ),
    "select": (
        '<path d="M -15 -12 H 15 L 4 1 V 13 L -4 10 V 1 Z"/>'
    ),
    "route": (
        '<path d="M 0 15 V 2"/>'
        '<path d="M 0 2 C -1 -5 -7 -8 -13 -12"/>'
        '<path d="M -17 -6 L -13 -12 L -7 -10"/>'
        '<path d="M 0 2 C 1 -5 7 -8 13 -12"/>'
        '<path d="M 17 -6 L 13 -12 L 7 -10"/>'
        '<circle cx="0" cy="15" r="2.6" fill="#151515" stroke="none"/>'
    ),
    "answer": (
        '<path d="M 0 -16 C 2 -5 5 -2 16 0 C 5 2 2 5 0 16 C -2 5 -5 2 -16 0 C -5 -2 -2 -5 0 -16 Z" fill="#ffffff"/>'
    ),
    "pie": (
        '<circle cx="0" cy="0" r="13"/>'
        '<path d="M 0 0 V -13 M 0 0 L 10 8"/>'
    ),
    "table": (
        '<rect x="-13" y="-10" width="26" height="20" rx="2"/>'
        '<path d="M -13 -4 H 13 M -2 -4 V 10 M 7 -4 V 10"/>'
    ),
    "people": (
        '<circle cx="-6" cy="-6" r="5"/>'
        '<path d="M -15 10 Q -15 2 -6 2 Q 3 2 3 10"/>'
        '<circle cx="8" cy="-4" r="4"/>'
        '<path d="M 5 10 Q 6 4 12 4 Q 17 4 17 10"/>'
    ),
    "missing": (
        '<circle cx="0" cy="0" r="14"/>'
        '<path d="M -5 -4 Q -5 -10 0 -10 Q 5 -10 5 -5 Q 5 -1 0 0 V 1" stroke-width="2.4"/>'
        '<circle cx="0" cy="6" r="1.9" fill="#151515" stroke="none"/>'
    ),
}
