"""Original, royalty-free music and sound effects for the Magma Linux TikTok videos.

Pure numpy synthesis: no samples, no copyrighted material. Every track is built from
sections (intro / build / drop / outro) so a video can put its big moment on the drop.

    python3 music.py            # renders a preview of every style into ./music/
"""
import math
import wave
from pathlib import Path

import numpy as np

SR = 44100
RNG = np.random.default_rng(7)

NOTE = {n: i for i, n in enumerate("C C# D D# E F F# G G# A A# B".split())}


TRANSPOSE = 0          # semitones, set by make(..., transpose=N) for per-video variety


def hz(name):
    """'F#2' -> frequency (shifted by TRANSPOSE semitones)."""
    n, octv = name[:-1], int(name[-1])
    return 440.0 * 2 ** ((NOTE[n] + 12 * (octv + 1) - 69 + TRANSPOSE) / 12)


def t_of(n):
    return np.arange(n) / SR


# ---------------------------------------------------------------- filters (FFT, zero phase)

def fft_filter(x, lo=None, hi=None, order=2.0):
    """Smooth band filter in the frequency domain. lo = high-pass corner, hi = low-pass corner."""
    n = len(x)
    if n == 0:
        return x
    size = 1 << (n - 1).bit_length()
    X = np.fft.rfft(x, size)
    f = np.fft.rfftfreq(size, 1 / SR)
    g = np.ones_like(f)
    if hi:
        g *= 1 / np.sqrt(1 + (f / hi) ** (2 * order))
    if lo:
        with np.errstate(divide="ignore"):
            g *= 1 / np.sqrt(1 + (lo / np.maximum(f, 1e-3)) ** (2 * order))
    return np.fft.irfft(X * g, size)[:n]


def conv(x, ir):
    n = len(x) + len(ir) - 1
    size = 1 << (n - 1).bit_length()
    return np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[:len(x)]


def reverb_ir(seconds=1.6, bright=6000, seed=1):
    r = np.random.default_rng(seed)
    n = int(SR * seconds)
    t = t_of(n)
    ir = r.standard_normal(n) * np.exp(-t * 6.9 / seconds)
    ir = fft_filter(ir, lo=150, hi=bright)
    ir[: int(SR * 0.012)] *= np.linspace(0, 1, int(SR * 0.012))
    return ir / np.sqrt(np.sum(ir ** 2))


IR_L, IR_R = reverb_ir(seed=1), reverb_ir(seed=2)


def reverb(x, mix=0.25, ir=(None, None)):
    il = IR_L if ir[0] is None else ir[0]
    ir_ = IR_R if ir[1] is None else ir[1]
    return np.stack([x * (1 - mix) + conv(x, il) * mix, x * (1 - mix) + conv(x, ir_) * mix])


# ---------------------------------------------------------------- oscillators

def additive(f0, n, shape="saw", cutoff=None, t=None):
    """Band-limited saw/square by summing harmonics. cutoff may be an array (time-varying
    low-pass applied per harmonic), which makes plucks and filter sweeps cheap."""
    t = t_of(n) if t is None else t
    out = np.zeros(n)
    kmax = int(min(18000, SR / 2 - 500) / f0)
    for k in range(1, max(kmax, 1) + 1):
        if shape == "square" and k % 2 == 0:
            continue
        a = 1.0 / k
        if cutoff is not None:
            a = a / np.sqrt(1 + (k * f0 / cutoff) ** 4)
        out += a * np.sin(2 * np.pi * k * f0 * t + k * 0.37)
    return out


def supersaw(f0, n, voices=5, detune=0.012, cutoff=3000):
    out = np.zeros(n)
    for v in range(voices):
        d = 1 + detune * (v - (voices - 1) / 2) / ((voices - 1) / 2 or 1)
        out += additive(f0 * d, n, cutoff=cutoff)
    return out / voices


def adsr(n, a=0.005, d=0.1, s=0.7, r=0.1):
    e = np.ones(n) * s
    na, nd, nr = int(a * SR), int(d * SR), int(r * SR)
    na = min(na, n)
    e[:na] = np.linspace(0, 1, na, endpoint=False)
    nd = min(nd, max(n - na, 0))
    e[na:na + nd] = np.linspace(1, s, nd, endpoint=False)
    nr = min(nr, n)
    if nr:
        e[-nr:] *= np.linspace(1, 0, nr)
    return e


