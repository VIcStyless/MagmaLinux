"""Vertical (1080x1920) video compositor for the Magma Linux TikTok videos.

A video is a list of shots (screen recordings, stills or generated scenes) laid out in a
rounded "panel", plus animated text, beat-synced punches, flashes and glitches, and an
original soundtrack from music.py. Frames are drawn with Pillow/numpy and piped to ffmpeg.
"""
import functools
import math
import subprocess
import wave
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import music

W, H, FPS = 1080, 1920, 30
ACCENT = (255, 122, 26)
GOLD = (255, 196, 64)
WHITE = (255, 255, 255)
INK = (18, 10, 8)

INTER = "/usr/share/fonts/inter/Inter.ttc"
FONT_IDX = {"black": 18, "xbold": 34, "bold": 32, "semibold": 30, "medium": 28}
MONO = "/usr/share/fonts/TTF/JetBrainsMonoNerdFontMono-Bold.ttf"
EMOJI = "/usr/share/fonts/noto/NotoColorEmoji.ttf"
ROOT = Path(__file__).resolve().parent
BRAND = ROOT.parent.parent / "branding" / "generated"


@functools.lru_cache(None)
def font(weight, size):
    if weight == "mono":
        return ImageFont.truetype(MONO, size)
    return ImageFont.truetype(INTER, size, index=FONT_IDX[weight])


@functools.lru_cache(None)
def emoji_img(ch, size):
    f = ImageFont.truetype(EMOJI, 109)
    im = Image.new("RGBA", (160, 160))
    ImageDraw.Draw(im).text((0, 0), ch, font=f, embedded_color=True)
    bb = im.getbbox() or (0, 0, 136, 128)
    im = im.crop(bb)
    h = int(size * 1.0)
    return im.resize((max(1, int(im.width * h / im.height)), h), Image.LANCZOS)


def is_emoji(ch):
    o = ord(ch)
    return o >= 0x1F000 or 0x2600 <= o <= 0x27BF or o in (0x2B50, 0x2B06, 0x2194, 0x23F1, 0x23E9, 0x231B)


def ease(x, kind="out"):
    x = min(max(x, 0.0), 1.0)
    if kind == "out":
        return 1 - (1 - x) ** 3
    if kind == "inout":
        return 3 * x * x - 2 * x * x * x
    if kind == "back":
        c = 1.70158
        return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2
    return x


# ---------------------------------------------------------------- text

def tokens(text):
    """'*two hot* words 🔥' -> [(word, accent?)]; *...* spans may cover several words."""
    out, on = [], False
    for raw in text.split(" "):
        start = raw.startswith("*")
        core = raw.rstrip(".,!?;:…)")
        end = core.endswith("*") and len(core) > 1
        w = raw.replace("*", "")
        acc = on or start
        out.append((w, acc))
        if start and not end:
            on = True
        if end:
            on = False
    return out


