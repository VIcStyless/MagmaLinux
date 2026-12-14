#!/usr/bin/env python3
"""Render the Magma Linux trailer (1920x1080, 30 fps, ~70 s) with PIL + ffmpeg.

    python3 scripts/make-trailer.py [--preview]     -> docs/assets/trailer.mp4 + trailer-poster.jpg

Scenes use the real screenshots in docs/assets/screens/ (missing ones fall
back to a wallpaper). The soundtrack is synthesized by ffmpeg, so there are
no third-party audio rights involved.
"""
import math
import os
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "branding"))
import pixel  # noqa: E402

W, H, FPS = 1920, 1080, 30
PREVIEW = "--preview" in sys.argv
if PREVIEW:
    W, H = 960, 540
SCREENS = ROOT / "docs/assets/screens"
WALL = ROOT / "branding/generated"
OUT = ROOT / "docs/assets/trailer.mp4"
LAVA, HOT, FG, MUTED = (255, 106, 0), (255, 176, 32), (240, 230, 224), (168, 150, 142)


def font(weight, size):
    size = int(size * W / 1920)
    path = "/usr/share/fonts/inter/Inter.ttc"
    want = {"black": "Black", "bold": "Bold", "semibold": "SemiBold", "regular": "Regular"}[weight]
    for i in range(40):
        try:
            f = ImageFont.truetype(path, size, index=i)
        except OSError:
            break
        fam, style = f.getname()
        if fam == "Inter" and style == want:
            return f
    return ImageFont.truetype("DejaVuSans-Bold.ttf" if weight != "regular" else "DejaVuSans.ttf", size)


F_HUGE, F_BIG, F_MID, F_SMALL = font("black", 150), font("bold", 74), font("semibold", 40), font("regular", 32)


def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def load(name, fallback="wallpaper-magma.png"):
    p = SCREENS / name
    if not p.exists():
        p = WALL / fallback
    return Image.open(p).convert("RGB")


def cover(img, w, h):
    s = max(w / img.width, h / img.height)
    img = img.resize((math.ceil(img.width * s), math.ceil(img.height * s)), Image.LANCZOS)
    x, y = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((x, y, x + w, y + h))


def text_center(d, y, s, f, fill, alpha=1.0):
    fill = tuple(int(c * alpha) for c in fill)
    w = d.textlength(s, font=f)
    d.text(((W - w) / 2, y), s, font=f, fill=fill)


def logo(frame, size):
    return pixel.image(frame % pixel.FRAMES, 1).resize((size, size), Image.NEAREST)


def glow_bg():
    bg = Image.new("RGB", (W, H), (10, 7, 6))
    g = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(g)
    r = int(H * 0.32)
    d.ellipse((W / 2 - r, H * 0.42 - r, W / 2 + r, H * 0.42 + r), fill=(120, 40, 0))
    return Image.blend(bg, g.filter(ImageFilter.GaussianBlur(H * 0.12)), 0.9)


BG = None


# ------------------------------------------------------------------ scenes
# each scene: (duration seconds, draw(frame_index_in_scene, t in [0,1]) -> Image)

