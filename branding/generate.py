#!/usr/bin/env python3
"""Generate every Magma Linux brand asset (SVG sources + PNG renders).

The logo is an isometric block of magma: dark basalt plates separated by
glowing lava cracks. Everything is procedural (seeded) so the output is
reproducible:  python3 branding/generate.py
Requires: rsvg-convert (librsvg) for PNG output.
"""
import math
import random
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "generated"

# ---------------------------------------------------------------- geometry

def clip(poly, a, b, c):
    """Keep the part of polygon where a*x + b*y <= c (Sutherland-Hodgman)."""
    out = []
    n = len(poly)
    for i in range(n):
        p, q = poly[i], poly[(i + 1) % n]
        fp = a * p[0] + b * p[1] - c
        fq = a * q[0] + b * q[1] - c
        if fp <= 0:
            out.append(p)
        if (fp < 0) != (fq < 0) and fp != fq:
            t = fp / (fp - fq)
            out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
    return out


def voronoi(points, size):
    cells = []
    for i, (px, py) in enumerate(points):
        poly = [(0, 0), (size, 0), (size, size), (0, size)]
        for j, (qx, qy) in enumerate(points):
            if i == j:
                continue
            a, b = qx - px, qy - py
            c = (qx * qx + qy * qy - px * px - py * py) / 2
            poly = clip(poly, a, b, c)
            if not poly:
                break
        if len(poly) >= 3:
            cells.append(poly)
    return cells


def centroid(poly):
    x = sum(p[0] for p in poly) / len(poly)
    y = sum(p[1] for p in poly) / len(poly)
    return x, y


def shrink(poly, gap):
    """Pull every vertex toward the centroid by `gap` units."""
    cx, cy = centroid(poly)
    out = []
    for x, y in poly:
        dx, dy = x - cx, y - cy
        d = math.hypot(dx, dy) or 1
        k = max(d - gap, d * 0.35) / d
        out.append((cx + dx * k, cy + dy * k))
    return out


def jitter_grid(n, size, seed, margin=0.0):
    rnd = random.Random(seed)
    step = size / n
    pts = []
    for i in range(n):
        for j in range(n):
            pts.append(((i + 0.5 + rnd.uniform(-0.38, 0.38)) * step,
                        (j + 0.5 + rnd.uniform(-0.38, 0.38)) * step))
    return pts


def path(poly):
    return "M" + " L".join(f"{x:.2f},{y:.2f}" for x, y in poly) + " Z"

# ---------------------------------------------------------------- logo

P = 200  # pattern square size

FACES = {
    # name: (matrix mapping the PxP square onto the face, lava gradient, rock, edge)
    "top":   ("matrix(0.865,-0.5,0.865,0.5,83,156)", ("#fff1a8", "#ffb020", "#ff6a00"), "#4a2418", "#ff9a3c"),
    "left":  ("matrix(0.865,0.5,0,1,83,156)",        ("#ffb52e", "#ff6a00", "#c93000"), "#33170f", "#ff7a1a"),
    "right": ("matrix(0.865,-0.5,0,1,256,256)",      ("#ff8a1f", "#e04400", "#8f1d00"), "#22100a", "#ff5a00"),
}
SEEDS = {"top": 11, "left": 23, "right": 37}


def face_group(name, detail=4, gap=7.0, embers=True):
    matrix, lava, rock, edge = FACES[name]
    rnd = random.Random(SEEDS[name] * 7)
    cells = voronoi(jitter_grid(detail, P, SEEDS[name]), P)
    g = [f'<g transform="{matrix}">',
         f'<rect width="{P}" height="{P}" fill="url(#lava-{name})"/>']
    for cell in cells:
        plate = shrink(cell, gap)
        g.append(f'<path d="{path(plate)}" fill="{rock}" stroke="{rock}" '
                 f'stroke-width="6" stroke-linejoin="round"/>')
        # ember rim: the plate edge closest to the lava glows a little
        g.append(f'<path d="{path(plate)}" fill="none" stroke="{edge}" '
                 f'stroke-opacity="0.45" stroke-width="2.2" stroke-linejoin="round"/>')
        if embers and rnd.random() < 0.45:
            cx, cy = centroid(plate)
            r = rnd.uniform(1.6, 3.2)
            g.append(f'<circle cx="{cx + rnd.uniform(-8, 8):.1f}" cy="{cy + rnd.uniform(-8, 8):.1f}" '
                     f'r="{r:.1f}" fill="{lava[1]}" opacity="0.8"/>')
    g.append("</g>")
    return "\n".join(g)


