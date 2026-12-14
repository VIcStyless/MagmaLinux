#!/usr/bin/env python3
"""Magma's own Discord emojis, server icon and the Magma FM avatar (pixel art).

    python3 discord/make_emojis.py
      -> discord/avatars/emojis/<name>.png (128x128, 16x16 pixel art + outline)
      -> discord/avatars/server-icon.png   (1024x1024)
      -> discord/avatars/magma-fm.png, magma-fm-banner.png
"""
import math
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "branding"))
import pixel  # noqa: E402

OUT = ROOT / "avatars"
C = {
    "o": (255, 106, 0), "y": (255, 176, 32), "h": (255, 228, 140), "r": (222, 44, 24), "d": (110, 26, 6),
    "b": (40, 24, 20), "w": (242, 232, 226), "g": (96, 204, 92), "G": (40, 120, 50), "p": (156, 96, 236),
    "c": (84, 164, 244), "s": (156, 146, 140), "k": (14, 8, 6),
}

SPRITES = {
    "terminal": [
        "................", "bbbbbbbbbbbbbbbb", "brbybgbbbbbbbbbb", "bbbbbbbbbbbbbbbb", "bkkkkkkkkkkkkkkb",
        "bkokkkkkkkkkkkkb", "bkkokkkkkkkkkkkb", "bkkkokkkkkkkkkkb", "bkkokkkkkkkkkkkb", "bkokkkyyyykkkkkb",
        "bkkkkkkkkkkkkkkb", "bkkkkkkkkkkkkkkb", "bbbbbbbbbbbbbbbb"],
    "crown": [
        "................", "................", "...y....y....y..", "...yy..yyy..yy..", "...yyy.yyy.yyy..",
        "...yyyyyyyyyyy..", "...yyoyyryyoyy..", "...yyyyyyyyyyy..", "...yyhyyyyyhyy..", "...ddddddddddd.."],
    "skull": [
        "................", ".....wwwwwww....", "....wwwwwwwww...", "...wwwwwwwwwww..", "...wwkkwwwkkww..",
        "...wkkkwwwkkkw..", "...wwkkwkwkkww..", "...wwwwwkwwwww..", "....wwwwwwwww...", ".....wkwkwkw....",
        ".....wwwwwww...."],
    "trophy": [
        "................", "....yyyyyyyyy...", "..yyyyyyyyyyyyy.", "..y.yyyyhyyyy.y.", "..y.yyyyhyyyy.y.",
        "...yyyyyyyyyyy..", ".....yyyyyyy....", ".......yyy......", ".......yyy......", "......yyyyy.....",
        ".....ddddddd...."],
    "bug": [
        "................", ".....k.....k....", "......k...k.....", ".......ggg......", ".....ggggggg....",
        "...k.gGgggGg.k..", "....kgggGgggk...", ".....gGgggGg....", "...k.ggggggg.k..", "....kgGgggGgk...",
        "......ggggg....."],
    "idea": [
        "................", "......yyyyy.....", ".....yhhyyyy....", "....yhyyyyyyy...", "....yyyyyyyyy...",
        "....yyyyyyyyy...", ".....yyyyyyy....", "......yyyyy.....", "......sssss.....", "......kkkkk.....",
        "......sssss.....", ".......sss......"],
    "music": [
        "................", ".......oooooooo.", ".......oooooooo.", ".......o......o.", ".......o......o.",
        ".......o......o.", ".......o......o.", ".......o......o.", "....oooo...oooo.", "...ooooo..ooooo.",
        "...yooo...yooo.."],
    "book": [
        "................", "...oooooooooooo.", "...ohhyyyyyyyyo.", "...oyyyyyyyyyyo.", "...oyykkkkkkyyo.",
        "...oyyyyyyyyyyo.", "...oyykkkkyyyyo.", "...oyyyyyyyyyyo.", "...oooooooooooo.", "...wwwwwwwwwwww.",
        "...dddddddddddd."],
    "lock": [
        "................", "......sssss.....", ".....ss...ss....", ".....s.....s....", ".....s.....s....",
        "...yyyyyyyyyyy..", "...yhyyyyyyyyy..", "...yyyyykyyyyy..", "...yyyykkkyyyy..", "...yyyyykyyyyy..",
        "...yyyyyyyyyyy..", "...ddddddddddd.."],
    "bell": [
        "................", "........y.......", ".......yyy......", "......yyyyy.....", ".....yyhyyyy....",
        ".....yhyyyyy....", ".....yyyyyyy....", "....yyyyyyyyy...", "...yyyyyyyyyyy..", "...ddddddddddd..",
        ".......ooo......"],
    "cpu": [
        "................", "....s.s.s.s.s...", "...sssssssssss..", "..ssbbbbbbbbbss.", "...sboooooodbs..",
        "..ssboyyyyodbss.", "...sboyhhyodbs..", "..ssboyyyyodbss.", "...sboooooodbs..", "..ssbbbbbbbbbss.",
        "...sssssssssss..", "....s.s.s.s.s..."],
    "tor": [
        "................", "........G.......", ".......G........", "......ppp.......", ".....ppppp......",
        "....pppcppp.....", "...ppcpppcpp....", "...ppcpppcpp....", "...pppcpcppp....", "....ppppppp.....",
        ".....ppppp......"],
    "ai": [
        "................", "........y.......", "........o.......", "....ooooooooo...", "...odddddddddo..",
        "...odyydddyydo..", "...odyydddyydo..", "...odddddddddo..", "...oddoooooddo..", "...odddddddddo..",
        "....ooooooooo..."],
    "shield": [
        "................", "...yyyyyyyyyyy..", "...yoooooooooy..", "...yoodddddooy..", "...yodooooodoy..",
        "...yodoyyyodoy..", "...yodooooodoy..", "....yoodddooy...", ".....yoooooy....", "......yoooy.....",
        ".......yyy......"],
    "gg": [
        "................", "................", "................", ".bbbbbbbbbbbbbb.", ".byyyybbbyyyybb.",
        ".byybbbbbyybbbb.", ".byybyybbyybyyb.", ".byybbybbyybbyb.", ".byyyyybbyyyyyb.", ".bbbbbbbbbbbbbb."],
}