def word_img(word, size, weight, color, stroke, stroke_col):
    """One word (may contain emoji) as RGBA."""
    f = font(weight, size)
    parts, buf = [], ""
    for ch in word:
        if is_emoji(ch) or ch == "️":
            if ch == "️":
                continue
            if buf:
                parts.append(("t", buf))
                buf = ""
            parts.append(("e", ch))
        else:
            buf += ch
    if buf:
        parts.append(("t", buf))
    ascent, descent = f.getmetrics()
    hgt = ascent + descent + 2 * stroke
    imgs = []
    for kind, s in parts:
        if kind == "t":
            l, t, r, b = f.getbbox(s, stroke_width=stroke)
            im = Image.new("RGBA", (r - min(l, 0) + 2, hgt))
            ImageDraw.Draw(im).text((-min(l, 0) + 1, stroke), s, font=f, fill=color,
                                    stroke_width=stroke, stroke_fill=stroke_col)
        else:
            e = emoji_img(s, int(size * 0.95))
            im = Image.new("RGBA", (e.width + 6, hgt))
            im.alpha_composite(e, (3, max(0, (hgt - e.height) // 2 - int(size * 0.04))))
        imgs.append(im)
    width = sum(i.width for i in imgs)
    out = Image.new("RGBA", (max(width, 1), hgt))
    x = 0
    for i in imgs:
        out.alpha_composite(i, (x, 0))
        x += i.width
    return out


@dataclass
class TextStyle:
    size: int = 92
    weight: str = "black"
    color: tuple = WHITE
    accent: tuple = ACCENT
    stroke: int = 9
    stroke_col: tuple = (0, 0, 0)
    pill: tuple = None          # background colour (RGBA) -> TikTok "pill" style
    pill_pad: int = 26
    line_gap: float = 1.06
    align: str = "center"
    shadow: bool = True


STYLES = {
    "hook": TextStyle(),
    "big": TextStyle(size=118),
    "huge": TextStyle(size=150),
    "mid": TextStyle(size=70, stroke=7),
    "small": TextStyle(size=52, weight="xbold", stroke=6),
    "pill": TextStyle(size=60, weight="xbold", color=INK, accent=(214, 74, 0), stroke=0,
                      pill=(255, 255, 255, 245), shadow=False),
    "pill-dark": TextStyle(size=56, weight="xbold", color=WHITE, accent=GOLD, stroke=0,
                           pill=(14, 9, 8, 215), shadow=False),
    "pill-accent": TextStyle(size=60, weight="black", color=INK, accent=WHITE, stroke=0,
                             pill=ACCENT + (255,), shadow=False),
    "tag": TextStyle(size=40, weight="xbold", color=INK, accent=INK, stroke=0,
                     pill=GOLD + (255,), pill_pad=16, shadow=False),
    "mono": TextStyle(size=46, weight="mono", color=(240, 230, 224), accent=ACCENT, stroke=0,
                      pill=(10, 6, 5, 225), pill_pad=22, align="left", shadow=False),
}


def layout_words(text, st, max_w):
    """Wrap into lines; returns list of lines, each a list of (img, x) plus line height."""
    space = int(st.size * 0.28)
    lines, cur, cur_w = [], [], 0
    for para in text.split("\n"):
        for w, acc in tokens(para):
            if not w:
                continue
            col = st.accent if acc else st.color
            im = word_img(w, st.size, st.weight, col, st.stroke, st.stroke_col)
            if cur and cur_w + space + im.width > max_w:
                lines.append(cur)
                cur, cur_w = [], 0
            cur.append(im)
            cur_w += (space if len(cur) > 1 else 0) + im.width
        lines.append(cur)
        cur, cur_w = [], 0
    return [ln for ln in lines if ln], space


def text_block(text, style="hook", max_w=940, visible=None, pop=None):
    """Render text to RGBA. visible = number of words shown (rest reserved); pop = (index, scale)."""
    st = STYLES[style] if isinstance(style, str) else style
    lines, space = layout_words(text, st, max_w)
    lh = int(lines[0][0].height * st.line_gap) if lines else 10
    widths = [sum(i.width for i in ln) + space * (len(ln) - 1) for ln in lines]
    bw = max(widths) if widths else 1
    pad = st.pill_pad if st.pill else 0
    out = Image.new("RGBA", (bw + 2 * pad + 40, lh * len(lines) + 2 * pad + 40))
    d = ImageDraw.Draw(out)
    if st.pill:                       # all backgrounds first, so a line never covers the one above
        k = 0
        for li, ln in enumerate(lines):
            lw = widths[li]
            x0 = 20 + pad + (0 if st.align == "left" else (bw - lw) // 2)
            y = 20 + pad + li * lh
            if visible is None or k < visible:
                d.rounded_rectangle((x0 - pad, y - pad // 2, x0 + lw + pad, y + lh + pad // 2),
                                    radius=int(st.size * 0.42), fill=st.pill)
            k += len(ln)
    k = 0
    for li, ln in enumerate(lines):
        lw = widths[li]
        x0 = 20 + pad + (0 if st.align == "left" else (bw - lw) // 2)
        y = 20 + pad + li * lh
        x = x0
        for im in ln:
            if visible is None or k < visible:
                if pop and pop[0] == k and abs(pop[1] - 1) > 1e-3:
                    s = pop[1]
                    sim = im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))), Image.BILINEAR)
                    out.alpha_composite(sim, (max(0, int(x - (sim.width - im.width) / 2)),
                                              max(0, int(y - (sim.height - im.height) / 2))))
                else:
                    out.alpha_composite(im, (x, y))
            x += im.width + space
            k += 1
    if st.shadow:
        a = out.split()[3].filter(ImageFilter.GaussianBlur(10))
        sh = Image.new("RGBA", out.size, (0, 0, 0, 0))
        sh.putalpha(a.point(lambda v: int(v * 0.55)))
        base = Image.new("RGBA", out.size)
        base.alpha_composite(sh, (0, 6))
        base.alpha_composite(out)
        out = base
    return out


@functools.lru_cache(maxsize=512)
def cached_block(text, style, max_w, visible, pop_i, pop_s):
    return text_block(text, style, max_w, visible, (pop_i, pop_s) if pop_i is not None else None)


# ---------------------------------------------------------------- media sources

class Reader:
    """Sequential frames from a video file (speed-adjusted) at FPS, as PIL images."""

    def __init__(self, path, t0, dur, speed=1.0, size=None):
        self.path = str(path)
        info = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                               "stream=width,height", "-of", "csv=p=0", self.path],
                              capture_output=True, text=True).stdout.strip().split(",")
        self.w, self.h = (int(info[0]), int(info[1])) if not size else size
        vf = f"setpts=(PTS-STARTPTS)/{speed},fps={FPS},scale={self.w}:{self.h}"
        self.p = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", f"{t0:.3f}", "-i", self.path,
                                   "-t", f"{dur * speed + 0.5:.3f}", "-vf", vf, "-an",
                                   "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                  stdout=subprocess.PIPE)
        self.last = None

    def next(self):
        n = self.w * self.h * 3
        buf = self.p.stdout.read(n)
        if len(buf) == n:
            self.last = Image.frombuffer("RGB", (self.w, self.h), buf, "raw", "RGB", 0, 1)
        return self.last if self.last is not None else Image.new("RGB", (self.w, self.h))

    def close(self):
        try:
            self.p.stdout.close()
            self.p.kill()
        except Exception:
            pass


