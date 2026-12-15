"""Generated (non-recorded) sources: code scroll, a vanilla Arch TTY, end cards."""
import functools
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import compose as C

SRC_W, SRC_H = 1280, 800
REPO = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------- code scroll (magma-wm.c)

TOKEN_COL = {
    "Keyword": (255, 122, 26), "Keyword.Type": (255, 176, 32), "Name.Function": (130, 200, 255),
    "Literal.String": (152, 220, 120), "Comment": (110, 96, 90), "Literal.Number": (220, 160, 255),
    "Comment.Preproc": (255, 92, 92), "Name.Builtin": (255, 176, 32), "Operator": (230, 210, 200),
}


def _col(ttype):
    s = str(ttype).replace("Token.", "")
    while s:
        if s in TOKEN_COL:
            return TOKEN_COL[s]
        s = s.rpartition(".")[0]
    return (232, 222, 214)


@functools.lru_cache(None)
def code_lines():
    from pygments import lex
    from pygments.lexers import CLexer
    src = (REPO / "packages/magma-wm/magma-wm.c").read_text()
    lines, cur = [], []
    for ttype, val in lex(src, CLexer()):
        parts = val.split("\n")
        for i, p in enumerate(parts):
            if i:
                lines.append(cur)
                cur = []
            if p:
                cur.append((p.replace("\t", "    "), _col(ttype)))
    lines.append(cur)
    return lines


@functools.lru_cache(maxsize=256)
def code_line_img(i, size=21):
    f = C.font("mono", size)
    im = Image.new("RGB", (SRC_W, int(size * 1.45)), (16, 11, 10))
    d = ImageDraw.Draw(im)
    d.text((14, 2), f"{i + 1:5d}", font=f, fill=(90, 72, 66))
    x = 100
    for txt, col in code_lines()[i]:
        d.text((x, 2), txt, font=f, fill=col)
        x += f.getlength(txt)
    return im


def code_scroll(t, dur=4.0):
    """Scrolls the whole of magma-wm.c in `dur` seconds, accelerating."""
    lines = code_lines()
    lh = code_line_img(0).height
    total = len(lines)
    u = min(max(t / dur, 0), 1)
    pos = (u ** 2.2) * (total - SRC_H // lh) * lh
    first = int(pos // lh)
    off = int(pos - first * lh)
    im = Image.new("RGB", (SRC_W, SRC_H), (16, 11, 10))
    y = -off
    i = first
    while y < SRC_H and i < total:
        im.paste(code_line_img(i), (0, y))
        y += lh
        i += 1
    # editor chrome
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, SRC_W, 34), fill=(28, 19, 16))
    d.text((16, 6), "magma-wm.c  —  Magma Desktop compositor (C, wlroots)", font=C.font("mono", 18),
           fill=(240, 200, 170))
    d.text((SRC_W - 230, 6), f"line {min(total, first + 1):,}/{total:,}", font=C.font("mono", 18),
           fill=(255, 122, 26))
    if 0.2 < u < 0.98:     # vertical motion blur when scrolling fast
        k = int(min(14, 40 * (u ** 1.6)))
        if k > 1:
            arr = np.asarray(im).astype(np.float32)
            acc = arr.copy()
            for s in range(1, k, 2):
                acc += np.roll(arr, s, axis=0)
            im = Image.fromarray((acc / (1 + len(range(1, k, 2)))).astype(np.uint8))
    return im


# ---------------------------------------------------------------- vanilla Arch TTY ("before")

def arch_tty(t):
    im = Image.new("RGB", (SRC_W, SRC_H), (0, 0, 0))
    d = ImageDraw.Draw(im)
    f = C.font("mono", 22)
    d.text((12, 14), "Arch Linux 6.18.2-arch1-1 (tty1)", font=f, fill=(190, 190, 190))
    d.text((12, 64), "archlinux login: ", font=f, fill=(190, 190, 190))
    if (t * 2) % 1 < 0.55:
        x = 12 + f.getlength("archlinux login: ")
        d.rectangle((x, 66, x + 12, 90), fill=(190, 190, 190))
    return im


# ---------------------------------------------------------------- end card

@functools.lru_cache(None)
def logo(size):
    im = Image.open(C.BRAND / "magma-logo-512.png").convert("RGBA")
    return im.resize((size, size), Image.NEAREST)


@functools.lru_cache(None)
def logo_glow(size):
    lg = logo(size)
    pad = size // 2
    g = Image.new("RGBA", (size + 2 * pad, size + 2 * pad))
    a = Image.new("L", g.size, 0)
    a.paste(lg.split()[3], (pad, pad))
    a = a.filter(ImageFilter.GaussianBlur(size // 6))
    glow = Image.new("RGBA", g.size, C.ACCENT + (0,))
    glow.putalpha(a.point(lambda v: int(min(255, v * 1.3))))
    g.alpha_composite(glow)
    return g, pad


def end_card(lang, cta=None, sub=None, url="vicstyless.github.io/MagmaLinux"):
    T = {"es": ("Gratis · Open source · Basada en Arch", "Link en la bio 👇", "Busca «Magma Linux» en GitHub"),
         "en": ("Free · Open source · Arch-based", "Link in bio 👇", "Search \"Magma Linux\" on GitHub")}[lang]
    sub = sub or T[0]
    cta = cta or T[1]

    def frame(t):
        img = C.lava_bg(t + 10).convert("RGBA")
        u = C.ease(min(t / 0.5, 1), "back")
        full = 380
        size = max(8, int(full * (0.5 + 0.5 * u)))
        g, pad = logo_glow(size)
        bob = int(8 * math.sin(t * 3))
        y0 = 360 + bob + (full - size) // 2
        img.alpha_composite(g, ((C.W - g.width) // 2, y0 - pad))
        img.alpha_composite(logo(size), ((C.W - size) // 2, y0))
        if t > 0.25:
            C.draw_text(img, C.Text("MAGMA *LINUX*", 0.25, 99, y=800, style="big", anim="pop", max_w=1000), t)
        if t > 0.5:
            C.draw_text(img, C.Text(sub, 0.5, 99, y=960, style="small", anim="slide", max_w=1000, max_h=70), t)
        if t > 0.8:
            C.draw_text(img, C.Text(cta, 0.8, 99, y=1075, style="pill-accent", anim="pop"), t)
        if t > 1.1:
            C.draw_text(img, C.Text(url, 1.1, 99, y=1210, style="pill-dark", anim="slide", max_w=1000), t)
        return img.convert("RGB")
    return frame
