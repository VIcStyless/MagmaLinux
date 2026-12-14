"""Image cards for Discord: Heat rank cards and welcome cards (Pillow)."""
import io
import random

from PIL import Image, ImageDraw, ImageFont

LAVA = [(40, 14, 8), (78, 24, 8), (140, 40, 6), (200, 70, 0), (255, 106, 0), (255, 150, 30), (255, 200, 80)]
FONT_PATHS = [
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",            # Alpine (font-dejavu)
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",               # Arch
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",   # Debian
]


def font(size):
    for p in FONT_PATHS:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def _background(w, h, seed):
    """Dark card with a field of glowing lava pixels that fades towards the left."""
    rnd = random.Random(seed)
    img = Image.new("RGB", (w, h), (18, 11, 9))
    d = ImageDraw.Draw(img)
    tile = 14
    for y in range(0, h, tile):
        for x in range(0, w, tile):
            heat = (x / w) ** 2.2
            if rnd.random() < heat * 0.9:
                c = LAVA[min(len(LAVA) - 1, int(rnd.random() * heat * len(LAVA) * 1.15))]
                fade = 0.35 + 0.4 * heat
                d.rectangle([x, y, x + tile - 2, y + tile - 2], fill=tuple(int(v * fade) for v in c))
    # dark veil behind the text
    veil = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(veil).rounded_rectangle([16, 16, w - 16, h - 16], 26, fill=(12, 8, 6, 150),
                                           outline=(255, 106, 0, 255), width=3)
    img.paste(veil, (0, 0), veil)
    return img


def _avatar(img, avatar_bytes, box, ring=(255, 106, 0)):
    x, y, size = box
    d = ImageDraw.Draw(img)
    d.ellipse([x - 6, y - 6, x + size + 6, y + size + 6], fill=ring)
    try:
        av = Image.open(io.BytesIO(avatar_bytes)).convert("RGB").resize((size, size))
    except Exception:  # noqa: BLE001 — missing/odd avatar: draw a lava block instead
        av = Image.new("RGB", (size, size), (120, 30, 6))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, size, size], fill=255)
    img.paste(av, (x, y), mask)


def _fit(d, text, size, max_w):
    f = font(size)
    while d.textlength(text, font=f) > max_w and size > 14:
        size -= 2
        f = font(size)
    return f


def rank_card(name, avatar_bytes, level, xp_in, xp_need, rank, total_xp, title=None):
    w, h = 934, 282
    img = _background(w, h, name)
    _avatar(img, avatar_bytes, (52, 56, 170))
    d = ImageDraw.Draw(img)
    d.text((262, 50), name, font=_fit(d, name, 42, 420), fill=(240, 230, 224))
    if title:
        d.text((264, 104), title, font=font(22), fill=(255, 176, 32))
    right = f"RANK #{rank}"
    d.text((w - 52 - d.textlength(right, font=font(26)), 48), right, font=font(26), fill=(168, 150, 142))
    lvl = f"HEAT {level}"
    d.text((w - 52 - d.textlength(lvl, font=font(44)), 84), lvl, font=font(44), fill=(255, 106, 0))
    # progress bar
    x0, y0, x1, y1 = 262, 178, w - 52, 216
    d.rounded_rectangle([x0, y0, x1, y1], 19, fill=(42, 26, 20))
    frac = max(0.0, min(1.0, xp_in / xp_need)) if xp_need else 0
    if frac > 0:
        bar = Image.new("RGB", (x1 - x0, y1 - y0))
        bd = ImageDraw.Draw(bar)
        for i in range(bar.width):
            t = i / bar.width
            bd.line([(i, 0), (i, bar.height)], fill=(255, int(106 + 70 * t), int(32 * t)))
        mask = Image.new("L", bar.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, max(38, int(bar.width * frac)), bar.height], 19, fill=255)
        img.paste(bar, (x0, y0), mask)
    txt = f"{xp_in:,} / {xp_need:,} Heat  ·  {total_xp:,} total"
    d.text((x0 + 4, y1 + 12), txt, font=font(20), fill=(168, 150, 142))
    out = io.BytesIO()
    img.save(out, "PNG")
    out.seek(0)
    return out


def welcome_card(name, avatar_bytes, number, guild_name="Magma Linux"):
    w, h = 934, 282
    img = _background(w, h, name + "welcome")
    _avatar(img, avatar_bytes, (52, 56, 170), ring=(255, 176, 32))
    d = ImageDraw.Draw(img)
    d.text((262, 58), "WELCOME TO", font=font(26), fill=(255, 176, 32))
    d.text((262, 92), guild_name.upper(), font=_fit(d, guild_name.upper(), 52, 600), fill=(255, 106, 0))
    d.text((264, 160), name, font=_fit(d, name, 36, 600), fill=(240, 230, 224))
    d.text((264, 210), f"Member #{number:,} · read #rules, then verify", font=font(20),
           fill=(168, 150, 142))
    out = io.BytesIO()
    img.save(out, "PNG")
    out.seek(0)
    return out


def certificate(name, course, emoji, date):
    w, h = 1000, 620
    img = _background(w, h, name + course)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([40, 40, w - 40, h - 40], 22, outline=(255, 176, 32), width=4)
    def centre(text, y, size, fill):
        f = _fit(d, text, size, w - 160)
        d.text(((w - d.textlength(text, font=f)) / 2, y), text, font=f, fill=fill)
    centre("MAGMA ACADEMY", 80, 30, (255, 176, 32))
    centre("CERTIFICATE OF COMPLETION", 130, 44, (255, 106, 0))
    centre("This certifies that", 220, 24, (168, 150, 142))
    centre(name, 265, 64, (240, 230, 224))
    centre("has completed the course", 360, 24, (168, 150, 142))
    centre(course, 400, 48, (255, 176, 32))
    centre(f"{date}  ·  Magma Linux community", 500, 22, (168, 150, 142))
    out = io.BytesIO()
    img.save(out, "PNG")
    out.seek(0)
    return out