def defs(glow=True):
    d = ["<defs>"]
    for name, (_, lava, _, _) in FACES.items():
        d.append(f'<radialGradient id="lava-{name}" cx="50%" cy="50%" r="75%">'
                 f'<stop offset="0" stop-color="{lava[0]}"/>'
                 f'<stop offset="0.5" stop-color="{lava[1]}"/>'
                 f'<stop offset="1" stop-color="{lava[2]}"/></radialGradient>')
    if glow:
        d.append('<filter id="glow" x="-40%" y="-40%" width="180%" height="180%">'
                 '<feGaussianBlur stdDeviation="22"/></filter>')
    d.append("</defs>")
    return "\n".join(d)


CUBE = "M256,56 L429,156 L429,356 L256,456 L83,356 L83,156 Z"


def cube_body(detail=4, gap=7.0, embers=True):
    return "\n".join([
        face_group("top", detail, gap, embers),
        face_group("left", detail, gap, embers),
        face_group("right", detail, gap, embers),
        # crisp silhouette + inner edges catching the light
        f'<path d="{CUBE}" fill="none" stroke="#1a0905" stroke-width="6" stroke-linejoin="round"/>',
        '<path d="M83,156 L256,256 L429,156 M256,256 L256,456" fill="none" '
        'stroke="#ffcf6b" stroke-opacity="0.55" stroke-width="2.5" stroke-linecap="round"/>',
    ])


def logo_svg_iso(glow=True, detail=4, gap=7.0, embers=True):
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512">',
             defs(glow)]
    if glow:
        parts.append(f'<path d="{CUBE}" fill="#ff5a00" opacity="0.55" filter="url(#glow)"/>')
    parts.append(cube_body(detail, gap, embers))
    parts.append("</svg>")
    return "\n".join(parts)


import pixel  # noqa: E402  (pixel-art logo, the current Magma identity)


def logo_svg(glow=True, detail=None, gap=None, embers=None, frame=0):
    return pixel.logo_svg(glow=glow, frame=frame)


def symbolic_svg():
    """Monochrome glyph for tray/panel use (currentColor friendly)."""
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" width="16" height="16">'
            '<path fill="#ff6a00" d="M8 1 L14 4.5 L14 11.5 L8 15 L2 11.5 L2 4.5 Z"/>'
            '<path fill="#1a0905" d="M8 2.6 L12.6 5.2 L8 7.8 L3.4 5.2 Z M2.9 6.2 L7.3 8.7 L7.3 13.4 L2.9 10.9 Z '
            'M8.7 8.7 L13.1 6.2 L13.1 10.9 L8.7 13.4 Z"/>'
            '<path fill="#ff6a00" d="M5.6 4.4 L7.2 5.4 M9.3 3.9 L10.3 6" stroke="#ff9a3c" stroke-width="0.8"/>'
            '</svg>')

# ---------------------------------------------------------------- wordmark / wallpaper

FONT = "Inter Display, Inter, Noto Sans, sans-serif"


