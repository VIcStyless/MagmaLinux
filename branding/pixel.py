"""Magma Linux pixel-art logo: an original 16x16 block of magma.

The crack pattern is procedural (a seeded Voronoi tiling on a 16x16 torus so
the block also tiles seamlessly), shaded with Magma's own 7-colour palette.
`frame` animates the lava: a slow pulse that travels along the cracks.
"""
import math
import random

N = 16
PALETTE = {
    "deep": (26, 8, 5),
    "rock_dark": (52, 17, 10),
    "rock": (82, 27, 13),
    "rock_hot": (128, 40, 14),
    "lava": (232, 84, 8),
    "lava_hot": (255, 150, 28),
    "core": (255, 226, 120),
}
SEED = 42
FRAMES = 12


def _seeds():
    rnd = random.Random(SEED)
    pts = []
    # 7 cells, jittered so the plates look irregular
    for i in range(5):
        pts.append((rnd.uniform(0, N), rnd.uniform(0, N)))
    return pts


def _torus_d(ax, ay, bx, by):
    dx = abs(ax - bx)
    dy = abs(ay - by)
    dx = min(dx, N - dx)
    dy = min(dy, N - dy)
    return math.hypot(dx, dy)


def grid(frame=0, frames=FRAMES):
    """Return a 16x16 list of RGB tuples for one animation frame."""
    pts = _seeds()
    rnd = random.Random(SEED + 1)
    speck = {(rnd.randrange(N), rnd.randrange(N)) for _ in range(6)}
    t = 2 * math.pi * frame / frames
    out = []
    for y in range(N):
        row = []
        for x in range(N):
            cx, cy = x + 0.5, y + 0.5
            ds = sorted(_torus_d(cx, cy, px, py) for px, py in pts)
            edge = ds[1] - ds[0]          # 0 on a crack
            # lava pulse moving diagonally along the cracks
            pulse = 0.5 + 0.5 * math.sin(t - (x + y) * 0.55)
            if edge < 0.42:
                c = "core" if pulse > 0.85 else "lava_hot" if pulse > 0.4 else "lava"
            elif edge < 0.9:
                c = "lava" if pulse > 0.75 else "rock_hot"
            elif edge < 1.7:
                c = "rock_hot" if (x * 7 + y * 3) % 6 == 0 else "rock"
            else:
                c = "rock_dark" if (x + 2 * y) % 4 else "deep"
                if (x, y) in speck:
                    c = "lava" if pulse > 0.5 else "rock_hot"
            row.append(PALETTE[c])
        out.append(row)
    return out


def hexc(rgb):
    return "#%02x%02x%02x" % rgb


def svg_body(frame=0, x0=64, y0=64, size=384):
    """SVG rects for the block, fitted into the square (x0, y0, size)."""
    px = size / N
    g = grid(frame)
    rects = []
    for y in range(N):
        x = 0
        while x < N:  # merge horizontal runs of one colour
            c = g[y][x]
            run = 1
            while x + run < N and g[y][x + run] == c:
                run += 1
            rects.append(f'<rect x="{x0 + x * px:.2f}" y="{y0 + y * px:.2f}" width="{run * px + 0.3:.2f}" '
                         f'height="{px + 0.3:.2f}" fill="{hexc(c)}"/>')
            x += run
    edge = (f'<rect x="{x0}" y="{y0}" width="{size}" height="{size}" fill="none" '
            f'stroke="#0d0503" stroke-width="{px * 0.5:.1f}"/>')
    return f'<g shape-rendering="crispEdges">{"".join(rects)}</g>{edge}'


def logo_svg(glow=True, frame=0):
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512">']
    if glow:
        parts.append('<defs><filter id="glow" x="-40%" y="-40%" width="180%" height="180%">'
                     '<feGaussianBlur stdDeviation="26"/></filter></defs>'
                     '<rect x="72" y="72" width="368" height="368" fill="#ff5a00" opacity="0.55" filter="url(#glow)"/>')
    parts.append(svg_body(frame))
    parts.append("</svg>")
    return "\n".join(parts)