# ---------------------------------------------------------------- drums & instruments

def kick808(f=hz("F#1"), dur=0.9, drive=2.4, punch=170):
    n = int(dur * SR)
    t = t_of(n)
    fr = f + (punch - f) * np.exp(-t * 32)
    x = np.sin(2 * np.pi * np.cumsum(fr) / SR) * np.exp(-t * (2.2 / dur))
    x = np.tanh(drive * x) / np.tanh(drive)
    click = fft_filter(RNG.standard_normal(n) * np.exp(-t * 400), lo=1500) * 0.25
    x = x + click
    x[-200:] *= np.linspace(1, 0, 200)
    return x


def kick_punch(dur=0.35):
    n = int(dur * SR)
    t = t_of(n)
    fr = 50 + 140 * np.exp(-t * 45)
    x = np.sin(2 * np.pi * np.cumsum(fr) / SR) * np.exp(-t * 11)
    x = np.tanh(1.8 * x)
    return x + fft_filter(RNG.standard_normal(n) * np.exp(-t * 500), lo=2000) * 0.2


def clap(dur=0.45):
    n = int(dur * SR)
    t = t_of(n)
    env = np.zeros(n)
    for off in (0.0, 0.011, 0.022, 0.031):
        i = int(off * SR)
        env[i:] += np.exp(-t[: n - i] * 90)
    env += 0.5 * np.exp(-t * 14)
    x = fft_filter(RNG.standard_normal(n), lo=900, hi=5200) * env
    return x / np.max(np.abs(x))


def snare(dur=0.35):
    n = int(dur * SR)
    t = t_of(n)
    tone = np.sin(2 * np.pi * 190 * t) * np.exp(-t * 30) * 0.6
    noise = fft_filter(RNG.standard_normal(n), lo=1200, hi=9000) * np.exp(-t * 17)
    x = tone + noise
    return x / np.max(np.abs(x))


def hat(open_=False, dur=None):
    dur = dur or (0.35 if open_ else 0.06)
    n = int(dur * SR)
    t = t_of(n)
    x = fft_filter(RNG.standard_normal(n), lo=7000) * np.exp(-t * (11 if open_ else 75))
    return x / (np.max(np.abs(x)) + 1e-9)


def cowbell(f=hz("F#5"), dur=0.32):
    """Phonk cowbell: two detuned pulse tones (TR-808 style), band-passed and hard."""
    n = int(dur * SR)
    t = t_of(n)
    x = additive(f, n, "square") + 0.8 * additive(f * 1.4836, n, "square")
    x = fft_filter(x, lo=600, hi=4200)
    env = 0.35 * np.exp(-t * 60) + 0.65 * np.exp(-t * 9)
    x = np.tanh(2.0 * x * env / (np.max(np.abs(x)) + 1e-9))
    return x


def pluck(f, dur=0.35, bright=4500):
    n = int(dur * SR)
    t = t_of(n)
    cutoff = 250 + bright * np.exp(-t * 16)
    x = additive(f, n, "saw", cutoff=cutoff) + 0.5 * additive(f * 1.004, n, "saw", cutoff=cutoff)
    return x * adsr(n, 0.002, dur * 0.6, 0.25, 0.05)


def bell(f, dur=0.9):
    """FM bell / e-piano tine."""
    n = int(dur * SR)
    t = t_of(n)
    idx = 2.2 * np.exp(-t * 7)
    x = np.sin(2 * np.pi * f * t + idx * np.sin(2 * np.pi * f * 3.5 * t))
    x += 0.35 * np.sin(2 * np.pi * f * 2 * t) * np.exp(-t * 4)
    return x * np.exp(-t * 3.2) * adsr(n, 0.002, 0.05, 1, 0.08)