def wordmark_svg(width=1400, height=512, light=True):
    fg = "#f5ede8" if light else "#1a0905"
    logo = logo_svg(glow=True).split("\n", 1)[1].rsplit("</svg>", 1)[0]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
            f'width="{width}" height="{height}">'
            f'<g transform="translate(0,0)">{logo}</g>'
            f'<text x="540" y="300" font-family="{FONT}" font-weight="800" font-size="190" '
            f'letter-spacing="6" fill="{fg}">MAGMA</text>'
            f'<text x="548" y="392" font-family="{FONT}" font-weight="500" font-size="74" '
            f'letter-spacing="38" fill="#ff7a1a">LINUX</text></svg>')


def wallpaper_svg(w=3840, h=2160, with_logo=True, seed=5):
    rnd = random.Random(seed)
    # big lava veins across the bottom of the screen, fading upwards
    pts = []
    for _ in range(70):
        pts.append((rnd.uniform(0, w), rnd.uniform(h * 0.35, h * 1.1)))
    cells = voronoi([(x, y) for x, y in pts], max(w, h) * 1.2)
    veins = []
    for cell in cells:
        cell = [(x, y) for x, y in cell]
        veins.append(f'<path d="{path(shrink(cell, 16))}" fill="#140806" stroke="#1c0b07" '
                     f'stroke-width="10" stroke-linejoin="round"/>')
    logo = ""
    if with_logo:
        inner = logo_svg(glow=True).split("\n", 1)[1].rsplit("</svg>", 1)[0]
        s = h * 0.30 / 512
        logo = (f'<g transform="translate({w / 2 - 256 * s:.0f},{h * 0.36 - 256 * s:.0f}) scale({s:.3f})">'
                f'{inner}</g>'
                f'<text x="{w / 2}" y="{h * 0.62:.0f}" text-anchor="middle" font-family="{FONT}" '
                f'font-weight="800" font-size="{h * 0.045:.0f}" letter-spacing="{h * 0.012:.0f}" '
                f'fill="#f5ede8" fill-opacity="0.92">MAGMA</text>')
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">
<defs>
  <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="#07090c"/><stop offset="0.55" stop-color="#120806"/>
    <stop offset="1" stop-color="#2a0c03"/></linearGradient>
  <linearGradient id="lavaglow" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="#ff5a00" stop-opacity="0"/>
    <stop offset="0.6" stop-color="#ff5a00" stop-opacity="0.75"/>
    <stop offset="1" stop-color="#ffb020" stop-opacity="0.9"/></linearGradient>
  <linearGradient id="fade" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="#07090c" stop-opacity="1"/>
    <stop offset="0.45" stop-color="#07090c" stop-opacity="0"/></linearGradient>
  <filter id="blur"><feGaussianBlur stdDeviation="{h * 0.004:.1f}"/></filter>