@dataclass
class Shot:
    src: object                   # path to video/image, or callable(t) -> PIL image
    at: float                     # start time in the output (s)
    dur: float                    # duration in the output (s)
    t0: float = 0.0               # start time in the source (s)
    speed: float = 1.0
    crop: list = None             # [(t, (x, y, w, h))] keyframes in shot time; None = full frame
    mode: str = "panel"           # panel | full (fills 1080x1920) | raw (callable returns final frame)
    yc: float = 930               # panel centre (px)
    bg: str = "blur"              # blur | lava | black
    radius: int = 34
    width: int = 1040
    max_h: int = 1180
    enter: str = None             # slide | zoom | None
    bump: bool = True             # beat punch-ins on the panel
    level: bool = False           # auto-brighten (undo the VM's screen dimming)


@dataclass
class Text:
    text: str
    at: float
    dur: float
    y: int = 300                  # top of the block
    style: str = "hook"
    anim: str = "pop"             # pop | words | type | slide | none
    max_w: int = 940
    x: int = None                 # left edge (default: centred)
    out: str = "fade"             # fade | none
    rate: float = None            # words or chars per second for words/type
    max_h: int = None             # shrink the font until the block fits this height


@dataclass
class Video:
    name: str
    duration: float
    music: tuple                  # (style, plan, offset_seconds[, bpm])
    shots: list = field(default_factory=list)
    texts: list = field(default_factory=list)
    flashes: list = field(default_factory=list)      # times
    glitches: list = field(default_factory=list)     # (t, dur)
    shakes: list = field(default_factory=list)       # (t, dur, amp)
    sfx: list = field(default_factory=list)          # (name, t, gain)
    bumps_from: float = None      # beat punches start here (s); None = drop
    overlays: list = field(default_factory=list)     # callables(img, t) drawn last