def epiano(f, dur=1.2):
    n = int(dur * SR)
    t = t_of(n)
    idx = 1.4 * np.exp(-t * 5)
    x = np.sin(2 * np.pi * f * t + idx * np.sin(2 * np.pi * f * t))
    x += 0.15 * np.sin(2 * np.pi * f * 4.01 * t) * np.exp(-t * 9)
    trem = 1 + 0.06 * np.sin(2 * np.pi * 4.5 * t)
    return x * trem * np.exp(-t * 1.6) * adsr(n, 0.004, 0.1, 1, 0.15)


def pad(freqs, dur, cutoff=1800):
    n = int(dur * SR)
    x = sum(supersaw(f, n, voices=4, detune=0.01, cutoff=cutoff) for f in freqs)
    return x / len(freqs) * adsr(n, min(0.35, dur / 3), 0.2, 0.85, min(0.5, dur / 3))


def bass_saw(f, dur, cutoff=700):
    n = int(dur * SR)
    t = t_of(n)
    c = 180 + cutoff * np.exp(-t * 9)
    x = additive(f, n, cutoff=c) + 0.6 * np.sin(2 * np.pi * f * t)
    return np.tanh(1.5 * x) * adsr(n, 0.003, 0.08, 0.8, 0.03)


def sub808(f, dur, glide_from=None):
    n = int(dur * SR)
    t = t_of(n)
    fr = np.full(n, f)
    if glide_from:
        g = int(min(0.09, dur / 2) * SR)
        fr[:g] = np.geomspace(glide_from, f, g)
    x = np.sin(2 * np.pi * np.cumsum(fr) / SR)
    x = np.tanh(2.2 * x) / np.tanh(2.2)
    return x * adsr(n, 0.004, 0.2, 0.75, 0.05)


# ---------------------------------------------------------------- sound effects

def riser(dur=2.0, f0=180, f1=2400):
    n = int(dur * SR)
    t = t_of(n)
    fr = np.geomspace(f0, f1, n)
    tone = sum(np.sin(2 * np.pi * np.cumsum(fr * m) / SR) / m for m in (1, 2, 3))
    noise = RNG.standard_normal(n)
    # cheap time-varying high-pass: blend increasingly differentiated noise
    hp = np.diff(noise, prepend=0)
    nz = noise * (1 - t / dur) + hp * (t / dur)
    ramp = (t / dur) ** 2.2
    x = 0.45 * tone * ramp + 0.35 * nz * ramp
    x *= 1 + 0.25 * np.sin(2 * np.pi * (4 + 12 * t / dur) * t)
    return x / np.max(np.abs(x))


def impact(dur=1.8):
    n = int(dur * SR)
    t = t_of(n)
    boom = np.sin(2 * np.pi * np.cumsum(30 + 60 * np.exp(-t * 6)) / SR) * np.exp(-t * 2.4)
    crash = fft_filter(RNG.standard_normal(n), lo=300, hi=7000) * np.exp(-t * 5)
    x = np.tanh(2 * boom) + 0.35 * crash
    return x / np.max(np.abs(x))


def whoosh(dur=0.55, up=True):
    n = int(dur * SR)
    t = t_of(n)
    noise = RNG.standard_normal(n)
    out = np.empty(n)
    y = 0.0
    for i in range(n):           # sweeping one-pole low-pass
        p = t[i] / dur if up else 1 - t[i] / dur
        a = 0.02 + 0.5 * p
        y += a * (noise[i] - y)
        out[i] = y
    env = np.sin(np.pi * t / dur) ** 2
    x = out * env
    return x / np.max(np.abs(x))


def glitch(dur=0.25):
    n = int(dur * SR)
    t = t_of(n)
    sq = np.sign(np.sin(2 * np.pi * 220 * t * (1 + 3 * (t / dur))))
    x = sq * (RNG.random(n) > 0.4) * np.exp(-t * 6)
    return fft_filter(x, hi=6000) * 0.7


def tick(dur=0.03):
    n = int(dur * SR)
    t = t_of(n)
    return fft_filter(RNG.standard_normal(n), lo=2500) * np.exp(-t * 300)


# ---------------------------------------------------------------- arrangement helpers