</defs>
<rect width="{w}" height="{h}" fill="url(#sky)"/>
<rect y="{h * 0.35:.0f}" width="{w}" height="{h * 0.65:.0f}" fill="url(#lavaglow)" filter="url(#blur)"/>
<g>{"".join(veins)}</g>
<rect width="{w}" height="{h}" fill="url(#fade)"/>
{logo}
</svg>'''


def wallpaper_embers(w=3840, h=2160, seed=3):
    rnd = random.Random(seed)
    dots = []
    for _ in range(420):
        x, y = rnd.uniform(0, w), rnd.uniform(0, h)
        r = rnd.choice([3, 4, 6, 8, 12])
        a = 0.15 + 0.85 * (y / h) ** 2 * rnd.random()
        col = rnd.choice(["#ff6a00", "#ffb020", "#ff8a32", "#ffe38a"])
        dots.append(f'<rect x="{x:.0f}" y="{y:.0f}" width="{r}" height="{r}" fill="{col}" opacity="{a:.2f}"/>')
    logo = pixel.svg_body(0, w * 0.74, h * 0.58, h * 0.26)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">'
            '<defs><radialGradient id="g" cx="75%" cy="72%" r="70%"><stop offset="0" stop-color="#3a1206"/>'
            '<stop offset="0.5" stop-color="#140806"/><stop offset="1" stop-color="#07090c"/></radialGradient>'
            '<filter id="b"><feGaussianBlur stdDeviation="40"/></filter></defs>'
            f'<rect width="{w}" height="{h}" fill="url(#g)"/>'
            f'<rect x="{w * 0.72:.0f}" y="{h * 0.56:.0f}" width="{h * 0.3:.0f}" height="{h * 0.3:.0f}" fill="#ff5a00" opacity="0.5" filter="url(#b)"/>'
            f'{"".join(dots)}{logo}</svg>')


def wallpaper_pixel_field(w=3840, h=2160):
    """Tiled magma blocks, darkened towards the top: a giant pixel landscape."""
    tile = h / 6
    blocks = []
    for j in range(7):
        for i in range(int(w / tile) + 1):
            blocks.append(f'<g opacity="{0.08 + 0.13 * j:.2f}">{pixel.svg_body((i * 3 + j) % pixel.FRAMES, i * tile, j * tile, tile)}</g>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">'
            f'<rect width="{w}" height="{h}" fill="#07090c"/>{"".join(blocks)}'
            '<defs><linearGradient id="f" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#07090c" stop-opacity="0.95"/>'
            '<stop offset="0.7" stop-color="#07090c" stop-opacity="0.2"/><stop offset="1" stop-color="#07090c" stop-opacity="0"/></linearGradient></defs>'
            f'<rect width="{w}" height="{h}" fill="url(#f)"/></svg>')


def wallpaper_lava_flow(w=3840, h=2160):
    waves = []
    cols = ["#2a0c03", "#5e1d0c", "#a8320c", "#e85408", "#ff8a32"]
    for k, c in enumerate(cols):
        y0 = h * (0.45 + k * 0.11)
        amp = h * (0.06 - k * 0.008)
        pts = [f"M0,{h}", f"L0,{y0:.0f}"]
        for x in range(0, w + 160, 160):
            y = y0 + amp * math.sin(x / w * 2 * math.pi * (1.3 + k * 0.4) + k)
            pts.append(f"L{x},{y:.0f}")
        pts.append(f"L{w},{h} Z")
        waves.append(f'<path d="{" ".join(pts)}" fill="{c}" opacity="0.92"/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">'
            '<defs><linearGradient id="s" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#07090c"/>'
            '<stop offset="1" stop-color="#1c0905"/></linearGradient></defs>'
            f'<rect width="{w}" height="{h}" fill="url(#s)"/>{"".join(waves)}</svg>')


def wallpaper_volcano(w=3840, h=2160, seed=11):
    rnd = random.Random(seed)
    stars = "".join(f'<rect x="{rnd.uniform(0, w):.0f}" y="{rnd.uniform(0, h * 0.5):.0f}" width="4" height="4" '
                    f'fill="#f0e6e0" opacity="{rnd.uniform(0.2, 0.8):.2f}"/>' for _ in range(260))
    peak_x, peak_y = w * 0.5, h * 0.42
    mountain = (f'<path d="M{w * 0.08:.0f},{h} L{peak_x - w * 0.07:.0f},{peak_y:.0f} L{peak_x + w * 0.07:.0f},{peak_y:.0f} '
                f'L{w * 0.92:.0f},{h} Z" fill="#120806"/>')
    river = (f'<path d="M{peak_x - 40:.0f},{peak_y:.0f} C{peak_x - 120:.0f},{h * 0.6:.0f} {peak_x + 160:.0f},{h * 0.75:.0f} '
             f'{peak_x - 60:.0f},{h} L{peak_x + 90:.0f},{h} C{peak_x + 260:.0f},{h * 0.75:.0f} {peak_x + 10:.0f},{h * 0.6:.0f} '
             f'{peak_x + 40:.0f},{peak_y:.0f} Z" fill="url(#lava)"/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">'
            '<defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0b0a1a"/>'
            '<stop offset="0.55" stop-color="#3a1030"/><stop offset="0.8" stop-color="#a8320c"/><stop offset="1" stop-color="#ff8a32"/></linearGradient>'
            '<linearGradient id="lava" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffe38a"/>'
            '<stop offset="0.4" stop-color="#ff6a00"/><stop offset="1" stop-color="#a8320c"/></linearGradient>'
            '<filter id="glow"><feGaussianBlur stdDeviation="60"/></filter></defs>'
            f'<rect width="{w}" height="{h}" fill="url(#sky)"/>{stars}'
            f'<ellipse cx="{peak_x:.0f}" cy="{peak_y:.0f}" rx="{w * 0.12:.0f}" ry="{h * 0.08:.0f}" fill="#ff6a00" opacity="0.6" filter="url(#glow)"/>'
            f'{mountain}{river}</svg>')


WALLPAPERS = {
    # id: (title, builder)
    "Magma": ("Magma", lambda: wallpaper_svg()),
    "MagmaMinimal": ("Magma Minimal", lambda: wallpaper_svg(with_logo=False, seed=9)),
    "MagmaEmbers": ("Magma Embers", lambda: wallpaper_embers()),
    "MagmaPixelField": ("Magma Pixel Field", lambda: wallpaper_pixel_field()),
    "MagmaLavaFlow": ("Magma Lava Flow", lambda: wallpaper_lava_flow()),
    "MagmaVolcano": ("Magma Volcano Dusk", lambda: wallpaper_volcano()),
}


# these two keep their original file names (wallpaper-magma[-minimal].png)
LEGACY_WALLPAPERS = {"Magma": "wallpaper-magma", "MagmaMinimal": "wallpaper-magma-minimal"}


def wallpaper_file(wid):
    return LEGACY_WALLPAPERS.get(wid, f"wallpaper-{wid}")


def splash_svg(w=640, h=480):
    """syslinux BIOS boot menu background (must be 640x480)."""
    inner = logo_svg(glow=True).split("\n", 1)[1].rsplit("</svg>", 1)[0]
    s = 150 / 512
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">'
            f'<defs><linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0" stop-color="#0b0706"/><stop offset="1" stop-color="#2a0c03"/></linearGradient></defs>'
            f'<rect width="{w}" height="{h}" fill="url(#bg)"/>'
            f'<g transform="translate({w / 2 - 75},18) scale({s:.4f})">{inner}</g>'
            f'<text x="{w / 2}" y="190" text-anchor="middle" font-family="{FONT}" font-weight="800" '
            f'font-size="30" letter-spacing="8" fill="#f5ede8">MAGMA LINUX</text></svg>')

SLIDES = [
    ("Welcome to Magma Linux", ["Arch Linux at its core, CachyOS speed in every package,",
                                "and privacy switched on from the very first boot."]),
    ("Modes for everything", ["Daily · Android & Windows · Cybersecurity · Gaming · Lite",
                              "Enable or disable any time with the Welcome app or magma-mode."]),
    ("Private by default", ["Encrypted DNS, random MAC addresses, firewall and a hardened kernel.",
                            "One click routes everything through Tor: magma-opsec anon on"]),
    ("Your desktop, every app", ["Magma Desktop, KDE Plasma or Hyprland · Magma Terminal · Magma Store",
                                 "Android apps, Windows apps and a Windows VM with GPU passthrough."]),
]


def slide_svg(title, lines, w=960, h=480):
    from html import escape
    title, lines = escape(title), [escape(t) for t in lines]
    inner = logo_svg(glow=True).split("\n", 1)[1].rsplit("</svg>", 1)[0]
    s = 230 / 512
    text = "".join(
        f'<text x="{w / 2}" y="{360 + i * 34}" text-anchor="middle" font-family="{FONT}" font-size="21" '
        f'fill="#d8cbc4">{t}</text>' for i, t in enumerate(lines))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">'
            f'<defs><linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0" stop-color="#120a08"/><stop offset="1" stop-color="#2a0c03"/></linearGradient></defs>'
            f'<rect width="{w}" height="{h}" fill="url(#bg)"/>'
            f'<g transform="translate({w / 2 - 115},28) scale({s:.4f})">{inner}</g>'
            f'<text x="{w / 2}" y="310" text-anchor="middle" font-family="{FONT}" font-weight="800" '
            f'font-size="40" fill="#ff8a32">{title}</text>{text}</svg>')

# ---------------------------------------------------------------- render

def render(svg_path, png_path, w, h=None):
    cmd = ["rsvg-convert", "-w", str(w)]
    if h:
        cmd += ["-h", str(h)]
    cmd += [str(svg_path), "-o", str(png_path)]
    subprocess.run(cmd, check=True)


def main():
    if not shutil.which("rsvg-convert"):
        raise SystemExit("rsvg-convert (librsvg) is required")
    OUT.mkdir(exist_ok=True)
    files = {
        "magma-logo.svg": logo_svg(),
        "magma-logo-flat.svg": logo_svg(glow=False, detail=3, gap=9, embers=False),
        "magma-symbolic.svg": symbolic_svg(),
        "magma-wordmark.svg": wordmark_svg(),
        "magma-wordmark-dark.svg": wordmark_svg(light=False),
        "wallpaper-magma.svg": wallpaper_svg(),
        "wallpaper-magma-minimal.svg": wallpaper_svg(with_logo=False, seed=9),
        "splash.svg": splash_svg(),
    }
    for i, (title, lines) in enumerate(SLIDES, 1):
        files[f"slide{i}.svg"] = slide_svg(title, lines)
    for wid, (_title, build) in WALLPAPERS.items():
        if wid not in LEGACY_WALLPAPERS:
            files[f"wallpaper-{wid}.svg"] = build()
    for name, svg in files.items():
        (OUT / name).write_text(svg)
    render(OUT / "magma-logo.svg", OUT / "magma-logo-512.png", 512)
    render(OUT / "magma-logo.svg", OUT / "magma-logo-256.png", 256)
    render(OUT / "magma-logo-flat.svg", OUT / "magma-logo-128.png", 128)
    render(OUT / "magma-logo-flat.svg", OUT / "magma-logo-64.png", 64)
    render(OUT / "magma-logo-flat.svg", OUT / "magma-logo-32.png", 32)
    render(OUT / "magma-wordmark.svg", OUT / "magma-wordmark.png", 700)
    render(OUT / "magma-wordmark-dark.svg", OUT / "magma-wordmark-dark.png", 700)
    render(OUT / "wallpaper-magma.svg", OUT / "wallpaper-magma.png", 3840, 2160)
    render(OUT / "wallpaper-magma-minimal.svg", OUT / "wallpaper-magma-minimal.png", 3840, 2160)
    render(OUT / "splash.svg", OUT / "splash.png", 640, 480)
    for wid in (w for w in WALLPAPERS if w not in LEGACY_WALLPAPERS):
        render(OUT / f"wallpaper-{wid}.svg", OUT / f"wallpaper-{wid}.png", 3840, 2160)
    (OUT / "icons").mkdir(exist_ok=True)
    for name in pixel.ICONS:
        (OUT / "icons" / f"{name}.svg").write_text(pixel.icon_svg(name))
        render(OUT / "icons" / f"{name}.svg", OUT / "icons" / f"{name}.png", 256)
    # animated pixel logo + raw ANSI logo for fastfetch
    frames = [pixel.image(f, 16) for f in range(pixel.FRAMES)]
    frames[0].save(OUT / "magma-logo-anim.gif", save_all=True, append_images=frames[1:], duration=110, loop=0)
    (OUT / "magma-logo.ansi").write_text(pixel.ansi(0))
    render(OUT / "wallpaper-magma.svg", OUT / "boot-background.png", 1920, 1080)
    for i in range(1, len(SLIDES) + 1):
        render(OUT / f"slide{i}.svg", OUT / f"slide{i}.png", 960, 480)
    print("assets written to", OUT)


if __name__ == "__main__":
    main()
