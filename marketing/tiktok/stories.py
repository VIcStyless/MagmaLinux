"""Vertical 1080x1920 story slides for Magma Linux, from real footage frames.

Usage: python3 stories.py            -> ~/Vídeos/MagmaTikTok/stories/{es,en}/NN-*.png
"""
import pathlib, subprocess, tempfile
from PIL import Image, ImageDraw, ImageFilter
import dataclasses
import compose as C
URL = dataclasses.replace(C.STYLES["pill-accent"], size=44)

ROOT = pathlib.Path.home() / "Vídeos/MagmaTikTok"
FOOT = ROOT / "footage"
REPO = pathlib.Path(__file__).resolve().parents[2]
LOGO = REPO / "docs/assets/magma-logo-512.png"

# (slug, footage, fraction, crop box in 1280x800 or None, ES (title, sub), EN (title, sub))
SLIDES = [
    ("desktop", "m-desk-tour2.mp4", 0.3, (200, 0, 1080, 800),
     ("Mi *propio* escritorio", "Magma Desktop, escrito en C"),
     ("My *own* desktop", "Magma Desktop, written in C")),
    ("hyprland", "h-hypr.mp4", 0.3, (0, 0, 1000, 800),
     ("¿Te va el *tiling*?", "Hyprland con el preset de Magma"),
     ("Into *tiling*?", "Hyprland with the Magma preset")),
    ("privacy", "m-opsec.mp4", 0.99, (0, 80, 700, 320),
     ("Todo por *Tor* con un comando", "magma-opsec anon on"),
     ("Everything through *Tor*, one command", "magma-opsec anon on")),
    ("store", "m-store.mp4", 0.3, (0, 0, 960, 800),
     ("Mi propia *tienda* de apps", "Magma Store"),
     ("My own *app store*", "Magma Store")),
    ("windows", "m-wine.mp4", 0.9, (150, 100, 760, 520),
     ("¿Un *.exe* de Windows?", "Doble clic y funciona"),
     ("A Windows *.exe*?", "Double-click and it runs")),
    ("hacker", "p-plasma-cyber.webm", 0.3, (0, 110, 660, 800),
     ("Modo *hacker*", "Cientos de herramientas de ciberseguridad"),
     ("*Hacker* mode", "Hundreds of security tools")),
    ("vesper", "m-vesper2.mp4", 0.3, (0, 0, 960, 800),
     ("Con mi launcher de *Minecraft*", "Vesper, ya instalado"),
     ("With my *Minecraft* launcher", "Vesper, built in")),
]
END = {
    "es": ("*Pruébala* sin instalar nada", "vicstyless.github.io/MagmaLinux/try", "Gratis y open source"),
    "en": ("*Try it* without installing", "vicstyless.github.io/MagmaLinux/try", "Free and open source"),
}
COVER = {"es": ("Me hice mi propia *distro* de Linux", "Basada en Arch · desliza 👉"),
         "en": ("I made my own Linux *distro*", "Based on Arch · swipe 👉")}


def frame(name, frac):
    src = FOOT / name
    d = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                       "-of", "csv=p=0", str(src)]).decode())
    with tempfile.TemporaryDirectory() as td:
        out = pathlib.Path(td) / "f.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{d * frac:.2f}", "-i", str(src),
                        "-frames:v", "1", str(out)], check=True)
        return Image.open(out).convert("RGB")


def bg(seed):
    img = C.lava_bg(1.7 * seed, seed=seed).convert("RGBA")
    img.alpha_composite(C.vignette_rgba())
    return img


def put(img, blk, cy):
    img.alpha_composite(blk, ((C.W - blk.width) // 2, int(cy - blk.height / 2)))


def panel(img, shot, cy, max_w=980, max_h=900):
    s = min(max_w / shot.width, max_h / shot.height)
    w, h = int(shot.width * s), int(shot.height * s)
    shot = C.autolevel(shot.resize((w, h), Image.LANCZOS))
    r = 28
    sh, pad = C.panel_shadow(w, h, r)
    x, y = (C.W - w) // 2, int(cy - h / 2)
    img.alpha_composite(sh, (x - pad, y - pad))
    img.paste(shot, (x, y), C.round_mask(w, h, r))
    return y, y + h


def logo(img, size, cy):
    lg = Image.open(LOGO).convert("RGBA").resize((size, size), Image.NEAREST)
    glow = Image.new("RGBA", (size * 2, size * 2), C.ACCENT + (0,))
    m = Image.new("L", glow.size, 0)
    ImageDraw.Draw(m).ellipse((size // 4, size // 4, size * 7 // 4, size * 7 // 4), fill=170)
    glow.putalpha(m.filter(ImageFilter.GaussianBlur(size // 4)))
    img.alpha_composite(glow, ((C.W - glow.width) // 2, cy - glow.height // 2))
    img.alpha_composite(lg, ((C.W - size) // 2, cy - size // 2))


def tag(img, n, total):
    put(img, C.text_block(f"MAGMA LINUX · {n}/{total}", "tag", 900), 1700)


def main():
    total = len(SLIDES) + 2
    for lang in ("es", "en"):
        out = ROOT / "stories" / lang
        out.mkdir(parents=True, exist_ok=True)
        for p in out.glob("*.png"):
            p.unlink()
        # cover
        img = bg(1)
        logo(img, 380, 640)
        t = C.text_block(COVER[lang][0], "big", 940)
        put(img, t, 900 + t.height // 2)
        put(img, C.text_block(COVER[lang][1], "pill-dark", 940), 900 + t.height + 90)
        tag(img, 1, total)
        img.convert("RGB").save(out / "01-magma-linux.png")
        for i, (slug, src, frac, crop, es, en) in enumerate(SLIDES, 2):
            title, sub = es if lang == "es" else en
            shot = frame(src, frac)
            if crop:
                shot = shot.crop(crop)
            img = bg(i + 2)
            t = C.text_block(title, "big", 960)
            put(img, t, 260 + t.height // 2)
            top, bot = panel(img, shot, (260 + t.height + 1500) // 2, max_h=1500 - 260 - t.height - 120)
            put(img, C.text_block(sub, "pill", 960), bot + 110)
            tag(img, i, total)
            img.convert("RGB").save(out / f"{i:02d}-{slug}.png")
        # end card
        img = bg(9)
        sim = Image.open(REPO / "docs/assets/screens/simulator.png").convert("RGB")
        put(img, C.text_block(END[lang][0], "big", 960), 450)
        top, bot = panel(img, sim, 960)
        put(img, C.text_block(END[lang][1], URL, 1040), bot + 100)
        put(img, C.text_block(END[lang][2], "small", 960), bot + 230)
        put(img, C.text_block("TikTok *@magma.linux*", "small", 960), bot + 320)
        tag(img, total, total)
        img.convert("RGB").save(out / f"{total:02d}-pruebala.png" if lang == "es" else out / f"{total:02d}-try-it.png")
        print(lang, len(list(out.glob("*.png"))))


if __name__ == "__main__":
    main()