# ---------------------------------------------------------------- backgrounds

_VIGNETTE = None


def vignette():
    global _VIGNETTE
    if _VIGNETTE is None:
        y, x = np.mgrid[0:H // 4, 0:W // 4]
        r = np.sqrt(((x - W / 8) / (W / 8)) ** 2 + ((y - H / 8) / (H / 8)) ** 2)
        a = np.clip((r - 0.75) / 0.7, 0, 1) ** 1.6 * 170
        _VIGNETTE = Image.fromarray(a.astype(np.uint8)).resize((W, H), Image.BILINEAR)
    return _VIGNETTE


@functools.lru_cache(None)
def vignette_rgba():
    v = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    v.putalpha(vignette())
    return v


def lava_bg(t, seed=3):
    """Dark animated lava glow, drawn at low resolution then scaled up."""
    w, h = 108, 192
    y, x = np.mgrid[0:h, 0:w] / np.array([h, w])[:, None, None]
    r = np.random.default_rng(seed)
    acc = np.zeros((h, w))
    for i in range(6):
        cx = r.random() + 0.08 * math.sin(t * (0.3 + 0.1 * i) + i)
        cy = 0.55 + 0.5 * r.random() + 0.05 * math.cos(t * (0.25 + 0.07 * i) + 2 * i)
        rad = 0.18 + 0.15 * r.random()
        acc += np.exp(-(((x - cx) * 1.0) ** 2 + ((y - cy) * 0.56) ** 2) / rad ** 2)
    acc = np.clip(acc / 2.2, 0, 1) ** 1.4
    base = np.stack([14 + 200 * acc, 8 + 70 * acc ** 1.5, 6 + 12 * acc ** 2], -1)
    return Image.fromarray(base.clip(0, 255).astype(np.uint8)).resize((W, H), Image.BICUBIC)


def blur_bg(frame):
    fw, fh = frame.size
    cw = int(fh * 9 / 16)
    c = frame.crop(((fw - cw) // 2, 0, (fw - cw) // 2 + cw, fh)).resize((54, 96), Image.BILINEAR)
    c = c.filter(ImageFilter.GaussianBlur(3)).resize((W, H), Image.BICUBIC)
    arr = np.asarray(c).astype(np.float32) * 0.42
    arr[..., 0] += 10
    return Image.fromarray(arr.clip(0, 255).astype(np.uint8))


@functools.lru_cache(maxsize=8)
def round_mask(w, h, r):
    m = Image.new("L", (w * 2, h * 2), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), radius=r * 2, fill=255)
    return m.resize((w, h), Image.LANCZOS)


@functools.lru_cache(maxsize=8)
def panel_shadow(w, h, r):
    pad = 60
    m = Image.new("L", (w + 2 * pad, h + 2 * pad), 0)
    ImageDraw.Draw(m).rounded_rectangle((pad, pad + 14, pad + w, pad + h + 14), radius=r, fill=200)
    m = m.filter(ImageFilter.GaussianBlur(24))
    s = Image.new("RGBA", m.size, (0, 0, 0, 0))
    s.putalpha(m)
    g = Image.new("L", (w + 2 * pad, h + 2 * pad), 0)
    ImageDraw.Draw(g).rounded_rectangle((pad - 3, pad - 3, pad + w + 3, pad + h + 3), radius=r + 3, fill=120)
    g = g.filter(ImageFilter.GaussianBlur(14))
    glow = Image.new("RGBA", m.size, ACCENT + (0,))
    glow.putalpha(g)
    s.alpha_composite(glow)
    return s, pad


def interp_crop(kf, t):
    if not kf:
        return None
    if t <= kf[0][0]:
        return kf[0][1]
    for (ta, a), (tb, b) in zip(kf, kf[1:]):
        if ta <= t <= tb:
            u = ease((t - ta) / max(tb - ta, 1e-6), "inout")
            return tuple(a[i] + (b[i] - a[i]) * u for i in range(4))
    return kf[-1][1]


# ---------------------------------------------------------------- rendering

def render(video: Video, out_path, preview=None):
    """Render to MP4. preview = list of times -> PNG frames instead (fast check)."""
    style, plan, offset = video.music[:3]
    mkw = video.music[3] if len(video.music) > 3 else {}
    audio, markers, beat = music.make(style, plan, **mkw)
    drop = markers.get("drop", 0) - offset
    bumps_from = video.bumps_from if video.bumps_from is not None else drop

    def bump(t):
        if t < bumps_from:
            return 0.0
        k = (t - bumps_from) / beat
        frac = k - math.floor(k)
        return math.exp(-frac * beat * 14)

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    times = preview if preview is not None else [i / FPS for i in range(int(video.duration * FPS))]
    readers = {}

    def frame_of(shot, t):
        st = t - shot.at
        if callable(shot.src):
            return shot.src(st)
        p = str(shot.src)
        if p.endswith((".png", ".jpg")):
            return still(p)
        if preview is not None:
            return grab(p, shot.t0 + st * shot.speed)
        key = id(shot)
        if key not in readers:
            readers[key] = Reader(p, shot.t0, shot.dur, shot.speed)
        return readers[key].next()

    proc = None
    if preview is None:
        wav_path = out_path.with_suffix(".wav")
        mix_audio(video, audio, offset, wav_path)
        proc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                                 "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(wav_path),
                                 "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                                 "-profile:v", "high", "-c:a", "aac", "-b:a", "192k", "-shortest",
                                 "-movflags", "+faststart", str(out_path)], stdin=subprocess.PIPE)
    done = set()
    for fi, t in enumerate(times):
        shot = next((s for s in video.shots if s.at <= t < s.at + s.dur), video.shots[-1])
        # close readers of finished shots
        for s in video.shots:
            if id(s) in readers and t >= s.at + s.dur and id(s) not in done:
                readers[id(s)].close()
                done.add(id(s))
        src = frame_of(shot, t)
        if shot.level:
            src = autolevel(src)
        img = compose_frame(video, shot, src, t, bump(t) if shot.bump else 0.0)
        if preview is not None:
            img.save(out_path.parent / f"{out_path.stem}-{t:05.2f}.png")
        else:
            proc.stdin.write(img.tobytes())
    for r in readers.values():
        r.close()
    if proc:
        proc.stdin.close()
        proc.wait()
        out_path.with_suffix(".wav").unlink(missing_ok=True)