class Track:
    """A stereo buffer with bpm-aware placement."""

    def __init__(self, bpm, seconds):
        self.bpm = bpm
        self.beat = 60.0 / bpm
        self.n = int(seconds * SR) + SR * 3
        self.bus = {k: np.zeros((2, self.n)) for k in ("drums", "bass", "music", "fx")}
        self.kicks = []

    def put(self, x, at, bus="music", gain=1.0, pan=0.0):
        i = int(at * SR)
        if i >= self.n or i < 0:
            return
        if x.ndim == 1:
            l, r = math.cos((pan + 1) * math.pi / 4), math.sin((pan + 1) * math.pi / 4)
            x = np.stack([x * l * 1.414, x * r * 1.414])
        m = min(x.shape[1], self.n - i)
        self.bus[bus][:, i:i + m] += x[:, :m] * gain

    def step(self, bar, s, steps=16):
        return (bar * 4 + s * 4 / steps) * self.beat

    def render(self, seconds, duck=0.55, master=0.9):
        # sidechain: duck bass + music after each kick
        env = np.ones(self.n)
        rel = int(self.beat * 0.55 * SR)
        shape = 1 - duck * np.exp(-np.linspace(0, 5, rel))
        for k in self.kicks:
            i = int(k * SR)
            if i < self.n:
                m = min(rel, self.n - i)
                env[i:i + m] = np.minimum(env[i:i + m], shape[:m])
        mix = self.bus["drums"] + (self.bus["bass"] + self.bus["music"]) * env + self.bus["fx"]
        mix = mix[:, : int(seconds * SR)]
        mix = np.tanh(mix * 1.1) / np.tanh(1.1)
        peak = np.max(np.abs(mix)) + 1e-9
        mix = mix / peak * master
        fade = int(0.6 * SR)
        mix[:, -fade:] *= np.linspace(1, 0, fade) ** 1.5
        return mix