def circle_sprite(fill, inner=None, glyph=()):
    rows = []
    for y in range(16):
        row = ""
        for x in range(16):
            d = math.hypot(x - 7.5, y - 7.5)
            if (x, y) in glyph:
                row += "w"
            elif d < 6.2:
                row += inner or fill
            elif d < 7.4:
                row += fill
            else:
                row += "."
        rows.append(row)
    return rows


def heart():
    rows = []
    for y in range(16):
        row = ""
        for x in range(16):
            u, v = (x - 7.5) / 6.4, (7.2 - y) / 6.2
            inside = (u * u + v * v - 1) ** 3 - u * u * v ** 3 <= 0
            row += ("h" if (x, y) in {(4, 4), (5, 4), (4, 5)} else "y" if y < 6 else "o" if y < 10 else "r") \
                if inside else "."
        rows.append(row)
    return rows


def flame():
    rows = []
    for y in range(16):
        row = ""
        for x in range(16):
            t = (y - 1) / 14                      # 0 top .. 1 bottom
            w = 6.5 * math.sin(math.pi * min(1, t * 1.05)) ** 0.8 if 0 <= t <= 1 else 0
            dx = abs(x - 7.5 - 1.2 * math.sin(t * 5))
            if dx < w * 0.45 and t > 0.45:
                row += "h"
            elif dx < w * 0.7 and t > 0.3:
                row += "y"
            elif dx < w:
                row += "o" if t > 0.25 else "r"
            else:
                row += "."
        rows.append(row)
    return rows


CHECK = {(4, 8), (5, 9), (6, 10), (7, 9), (8, 8), (9, 7), (10, 6), (11, 5), (5, 8), (6, 9), (7, 10)}
CROSS = {(x, x) for x in range(5, 11)} | {(x, 15 - x) for x in range(5, 11)} | \
        {(x + 1, x) for x in range(5, 10)} | {(x + 1, 15 - x) for x in range(5, 10)}