def autolevel(img):
    arr = np.asarray(img).astype(np.float32)
    hi = np.percentile(arr[::8, ::8], 99.5)
    gain = min(8.0, 235.0 / max(hi, 1.0))
    if gain < 1.15:
        return img
    return Image.fromarray(np.clip(arr * gain, 0, 255).astype(np.uint8))


@functools.lru_cache(maxsize=32)
def still(path):
    return Image.open(path).convert("RGB")


def grab(path, t):
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", path, "-frames:v", "1",
                        "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True)
    import io
    return Image.open(io.BytesIO(r.stdout)).convert("RGB")


def compose_frame(video, shot, src, t, bumpv):
    st = t - shot.at
    if shot.mode == "raw":
        img = src.convert("RGB")
    else:
        crop = interp_crop(shot.crop, st)
        if crop:
            x, y, w, h = crop
            src_c = src.crop((int(x), int(y), int(x + w), int(y + h)))
        else:
            src_c = src
        if shot.mode == "full":
            img = src_c.resize((W, H), Image.LANCZOS) if src_c.size != (W, H) else src_c.copy()
        else:
            if shot.bg == "lava":
                img = lava_bg(t)
            elif shot.bg == "black":
                img = Image.new("RGB", (W, H), (8, 5, 4))
            else:
                img = blur_bg(src)
            pw = shot.width
            ph = int(round(pw * src_c.height / src_c.width))
            if ph > shot.max_h:
                ph = shot.max_h
                pw = int(round(ph * src_c.width / src_c.height))
            s = 1 + 0.035 * bumpv
            if shot.enter and st < 0.45:
                u = ease(st / 0.45, "back" if shot.enter == "zoom" else "out")
                if shot.enter == "zoom":
                    s *= 0.6 + 0.4 * u
            pw2, ph2 = int(pw * s), int(ph * s)
            panel = src_c.resize((pw2, ph2), Image.LANCZOS).convert("RGBA")
            panel.putalpha(round_mask(pw2, ph2, int(shot.radius * s)))
            x0 = (W - pw2) // 2
            y0 = int(shot.yc - ph2 / 2)
            if shot.enter == "slide" and st < 0.45:
                x0 += int((1 - ease(st / 0.45)) * W)
            sh, pad = panel_shadow(pw2, ph2, int(shot.radius * s))
            img = img.convert("RGBA")
            img.alpha_composite(sh, (x0 - pad, y0 - pad))
            img.alpha_composite(panel, (x0, y0))
            img = img.convert("RGB")
    # shake
    for (ts, dur, amp) in video.shakes:
        if ts <= t < ts + dur:
            k = 1 - (t - ts) / dur
            rng = np.random.default_rng(int(t * 1000))
            dx, dy = (rng.random(2) - 0.5) * 2 * amp * k
            img = img.transform(img.size, Image.AFFINE, (1, 0, -dx, 0, 1, -dy), resample=Image.BILINEAR)
    # glitch
    for (tg, dur) in video.glitches:
        if tg <= t < tg + dur:
            img = glitch(img, t)
    img = img.convert("RGBA")
    img.alpha_composite(vignette_rgba())
    # texts
    for tx in video.texts:
        if tx.at <= t < tx.at + tx.dur:
            draw_text(img, tx, t)
    for ov in video.overlays:
        ov(img, t)
    # flash
    for tf in video.flashes:
        if tf <= t < tf + 0.35:
            a = int(255 * math.exp(-(t - tf) * 9) * 0.85)
            img.alpha_composite(Image.new("RGBA", (W, H), (255, 244, 230, a)))
    return img.convert("RGB")