def image(frame=0, scale=32, glow=False):
    """PIL image of the block (nearest-neighbour scaling keeps it crisp)."""
    from PIL import Image
    g = grid(frame)
    im = Image.new("RGB", (N, N))
    for y in range(N):
        for x in range(N):
            im.putpixel((x, y), g[y][x])
    return im.resize((N * scale, N * scale), Image.NEAREST)


def ansi(frame=0):
    """fastfetch logo: 16 columns x 8 rows of half blocks (▀ = fg top, bg bottom)."""
    g = grid(frame)
    lines = []
    for y in range(0, N, 2):
        s = ""
        for x in range(N):
            t, b = g[y][x], g[y + 1][x]
            s += f"\x1b[38;2;{t[0]};{t[1]};{t[2]}m\x1b[48;2;{b[0]};{b[1]};{b[2]}m▀"
        lines.append(s + "\x1b[0m")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- app icons
# 16x16 maps: '.' = transparent, 'b' = basalt, 'd' = dark edge, 'l' = lava,
# 'h' = hot lava, 'c' = core, 'w' = light text
ICON_COLOURS = {"b": (36, 22, 18), "d": (14, 8, 6), "l": (232, 84, 8), "h": (255, 150, 28),
                "c": (255, 226, 120), "w": (240, 230, 224)}
ICONS = {
    "magma-terminal": [
        "................",
        ".dddddddddddddd.",
        "dbbbbbbbbbbbbbbd",
        "dbllbhhbccbbbbbd",
        "dbbbbbbbbbbbbbbd",
        "dbbbbbbbbbbbbbbd",
        "dbbhbbbbbbbbbbbd",
        "dbbbhbbbbbbbbbbd",
        "dbbbbhbbbbbbbbbd",
        "dbbbhbbbbbbbbbbd",
        "dbbhbbbbllllbbbd",
        "dbbbbbbbbbbbbbbd",
        "dbbbbbbbbbbbbbbd",
        "dbbbbbbbbbbbbbbd",
        ".dddddddddddddd.",
        "................",
    ],
    "magma-store": [
        "................",
        ".....dddddd.....",
        "....dhhhhhhd....",
        "...dh.....hd....",
        "...dh......hd...",
        ".dddddddddddddd.",
        ".dllllllllllllld",
        ".dlhhhhhhhhhhhld",
        ".dlhcccccccchhld",
        ".dlhcbbbbbbchhld",
        ".dlhcbwbbwbchhld",
        ".dlhcbbwwbbchhld",
        ".dlhccccccccchld",
        ".dlllllllllllld.",
        "..dddddddddddd..",
        "................",
    ],
    "magma-desktop": [
        "................",
        "dddddddddddddddd",
        "dhhhhhhhhhhhhhhd",
        "dbbbbbbbbbbbbbbd",
        "dbllbbbbbbbbbbbd",
        "dbllbbbbbbbbbbbd",
        "dbbbbbbbbbbbbbbd",
        "dbllbbbbbbbbbbbd",
        "dbllbbbbbbbbbbbd",
        "dbbbbbbbbbbbbbbd",
        "dbbbbbbbbbbbbbbd",
        "dbbbbllllllbbbbd",
        "dbbbblhcchlbbbbd",
        "dbbbbllllllbbbbd",
        "dddddddddddddddd",
        "................",
    ],
}


def icon_svg(name):
    rows = ICONS[name]
    px = 32
    rects = []
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch == ".":
                continue
            r, g, b = ICON_COLOURS[ch]
            rects.append(f'<rect x="{x * px}" y="{y * px}" width="{px + 0.5}" height="{px + 0.5}" fill="#{r:02x}{g:02x}{b:02x}"/>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512">'
            f'<g shape-rendering="crispEdges">{"".join(rects)}</g></svg>')