def scene_intro(i, t):
    img = BG.copy()
    d = ImageDraw.Draw(img)
    a = ease(t * 2.2)
    size = int(H * (0.30 + 0.04 * ease(t)))
    lg = logo(i // 3, size)
    if a < 1:
        lg = Image.blend(Image.new("RGB", lg.size, (10, 7, 6)), lg, a)
    img.paste(lg, ((W - size) // 2, int(H * 0.40 - size / 2)))
    ta = ease((t - 0.35) * 3)
    text_center(d, H * 0.64, "MAGMA", F_HUGE, FG, ta)
    text_center(d, H * 0.80, "L  I  N  U  X", F_MID, LAVA, ta)
    return img


def scene_tagline(lines):
    def draw(i, t):
        img = BG.copy()
        d = ImageDraw.Draw(img)
        size = int(H * 0.14)
        img.paste(logo(i // 3, size), ((W - size) // 2, int(H * 0.16)))
        for k, (s, f, c) in enumerate(lines):
            a = ease((t - 0.08 - k * 0.12) * 4) * (1 - ease((t - 0.9) * 10))
            text_center(d, H * (0.42 + k * 0.12), s, f, c, a)
        return img
    return draw


def scene_shot(name, title, sub, fallback="wallpaper-magma.png", zoom=(1.0, 1.08), pan=(0.5, 0.5)):
    src = load(name, fallback)

    def draw(i, t):
        z = zoom[0] + (zoom[1] - zoom[0]) * t
        cw, ch = int(W / z), int(H / z)
        base = cover(src, W, H) if src.size != (W, H) else src
        x = int((W - cw) * pan[0])
        y = int((H - ch) * pan[1])
        img = base.crop((x, y, x + cw, y + ch)).resize((W, H), Image.LANCZOS)
        # caption panel
        panel = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        pd = ImageDraw.Draw(panel)
        a = ease(t * 5) * (1 - ease((t - 0.92) * 12))
        pd.rectangle((0, H * 0.74, W, H), fill=(8, 5, 4, int(215 * a)))
        pd.rectangle((W * 0.05, H * 0.79, W * 0.05 + W * 0.004, H * 0.93), fill=LAVA + (int(255 * a),))
        img = Image.alpha_composite(img.convert("RGBA"), panel).convert("RGB")
        d = ImageDraw.Draw(img)
        d.text((W * 0.07, H * 0.78), title, font=F_BIG, fill=tuple(int(c * a) for c in FG))
        d.text((W * 0.07, H * 0.875), sub, font=F_SMALL, fill=tuple(int(c * a) for c in HOT))
        return img
    return draw


def scene_cards(title, cards):
    """Big feature cards with icons drawn as text glyph boxes."""
    def draw(i, t):
        img = BG.copy()
        d = ImageDraw.Draw(img)
        text_center(d, H * 0.12, title, F_BIG, FG, ease(t * 4))
        n = len(cards)
        cw, gap = W * 0.26, W * 0.03
        x0 = (W - (n * cw + (n - 1) * gap)) / 2
        for k, (head, lines) in enumerate(cards):
            a = ease((t - 0.1 - k * 0.1) * 4)
            x = x0 + k * (cw + gap)
            y = H * (0.32 + 0.04 * (1 - a))
            d.rounded_rectangle((x, y, x + cw, y + H * 0.36), radius=int(H * 0.03),
                                fill=tuple(int(c * a) for c in (30, 20, 16)),
                                outline=tuple(int(c * a) for c in LAVA), width=max(2, W // 640))
            d.text((x + cw * 0.08, y + H * 0.05), head, font=F_MID, fill=tuple(int(c * a) for c in HOT))
            for j, ln in enumerate(lines):
                d.text((x + cw * 0.08, y + H * (0.15 + j * 0.07)), ln, font=F_SMALL,
                       fill=tuple(int(c * a) for c in FG))
        return img
    return draw


def scene_outro(i, t):
    img = BG.copy()
    d = ImageDraw.Draw(img)
    size = int(H * 0.26)
    img.paste(logo(i // 3, size), ((W - size) // 2, int(H * 0.12)))
    a = ease(t * 3)
    text_center(d, H * 0.44, "MAGMA LINUX", F_BIG, FG, a)
    text_center(d, H * 0.56, "Free. Fast. Private. Yours.", F_MID, HOT, ease((t - 0.15) * 3))
    text_center(d, H * 0.70, "vicstyless.github.io/MagmaLinux", F_MID, FG, ease((t - 0.3) * 3))
    fade = 1 - ease((t - 0.85) * 7)
    if fade < 1:
        img = Image.blend(Image.new("RGB", img.size, (0, 0, 0)), img, fade)
    return img


def scenes():
    return [
        (5.0, scene_intro),
        (4.5, scene_tagline([("Arch Linux at its core.", F_BIG, FG),
                             ("CachyOS speed in every package.", F_BIG, FG),
                             ("Privacy switched on from the first boot.", F_BIG, LAVA)])),
        (5.0, scene_shot("magma-desktop.png", "Magma Desktop", "Our own shell — top bar, dock and launcher on Hyprland",
                         "wallpaper-MagmaEmbers.png")),
        (5.0, scene_shot("launcher.png", "Every app, one keystroke", "Press SUPER and type", "wallpaper-MagmaPixelField.png",
                         zoom=(1.06, 1.0))),
        (5.0, scene_shot("plasma.png", "Or KDE Plasma", "A familiar desktop in Magma Dark", "wallpaper-magma.png")),
        (5.0, scene_shot("store.png", "Magma Store", "Arch · CachyOS · Flathub · Android · Windows", "wallpaper-MagmaLavaFlow.png")),
        (5.0, scene_shot("terminal.png", "Magma Terminal", "Our own terminal — tabs, drop-down mode, OPSEC badge",
                         "wallpaper-MagmaVolcano.png", pan=(0.3, 0.4))),
        (5.5, scene_cards("Private by default", [
            ("Encrypted", ["DNS-over-TLS", "Random MAC", "Hardened kernel"]),
            ("Anonymous", ["Whole system via Tor", "magma-opsec anon on", "UDP & IPv6 blocked"]),
            ("Locked down", ["Firewall + AppArmor", "VPN kill switch", "Signed updates"]),
        ])),
        (5.0, scene_shot("installer-modes.png", "Modes for everything", "Daily · Android & Windows · Cyber · Gaming · Lite",
                         "wallpaper-magma.png")),
        (5.0, scene_shot("security-menu.png", "Kali-style security toolkit", "Nmap · Metasploit · Wireshark · Ghidra · BlackArch",
                         "wallpaper-MagmaPixelField.png")),
        (5.5, scene_cards("Run anything", [
            ("Android", ["Waydroid, native", "Double-click any .apk", "F-Droid in the Store"]),
            ("Windows", ["Wine + Proton", "Double-click any .exe", "Games via umu/Proton"]),
            ("Windows VM", ["Win 10 LTSC, unattended", "GPU passthrough", "VFIO, near native"]),
        ])),
        (5.0, scene_shot("vesper.png", "Vesper Launcher, built in", "Minecraft with Microsoft sign-in, GameMode and tuned Java",
                         "wallpaper-MagmaVolcano.png")),
        (6.0, scene_outro),
    ]


def main():
    global BG
    BG = glow_bg()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    total = sum(d for d, _ in scenes())
    audio = OUT.with_suffix(".wav")
    # ambient drone (A1 + E2 + A2 with slow tremolo) + soft lava-rumble noise, faded in/out
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"aevalsrc='0.22*sin(2*PI*55*t)*(0.75+0.25*sin(2*PI*0.11*t))"
                    f"+0.14*sin(2*PI*82.41*t)*(0.7+0.3*sin(2*PI*0.07*t+1))"
                    f"+0.08*sin(2*PI*110*t)*(0.6+0.4*sin(2*PI*0.05*t+2))"
                    f"+0.05*sin(2*PI*164.81*t)*(0.5+0.5*sin(2*PI*0.031*t))':s=48000:d={total}",
                    "-f", "lavfi", "-i", f"anoisesrc=color=brown:amplitude=0.05:d={total}",
                    "-filter_complex", f"[1]lowpass=f=300[n];[0][n]amix=inputs=2:weights='1 0.6',"
                    f"afade=t=in:d=3,afade=t=out:st={total - 4}:d=4,aecho=0.8:0.6:600:0.25,volume=1.6",
                    str(audio)], check=True)
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(audio),
                           "-c:v", "libx264", "-preset", "slow" if not PREVIEW else "veryfast",
                           "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                           "-movflags", "+faststart", "-shortest", str(OUT)], stdin=subprocess.PIPE)
    prev_last = None
    poster = None
    for n, (dur, draw) in enumerate(scenes()):
        frames = int(dur * FPS)
        for i in range(frames):
            img = draw(i, i / max(1, frames - 1))
            # 0.4 s crossfade from the previous scene
            if prev_last is not None and i < int(0.4 * FPS):
                img = Image.blend(prev_last, img, (i + 1) / (0.4 * FPS))
            ff.stdin.write(img.tobytes())
            if n == 0 and i == frames - 1:
                poster = img
        prev_last = img
        print(f"scene {n + 1} done", flush=True)
    ff.stdin.close()
    ff.wait()
    audio.unlink(missing_ok=True)
    if poster:
        poster.save(OUT.with_name("trailer-poster.jpg"), quality=88)
    print(f"wrote {OUT} ({total:.0f} s)")


if __name__ == "__main__":
    main()