COIN_M = {(5, y) for y in range(5, 11)} | {(10, y) for y in range(5, 11)} | {(6, 6), (7, 7), (8, 7), (9, 6)}

SPRITES.update({
    "heart": heart(),
    "fire": ["........r.......", ".......ro.......", "......roo...r...", "......ooo..ro...", ".....oooo.roo...",
             "....ooyoooooo...", "...ooyyyooooo...", "...oyyyyyoyooo..", "..ooyyhhyyyyoo..", "..oyyhhhhyyyoo..",
             "..oyyhhhhhyyoo..", "..ooyyhhhyyyo...", "...ooyyyyyoo....", "....oooooo......"],
    "check": circle_sprite("G", "g", CHECK), "cross": circle_sprite("d", "r", CROSS),
    "coin": circle_sprite("o", "y", COIN_M),
})


def magma_sprite(frame=0):
    g = pixel.grid(frame)
    return g


def render(rows, cell=8, outline=True):
    rows = [(r + "." * 16)[:16] for r in rows]
    while len(rows) < 16:                      # centre short sprites vertically
        rows = (["." * 16] + rows) if len(rows) % 2 else (rows + ["." * 16])
    grid = [[C.get(ch) for ch in r] for r in rows]
    if outline:
        out = [row[:] for row in grid]
        for y in range(16):
            for x in range(16):
                if grid[y][x] is None and any(0 <= y + dy < 16 and 0 <= x + dx < 16 and grid[y + dy][x + dx]
                                              and grid[y + dy][x + dx] != C["k"]
                                              for dy, dx in ((0, 1), (1, 0), (0, -1), (-1, 0))):
                    out[y][x] = C["k"]
        grid = out
    im = Image.new("RGBA", (16 * cell, 16 * cell), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for y, row in enumerate(grid):
        for x, col in enumerate(row):
            if col:
                d.rectangle([x * cell, y * cell, x * cell + cell - 1, y * cell + cell - 1], fill=col + (255,))
    return im


def render_magma(cell=8):
    g = pixel.grid(0)
    im = Image.new("RGBA", (16 * cell, 16 * cell), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for y in range(16):
        for x in range(16):
            col = g[y][x]
            col = tuple(col) if not isinstance(col, str) else pixel.PALETTE[col]
            d.rectangle([x * cell, y * cell, x * cell + cell - 1, y * cell + cell - 1], fill=tuple(col)[:3] + (255,))
    return im


def emojis():
    out = OUT / "emojis"
    out.mkdir(parents=True, exist_ok=True)
    render_magma().save(out / "magma.png")
    for name, rows in SPRITES.items():
        render(rows).save(out / f"magma_{name}.png")
    return sorted(p.name for p in out.glob("*.png"))


def server_icon(size=1024):
    """Glowing bevelled magma block on a basalt background with embers."""
    rnd = random.Random(7)
    bg = Image.new("RGBA", (size, size))
    d = ImageDraw.Draw(bg)
    for y in range(size):
        t = y / size
        d.line([(0, y), (size, y)], fill=(int(16 + 40 * t), int(10 + 10 * t), int(8 + 2 * t), 255))
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((size * .12, size * .12, size * .88, size * .88), fill=(255, 90, 0, 170))
    bg.alpha_composite(glow.filter(ImageFilter.GaussianBlur(size // 10)))
    for _ in range(140):                                   # embers
        x, y, r = rnd.random() * size, rnd.random() * size, rnd.choice([3, 4, 6])
        a = rnd.randint(60, 200)
        ImageDraw.Draw(bg).rectangle([x, y, x + r, y + r], fill=(255, rnd.randint(120, 200), 40, a))
    g = pixel.grid(0)
    cell = int(size * 0.62 / 16)
    x0 = y0 = (size - cell * 16) // 2
    block = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bd = ImageDraw.Draw(block)
    for y in range(16):
        for x in range(16):
            col = g[y][x]
            col = tuple(pixel.PALETTE[col]) if isinstance(col, str) else tuple(col)
            col = col[:3]
            px, py = x0 + x * cell, y0 + y * cell
            bd.rectangle([px, py, px + cell - 1, py + cell - 1], fill=col + (255,))
            hi = tuple(min(255, int(c * 1.25) + 18) for c in col)
            lo = tuple(int(c * 0.55) for c in col)
            e = max(2, cell // 7)
            bd.rectangle([px, py, px + cell - 1, py + e], fill=hi + (255,))          # bevel: top/left light
            bd.rectangle([px, py, px + e, py + cell - 1], fill=hi + (255,))
            bd.rectangle([px, py + cell - e, px + cell - 1, py + cell - 1], fill=lo + (255,))
            bd.rectangle([px + cell - e, py, px + cell - 1, py + cell - 1], fill=lo + (255,))
    shadow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rectangle([x0 + 18, y0 + 26, x0 + cell * 16 + 18, y0 + cell * 16 + 26], fill=(0, 0, 0, 200))
    bg.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(22)))
    outer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(outer).rectangle([x0 - 10, y0 - 10, x0 + cell * 16 + 10, y0 + cell * 16 + 10], fill=(255, 120, 20, 255))
    bg.alpha_composite(outer.filter(ImageFilter.GaussianBlur(28)))
    ImageDraw.Draw(bg).rectangle([x0 - 8, y0 - 8, x0 + cell * 16 + 7, y0 + cell * 16 + 7], fill=(20, 10, 8, 255))
    bg.alpha_composite(block)
    return bg.convert("RGB")


def fm_avatar(size=512):
    """Magma FM: the magma block wearing headphones, with sound waves."""
    im = server_icon(size).convert("RGBA")
    d = ImageDraw.Draw(im)
    c = size // 2
    w = size // 20
    d.arc([size * .12, size * .06, size * .88, size * .80], 190, 350, fill=(30, 20, 18), width=w + 8)
    d.arc([size * .12, size * .06, size * .88, size * .80], 190, 350, fill=(156, 96, 236), width=w)
    for side in (-1, 1):
        x = c + side * size * .36
        d.rounded_rectangle([x - size * .07, c - size * .13, x + size * .07, c + size * .13], size // 30,
                            fill=(156, 96, 236), outline=(30, 20, 18), width=6)
        for i in range(3):
            r = size * (.10 + .045 * i)
            box = [x - r, c - r, x + r, c + r]
            a0, a1 = (200, 340) if side < 0 else (20, 160)
            d.arc(box, a0 - 90, a1 - 90, fill=(255, 176, 32, 220 - 60 * i), width=5)
    return im.convert("RGB")


def fm_banner():
    w, h = 680, 240
    im = Image.new("RGB", (w, h), (18, 11, 9))
    d = ImageDraw.Draw(im)
    rnd = random.Random(3)
    for i in range(64):                                    # equaliser bars
        x = 300 + i * 6
        bar = rnd.randint(20, 170) * (0.4 + 0.6 * math.sin(i / 64 * math.pi))
        for yy in range(int(bar)):
            t = yy / 170
            d.point((x, h - 20 - yy), fill=(255, int(106 + 100 * t), int(40 * t)))
            d.point((x + 1, h - 20 - yy), fill=(255, int(106 + 100 * t), int(40 * t)))
            d.point((x + 2, h - 20 - yy), fill=(255, int(106 + 100 * t), int(40 * t)))
    try:
        from PIL import ImageFont
        f1 = ImageFont.truetype("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf", 54)
        f2 = ImageFont.truetype("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf", 20)
    except OSError:
        from PIL import ImageFont
        f1 = f2 = ImageFont.load_default()
    d.text((28, 24), "MAGMA FM", font=f1, fill=(255, 106, 0))
    d.text((30, 90), "Radio · Podcasts · Your files", font=f2, fill=(255, 176, 32))
    d.text((30, 120), "/radio  /podcast  /play  /queue", font=f2, fill=(168, 150, 142))
    return im


if __name__ == "__main__":
    print("emojis:", ", ".join(emojis()))
    server_icon().save(OUT / "server-icon.png")
    fm_avatar().save(OUT / "magma-fm.png")
    fm_banner().save(OUT / "magma-fm-banner.png")
    print("server-icon.png, magma-fm.png, magma-fm-banner.png")
