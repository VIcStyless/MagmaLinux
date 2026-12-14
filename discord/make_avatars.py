#!/usr/bin/env python3
"""Draw the Discord bot logos (512x512, circle-safe) in Magma's pixel-art style.

    python3 discord/make_avatars.py   ->  discord/avatars/{magma,magma-sentinel}.png
"""
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "branding"))
import pixel  # noqa: E402

S = 512
OUT = ROOT / "avatars"


def background(top=(18, 11, 9), bottom=(70, 22, 6), glow=(255, 90, 0)):
    """Dark basalt disc colour with a warm glow behind the subject."""
    bg = Image.new("RGBA", (S, S))
    d = ImageDraw.Draw(bg)
    for y in range(S):
        t = y / S
        d.line([(0, y), (S, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)) + (255,))
    g = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(g).ellipse((S * .18, S * .2, S * .82, S * .84), fill=glow + (150,))
    bg.alpha_composite(g.filter(ImageFilter.GaussianBlur(60)))
    # faint embers
    d = ImageDraw.Draw(bg)
    for i in range(26):
        x = (i * 193) % S
        y = S - ((i * 97) % (S // 2)) - 20
        r = 3 + i % 3 * 2
        d.rectangle((x, y, x + r, y + r), fill=(255, 150 + i % 3 * 30, 40, 90 + i % 4 * 30))
    return bg


def grid_to_image(rows, colours, cell):
    w, h = len(rows[0]), len(rows)
    im = Image.new("RGBA", (w * cell, h * cell), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch in colours:
                d.rectangle((x * cell, y * cell, (x + 1) * cell - 1, (y + 1) * cell - 1), fill=colours[ch])
    return im


def drop_shadow(im, offset=10, blur=14, colour=(0, 0, 0, 170)):
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    sh.paste(Image.new("RGBA", im.size, colour), (0, 0), im)
    return sh.filter(ImageFilter.GaussianBlur(blur)), offset


def compose(subject, y_off=0):
    bg = background()
    shadow, off = drop_shadow(subject)
    x = (S - subject.width) // 2
    y = (S - subject.height) // 2 + y_off
    bg.alpha_composite(shadow, (x, y + off))
    bg.alpha_composite(subject, (x, y))
    return bg


# ------------------------------------------------------------------ Magma bot

def magma_bot():
    """The magma block as a friendly robot: lava texture, a dark visor with two
    glowing eyes and a little antenna."""
    tex = pixel.grid(0)                       # 16x16 RGB tuples
    rows, cols = [], {}
    pal = {}
    # 16x16 block placed at rows 3..18 of a 16x20 canvas (antenna above)
    canvas = [["." for _ in range(16)] for _ in range(20)]
    for y in range(16):
        for x in range(16):
            key = f"{tex[y][x]}"
            pal.setdefault(key, chr(0x100 + len(pal)))
            canvas[y + 4][x] = pal[key]
    cols.update({v: tuple(eval(k)) + (255,) for k, v in pal.items()})  # noqa: S307 — our own tuples
    # antenna
    for y in range(1, 4):
        canvas[y][7] = "a"
        canvas[y][8] = "a"
    canvas[0][7] = canvas[0][8] = "t"
    # visor (rows 9..12 of the block -> canvas rows 9..12)
    for y in range(9, 13):
        for x in range(2, 14):
            canvas[y][x] = "v"
    for x in range(2, 14):
        canvas[8][x] = "e"
        canvas[13][x] = "e"
    # eyes
    for y in (10, 11):
        for x in (4, 5, 10, 11):
            canvas[y][x] = "o"
    canvas[10][4] = canvas[10][10] = "c"
    # border
    cols.update({"a": (90, 60, 50, 255), "t": (255, 176, 32, 255), "v": (14, 9, 8, 255),
                 "e": (40, 24, 18, 255), "o": (255, 150, 28, 255), "c": (255, 236, 160, 255)})
    rows = ["".join(r) for r in canvas]
    cell = 17
    im = grid_to_image(rows, cols, cell)
    # crisp outline around the block body
    d = ImageDraw.Draw(im)
    d.rectangle((0, 4 * cell, 16 * cell - 1, 20 * cell - 1), outline=(10, 5, 3, 255), width=8)
    # soft eye glow
    glow = Image.new("RGBA", im.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for cx in (5, 11):
        gd.ellipse(((cx - 2) * cell, 9 * cell, (cx + 1) * cell, 13 * cell), fill=(255, 120, 0, 140))
    glow = glow.filter(ImageFilter.GaussianBlur(10))
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    out.alpha_composite(glow)
    out.alpha_composite(im)
    return compose(out, y_off=-8)


# ------------------------------------------------------------------ Sentinel

SHIELD = [
    "....dddddddddddddddd....",
    "..ddGGGGGGGGGGGGGGGGdd..",
    ".dGGggggggggggggggggGGd.",
    "dGgg................ggGd",
    "dGg..................gGd",
    "dGg..................gGd",
    "dGg..................gGd",
    "dGg..................gGd",
    "dGg..................gGd",
    "dGg..................gGd",
    "dGg..................gGd",
    "dGg..................gGd",
    "dGg..................gGd",
    "dGgg................ggGd",
    ".dGg................gGd.",
    ".dGgg..............ggGd.",
    "..dGgg............ggGd..",
    "...dGgg..........ggGd...",
    "....dGgg........ggGd....",
    ".....dGgg......ggGd.....",
    "......dGggg..gggGd......",
    ".......ddGggggGdd.......",
    ".........ddGGdd.........",
    "...........dd...........",
]


def sentinel():
    """A gold-rimmed guardian shield carrying the magma block as its emblem."""
    cols = {"d": (12, 6, 4, 255), "G": (255, 176, 32, 255), "g": (232, 84, 8, 255)}
    cell = 16
    shield = grid_to_image(SHIELD, cols, cell)
    w, h = shield.size
    # inner field: dark basalt, clipped to the shield interior
    mask = Image.new("L", shield.size, 0)
    md = ImageDraw.Draw(mask)
    for y, row in enumerate(SHIELD):
        xs = [x for x, ch in enumerate(row) if ch in "Gg"]
        if len(xs) >= 2 and "." in row[xs[0]:xs[-1]]:
            inner = [x for x in range(xs[0], xs[-1]) if row[x] == "."]
            if inner:
                md.rectangle((inner[0] * cell, y * cell, (inner[-1] + 1) * cell - 1, (y + 1) * cell - 1), fill=255)
    field = Image.new("RGBA", shield.size, (26, 14, 10, 255))
    out = Image.new("RGBA", shield.size, (0, 0, 0, 0))
    out.paste(field, (0, 0), mask)
    out.alpha_composite(shield)
    # emblem: the magma block, 12x12 cells in the upper-middle of the field
    block = pixel.image(0, 1).resize((12 * 14, 12 * 14), Image.NEAREST).convert("RGBA")
    bd = ImageDraw.Draw(block)
    bd.rectangle((0, 0, block.width - 1, block.height - 1), outline=(10, 5, 3, 255), width=6)
    glow = Image.new("RGBA", shield.size, (0, 0, 0, 0))
    bx, by = (w - block.width) // 2, int(h * 0.17)
    ImageDraw.Draw(glow).rectangle((bx - 10, by - 10, bx + block.width + 10, by + block.height + 10),
                                   fill=(255, 100, 0, 150))
    out.alpha_composite(glow.filter(ImageFilter.GaussianBlur(16)))
    out.alpha_composite(block, (bx, by))
    # small eye of the guardian below the emblem
    ed = ImageDraw.Draw(out)
    ey = by + block.height + 34
    ed.rectangle((w // 2 - 40, ey, w // 2 + 40, ey + 14), fill=(255, 176, 32, 255))
    ed.rectangle((w // 2 - 14, ey - 8, w // 2 + 14, ey + 22), fill=(255, 236, 160, 255))
    ed.rectangle((w // 2 - 6, ey, w // 2 + 6, ey + 14), fill=(12, 6, 4, 255))
    scale = 0.86
    out = out.resize((int(w * scale), int(h * scale)), Image.NEAREST)
    return compose(out, y_off=4)


def circle_preview(im):
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).ellipse((0, 0, S - 1, S - 1), fill=255)
    c = Image.new("RGBA", im.size, (0, 0, 0, 0))
    c.paste(im, (0, 0), m)
    return c


def main():
    OUT.mkdir(exist_ok=True)
    for name, fn in (("magma", magma_bot), ("magma-sentinel", sentinel)):
        im = fn().convert("RGB")
        im.save(OUT / f"{name}.png")
        circle_preview(im.convert("RGBA")).save(OUT / f"{name}-circle-preview.png")
        print("wrote", OUT / f"{name}.png")


if __name__ == "__main__" and "--banners" not in sys.argv:
    main()


# ------------------------------------------------------------------ profile banners (680x240)

BW, BH = 680, 240


def _font(style, size):
    from PIL import ImageFont
    for i in range(40):
        try:
            f = ImageFont.truetype("/usr/share/fonts/inter/Inter.ttc", size, index=i)
        except OSError:
            break
        if f.getname() == ("Inter", style):
            return f
    return ImageFont.load_default()


def banner_frame(frame, title, subtitle, lines, character, accent=(255, 106, 0)):
    """One banner frame: animated pixel-lava floor, text left, character right.
    The bottom-left corner is kept calm because Discord puts the avatar there."""
    im = Image.new("RGBA", (BW, BH), (14, 9, 7, 255))
    # lava floor of magma tiles, brighter towards the bottom right
    tile = 40
    for j in range(BH // tile + 1):
        for i in range(BW // tile + 1):
            t = pixel.image((frame + i * 2 + j * 3) % pixel.FRAMES, 1).resize((tile, tile), Image.NEAREST).convert("RGBA")
            strength = max(0.0, min(1.0, (j / (BH / tile)) * 0.9 + (i / (BW / tile)) * 0.35 - 0.25))
            t.putalpha(int(255 * 0.55 * strength))
            im.alpha_composite(t, (i * tile, j * tile))
    # dark gradient on the left so the text stays readable, and a soft glow behind the character
    shade = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    for x in range(BW):
        a = int(235 * max(0.0, 1 - x / (BW * 0.62)))
        sd.line([(x, 0), (x, BH)], fill=(12, 8, 6, a))
    im.alpha_composite(shade)
    glow = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((BW - 250, 10, BW - 20, BH - 10), fill=accent + (120,))
    im.alpha_composite(glow.filter(ImageFilter.GaussianBlur(40)))
    # character on the right
    side = 176
    ch = character.copy()
    ch.thumbnail((side, side), Image.NEAREST)
    im.alpha_composite(ch, (BW - 200 - (ch.width - side) // 2, (BH - ch.height) // 2))
    # text
    d = ImageDraw.Draw(im)
    d.text((26, 22), title, font=_font("Black", 44), fill=(240, 230, 224, 255))
    d.text((28, 74), subtitle, font=_font("SemiBold", 17), fill=accent + (255,))
    for k, line in enumerate(lines):
        d.text((28, 116 + k * 22), line, font=_font("Regular", 15), fill=(216, 203, 196, 255))
    d.rectangle((28, 103, 28 + 56, 106), fill=accent + (255,))
    return im.convert("RGB")


def character_from_avatar(avatar_fn):
    """Cut the subject out of the 512px avatar (drop the background)."""
    full = avatar_fn()
    bg = background()
    diff = Image.new("L", full.size, 0)
    fp, bp = full.load(), bg.load()
    dp = diff.load()
    for y in range(S):
        for x in range(S):
            a, b = fp[x, y], bp[x, y]
            dp[x, y] = 255 if sum(abs(a[c] - b[c]) for c in range(3)) > 40 else 0
    diff = diff.filter(ImageFilter.MaxFilter(3))
    sub = Image.new("RGBA", full.size, (0, 0, 0, 0))
    sub.paste(full, (0, 0), diff)
    return sub.crop(sub.getbbox())


def banners():
    specs = {
        "magma": ("MAGMA", "Magma Linux community bot",
                  ["Builds the server · posts releases", "/download  /status  /store  /faq"],
                  magma_bot, (255, 106, 0)),
        "magma-sentinel": ("SENTINEL", "Magma Linux guardian",
                           ["Verification · anti-spam · anti-raid", "Keeps the Magma server safe"],
                           sentinel, (255, 176, 32)),
    }
    for name, (title, sub, lines, fn, accent) in specs.items():
        char = character_from_avatar(fn)
        frames = [banner_frame(f, title, sub, lines, char, accent) for f in range(pixel.FRAMES)]
        frames[0].save(OUT / f"{name}-banner.png")
        frames[0].save(OUT / f"{name}-banner.gif", save_all=True, append_images=frames[1:],
                       duration=120, loop=0, optimize=True)
        print("wrote", OUT / f"{name}-banner.png", "+ .gif")


if __name__ == "__main__" and "--banners" in sys.argv:
    banners()