def glitch(img, t):
    arr = np.asarray(img).copy()
    rng = np.random.default_rng(int(t * 997))
    k = int(rng.integers(8, 22))
    arr[..., 0] = np.roll(arr[..., 0], k, axis=1)
    arr[..., 2] = np.roll(arr[..., 2], -k, axis=1)
    for _ in range(6):
        y = int(rng.integers(0, H - 80))
        h = int(rng.integers(10, 70))
        arr[y:y + h] = np.roll(arr[y:y + h], int(rng.integers(-90, 90)), axis=1)
    return Image.fromarray(arr)


def draw_text(img, tx, t):
    lt = t - tx.at
    visible, pop_i, pop_s = None, None, None
    alpha = 1.0
    dy = 0
    scale = 1.0
    if tx.anim == "words":
        n = len([w for w in tx.text.replace("\n", " ").split(" ") if w])
        rate = tx.rate or max(3.0, n / max(tx.dur * 0.5, 0.3))
        visible = min(n, int(lt * rate) + 1)
        since = lt - (visible - 1) / rate
        pop_i = visible - 1
        pop_s = round(1 + 0.28 * math.exp(-since * 16), 2)
        if pop_s <= 1.01:
            pop_i = pop_s = None
    elif tx.anim == "type":
        chars = len(tx.text)
        rate = tx.rate or chars / max(tx.dur * 0.6, 0.2)
        shown = min(chars, int(lt * rate))
        text = tx.text[:shown] + ("▌" if (lt * 2) % 1 < 0.5 or shown < chars else " ")
        blk = text_block(text or "▌", tx.style, tx.max_w)
        place(img, blk, tx, 1.0, 0, 1.0)
        return
    elif tx.anim == "pop":
        u = min(lt / 0.32, 1)
        scale = 0.55 + 0.45 * ease(u, "back")
        alpha = min(1, lt / 0.12)
    elif tx.anim == "slide":
        u = ease(min(lt / 0.35, 1))
        dy = int((1 - u) * 60)
        alpha = u
    if tx.out == "fade" and tx.at + tx.dur - t < 0.18:
        alpha *= max(0, (tx.at + tx.dur - t) / 0.18)
    blk = cached_block(tx.text, fit_style(tx.text, tx.style, tx.max_w, tx.max_h), tx.max_w, visible, pop_i, pop_s)
    place(img, blk, tx, alpha, dy, scale)