def write_wav(path, stereo):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (np.clip(stereo.T, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data.tobytes())


# ---------------------------------------------------------------- styles
# Each style takes a plan: list of (section, bars). Returns (audio, markers) where markers maps
# section name -> start time in seconds (so videos can cut on the drop).

PHONK_BELL = ["F#5", "F#5", "A5", "F#5", "C#6", "B5", "A5", "F#5",
              "F#5", "F#5", "A5", "B5", "A5", "F#5", "E5", "C#5"]
PHONK_RHY = [1, 0, 1, 0, 1, 0, 1, 1, 0, 1, 0, 1, 1, 0, 1, 0]
PHONK_ROOTS = ["F#1", "F#1", "D1", "E1"]


def style_phonk(plan, bpm=128):
    total_bars = sum(b for _, b in plan)
    T = Track(bpm, total_bars * 4 * 60 / bpm)
    markers, bar = {}, 0
    bells = {n: cowbell(hz(n)) for n in set(PHONK_BELL)}
    bells_wet = {n: reverb(np.concatenate([b, np.zeros(SR // 2)]), 0.22) for n, b in bells.items()}
    cl, hc, ho = clap(), hat(), hat(True)
    clap_wet = reverb(np.concatenate([cl, np.zeros(SR // 2)]), 0.25)
    for sec, bars in plan:
        markers.setdefault(sec, T.step(bar, 0))
        for b in range(bars):
            gb = bar + b
            root = PHONK_ROOTS[gb % 4]
            for s in range(16):
                at = T.step(gb, s)
                note_i = (gb % 2) * 8 + s // 2
                if sec in ("intro", "build", "drop", "drop2") and PHONK_RHY[s] and s % 2 == 0 or (sec in ("drop", "drop2") and PHONK_RHY[s]):
                    g = 0.5 if sec == "intro" else 0.42
                    x = bells_wet[PHONK_BELL[note_i % 16]]
                    if sec == "intro":
                        x = np.stack([fft_filter(c, hi=2200) for c in x])
                    T.put(x, at, "music", g)
                if sec in ("drop", "drop2"):
                    if s in (0, 7, 10):
                        T.put(kick808(hz(root), dur=0.55 if s != 10 else 0.4), at, "drums", 0.95)
                        T.kicks.append(at)
                    if s in (4, 12):
                        T.put(clap_wet, at, "drums", 0.55)
                    if s % 2 == 0 or (b % 2 == 1 and s >= 12):
                        T.put(hc, at, "drums", 0.16 if s % 4 else 0.22, pan=0.3)
                    if s == 14:
                        T.put(ho, at, "drums", 0.12, pan=-0.3)
                elif sec == "build":
                    if s % 4 == 0:
                        T.put(kick_punch(), at, "drums", 0.6)
                    rate = 4 if b < bars - 1 else (2 if s < 8 else 1)
                    if s % rate == 0:
                        T.put(snare(), at, "drums", 0.12 + 0.28 * (b * 16 + s) / (bars * 16))
                elif sec == "outro" and s == 0 and b == 0:
                    T.put(kick808(hz(root), dur=1.6), at, "drums", 0.9)
        if sec == "build":
            dur = bars * 4 * T.beat
            T.put(riser(dur), markers[sec], "fx", 0.35)
        if sec in ("drop", "drop2"):
            T.put(impact(), markers[sec], "fx", 0.45)
        bar += bars
    return T, markers


def style_synthwave(plan, bpm=104):
    total_bars = sum(b for _, b in plan)
    T = Track(bpm, total_bars * 4 * 60 / bpm)
    chords = [("A2", ["A3", "C4", "E4"]), ("F2", ["F3", "A3", "C4"]),
              ("C3", ["G3", "C4", "E4"]), ("G2", ["G3", "B3", "D4"])]
    arp_pat = [0, 1, 2, 1, 2, 0, 1, 2]
    markers, bar = {}, 0
    sn, hc = snare(0.5), hat()
    for sec, bars in plan:
        markers.setdefault(sec, T.step(bar, 0))
        for b in range(bars):
            gb = bar + b
            root, ch = chords[gb % 4]
            bar_t = T.step(gb, 0)
            bar_len = 4 * T.beat
            p = pad([hz(n) for n in ch], bar_len + 0.3, cutoff=1400 if sec == "intro" else 2600)
            T.put(reverb(p, 0.3), bar_t, "music", 0.45 if sec == "intro" else 0.30)
            if sec != "intro":
                for s in range(8):
                    T.put(bass_saw(hz(root), T.beat / 2 * 0.9), T.step(gb, s, 8), "bass", 0.42)
            if sec in ("drop", "drop2", "build"):
                for s in range(16):
                    n = ch[arp_pat[s % 8]]
                    f = hz(n) * (2 if s % 8 >= 4 else 1)
                    T.put(reverb(pluck(f, 0.22, 3800), 0.2), T.step(gb, s), "music", 0.17,
                          pan=-0.4 if s % 2 else 0.4)
            if sec in ("drop", "drop2"):
                for s in range(4):
                    T.put(kick_punch(), T.step(gb, s, 4), "drums", 0.8)
                    T.kicks.append(T.step(gb, s, 4))
                for s in (1, 3):
                    T.put(reverb(sn, 0.35), T.step(gb, s, 4), "drums", 0.35)
                for s in range(8):
                    T.put(hc, T.step(gb, s, 8), "drums", 0.17 if s % 2 else 0.11, pan=0.25 if s % 2 else -0.25)
        if sec == "build":
            T.put(riser(bars * 4 * T.beat), markers[sec], "fx", 0.25)
        if sec in ("drop", "drop2"):
            T.put(impact(), markers[sec], "fx", 0.35)
        bar += bars
    return T, markers


def style_trap(plan, bpm=140):
    total_bars = sum(b for _, b in plan)
    T = Track(bpm, total_bars * 4 * 60 / bpm)
    mel = ["D#5", "F#5", "A#5", "G#5", "F#5", "D#5", "C#5", "D#5"]
    roots = ["D#1", "D#1", "B0", "C#1"]
    markers, bar = {}, 0
    cl, hc, ho = clap(), hat(), hat(True)
    for sec, bars in plan:
        markers.setdefault(sec, T.step(bar, 0))
        for b in range(bars):
            gb = bar + b
            for s in range(8):
                f = hz(mel[s])
                T.put(reverb(bell(f, 0.6), 0.3), T.step(gb, s, 8), "music",
                      0.18 if sec == "intro" else 0.22, pan=-0.2 if s % 2 else 0.2)
            if sec in ("drop", "drop2"):
                r = roots[gb % 4]
                T.put(sub808(hz(r), 4 * T.beat * 0.95, glide_from=hz(r) * 1.5 if gb % 2 else None),
                      T.step(gb, 0), "bass", 0.75)
                for s in (0, 6, 9):
                    T.put(kick_punch(), T.step(gb, s), "drums", 0.7)
                    T.kicks.append(T.step(gb, s))
                T.put(cl, T.step(gb, 8), "drums", 0.55)
                for s in range(16):
                    roll = (b % 2 == 1 and s >= 12)
                    if roll:
                        for k in range(3):
                            T.put(hc, T.step(gb, s) + k * T.beat / 12, "drums", 0.12, pan=0.3)
                    else:
                        T.put(hc, T.step(gb, s), "drums", 0.14 if s % 2 else 0.2, pan=0.3)
                T.put(ho, T.step(gb, 14), "drums", 0.1, pan=-0.3)
            elif sec == "build":
                for s in range(0, 16, 2 if b < bars - 1 else 1):
                    T.put(snare(), T.step(gb, s), "drums", 0.1 + 0.25 * s / 16)
        if sec == "build":
            T.put(riser(bars * 4 * T.beat), markers[sec], "fx", 0.35)
        if sec in ("drop", "drop2"):
            T.put(impact(), markers[sec], "fx", 0.5)
        bar += bars
    return T, markers


def style_lofi(plan, bpm=86):
    total_bars = sum(b for _, b in plan)
    T = Track(bpm, total_bars * 4 * 60 / bpm)
    chords = [["D3", "F3", "A3", "C4"], ["G2", "B3", "D4", "F4"],
              ["C3", "E3", "G3", "B3"], ["A2", "C4", "E4", "G4"]]
    markers, bar = {}, 0
    sn, hc = snare(0.3), hat()
    for sec, bars in plan:
        markers.setdefault(sec, T.step(bar, 0))
        for b in range(bars):
            gb = bar + b
            ch = chords[gb % 4]
            for i, n in enumerate(ch):
                T.put(reverb(epiano(hz(n), 4 * T.beat), 0.3), T.step(gb, 0) + i * 0.012, "music", 0.32,
                      pan=(i - 1.5) * 0.25)
            if sec != "intro":
                T.put(sub808(hz(ch[0]) / 2, 2 * T.beat * 0.9), T.step(gb, 0), "bass", 0.2)
                T.put(sub808(hz(ch[0]) / 2, T.beat * 0.9), T.step(gb, 2.5, 4), "bass", 0.17)
            if sec != "intro":
                for s in (0, 2.5):
                    T.put(kick_punch(), T.step(gb, s, 4), "drums", 0.55)
                    T.kicks.append(T.step(gb, s, 4))
                for s in (1, 3):
                    T.put(fft_filter(sn, hi=5000), T.step(gb, s, 4), "drums", 0.25)
                for s in range(8):
                    swing = T.beat / 2 * 0.14 if s % 2 else 0
                    T.put(hc, T.step(gb, s, 8) + swing, "drums", 0.07, pan=0.2)
        bar += bars
    # vinyl crackle
    n = T.n
    crackle = (RNG.random(n) > 0.9993) * RNG.standard_normal(n) * 0.6
    hiss = fft_filter(RNG.standard_normal(n), lo=3000) * 0.006
    T.bus["fx"] += np.stack([crackle + hiss, np.roll(crackle, 37) + hiss])
    return T, markers


STYLES = {"phonk": style_phonk, "synthwave": style_synthwave, "trap": style_trap, "lofi": style_lofi}


def make(style, plan, seconds=None, transpose=0, **kw):
    global TRANSPOSE
    TRANSPOSE = transpose
    T, markers = STYLES[style](plan, **kw)
    TRANSPOSE = 0
    total = sum(b for _, b in plan) * 4 * T.beat
    audio = T.render(seconds or total)
    return audio, markers, T.beat


if __name__ == "__main__":
    out = Path(__file__).with_name("music")
    for st in STYLES:
        audio, mk, beat = make(st, [("intro", 2), ("build", 2), ("drop", 6), ("outro", 1)])
        write_wav(out / f"preview-{st}.wav", audio)
        print(st, {k: round(v, 2) for k, v in mk.items()}, f"{audio.shape[1] / SR:.1f}s")