@functools.lru_cache(None)
def fit_style(text, style, max_w, max_h):
    """Name of a (possibly smaller) variant of `style` whose block fits max_h."""
    if not max_h:
        return style
    base = STYLES[style]
    size = base.size
    while size > 30:
        name = style if size == base.size else f"{style}@{size}"
        if name not in STYLES:
            from dataclasses import replace
            STYLES[name] = replace(base, size=size,
                                   stroke=max(2, int(base.stroke * size / base.size)) if base.stroke else 0,
                                   pill_pad=max(10, int(base.pill_pad * size / base.size)))
        if text_block(text, name, max_w).height - 40 <= max_h:
            return name
        size = int(size * 0.92)
    return name


def place(img, blk, tx, alpha, dy, scale):
    if scale != 1.0:
        blk = blk.resize((max(1, int(blk.width * scale)), max(1, int(blk.height * scale))), Image.BILINEAR)
    if alpha < 1:
        a = blk.split()[3].point(lambda v: int(v * alpha))
        blk = blk.copy()
        blk.putalpha(a)
    full_h = blk.height / scale
    x = (W - blk.width) // 2 if tx.x is None else tx.x - 20
    y = int(tx.y - 20 + dy + (full_h - blk.height) / 2)
    img.alpha_composite(blk, (int(x), max(0, y)))


# ---------------------------------------------------------------- audio

SFX = {
    "whoosh": lambda: music.whoosh(0.5),
    "whoosh-down": lambda: music.whoosh(0.6, up=False),
    "impact": music.impact,
    "riser": lambda: music.riser(1.5),
    "glitch": music.glitch,
    "tick": music.tick,
    "pop": lambda: music.pluck(music.hz("C6"), 0.12, 6000),
    "ding": lambda: music.bell(music.hz("E6"), 0.8),
}


def mix_audio(video, audio, offset, path):
    sr = music.SR
    n = int(video.duration * sr)
    a = audio[:, int(offset * sr):int(offset * sr) + n]
    if a.shape[1] < n:
        a = np.pad(a, ((0, 0), (0, n - a.shape[1])))
    a = a * 0.8
    for name, t, g in video.sfx:
        x = SFX[name]()
        i = int(t * sr)
        m = min(len(x), n - i)
        if m > 0:
            a[:, i:i + m] += x[:m] * g
    fade = int(0.35 * sr)
    a[:, -fade:] *= np.linspace(1, 0, fade)
    a[:, :int(0.01 * sr)] *= np.linspace(0, 1, int(0.01 * sr))
    # loudness: aim for ~ -11 dBFS RMS, peaks under -1 dBFS
    rms = np.sqrt(np.mean(a ** 2)) + 1e-9
    a *= 10 ** (-11 / 20) / rms
    a = np.tanh(a * 1.2) / np.tanh(1.2)
    a *= 0.89 / max(np.max(np.abs(a)), 1e-9)
    music.write_wav(path, a)
