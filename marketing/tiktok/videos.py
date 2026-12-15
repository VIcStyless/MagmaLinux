"""The 10 Magma Linux TikTok videos (Spanish and English versions).

    python3 videos.py                 # render everything into ~/Vídeos/MagmaTikTok/<lang>/
    python3 videos.py 03 es           # one video, one language
    python3 videos.py 03 es --preview 0.5,4,9   # PNG frames only (fast check)

Footage comes from the VM recordings in ~/Vídeos/MagmaTikTok/footage (see grec.sh / vrec.sh).
Music is original (music.py), so nothing here is copyrighted by anyone else.
"""
import math
import sys
from pathlib import Path

from PIL import ImageDraw

import compose as C
import scenes as S

FT = Path.home() / "Vídeos" / "MagmaTikTok" / "footage"
OUT = Path.home() / "Vídeos" / "MagmaTikTok"
FULL = (0, 0, 1280, 800)

# beat lengths
PH = 60 / 128          # phonk
TR = 60 / 140          # trap
SW = 60 / 104          # synthwave
LF = 60 / 86           # lo-fi


def f(name):
    return str(FT / name)


def shot(src, at, dur, t0=0.0, speed=1.0, crop=FULL, crop2=None, **kw):
    """A shot; crop2 makes a slow push-in/pan to that rectangle by the end of the shot."""
    kf = [(0, crop)] + ([(dur, crop2)] if crop2 else [])
    return C.Shot(src, at, dur, t0=t0, speed=speed, crop=kf, **kw)


def hook(text, at, dur, **kw):
    kw.setdefault("y", 235)
    kw.setdefault("max_h", 330)
    kw.setdefault("anim", "words")
    return C.Text(text, at, dur, **kw)


def cap(text, at, dur, y=1300, style="pill", **kw):
    kw.setdefault("max_h", 170)
    kw.setdefault("anim", "pop")
    return C.Text(text, at, dur, y=y, style=style, **kw)


def badge(label, at, dur, x=86, y=600, size=120):
    """Big orange numbered circle (pick-your-fighter style)."""
    def ov(img, t):
        if not (at <= t < at + dur):
            return
        u = C.ease(min((t - at) / 0.3, 1), "back")
        r = max(2, int(size / 2 * u))
        d = ImageDraw.Draw(img)
        d.ellipse((x - r - 6, y - r - 6, x + r + 6, y + r + 6), fill=(0, 0, 0, 150))
        d.ellipse((x - r, y - r, x + r, y + r), fill=C.ACCENT + (255,), outline=(255, 230, 200, 255), width=5)
        if u > 0.6:
            fnt = C.font("black", int(size * 0.62))
            d.text((x, y + 2), label, font=fnt, fill=(18, 10, 8, 255), anchor="mm")
    return ov


def timer(segments, label):
    """Speedrun clock: segments = [(out_a, out_b, real_a, real_b)] mapping output time to real time."""
    def ov(img, t):
        for a, b, ra, rb in segments:
            if a <= t < b:
                real = ra + (rb - ra) * (t - a) / (b - a)
                break
        else:
            return
        mm, ss = divmod(int(real), 60)
        blk = C.cached_block(f"⏱️ {label} {mm:02d}:{ss:02d}", "pill-dark", 900, None, None, None)
        img.alpha_composite(blk, ((C.W - blk.width) // 2, 1268))
    return ov


def speed_tag(text, at, dur):
    return C.Text(text, at, dur, y=575, x=860, style="tag", anim="pop", out="none")


def end(lang, at, dur=None, **kw):
    return C.Shot(S.end_card(lang, **kw), at, dur or 2.0, mode="raw", bump=False)


# ------------------------------------------------------------------------------------------------
def v01(lang):
    """Origin story: 'I built my own operating system' — beat-synced montage."""
    T = {"es": dict(hook="Me hice mi *PROPIO* sistema operativo 🌋", head="MAGMA LINUX",
                    caps=["Escritorio propio", "Terminal propia", "Tienda de apps propia", "Modo anónimo con Tor 🧅",
                          "Modo hacker 💀", "Abre .exe de Windows", "Launcher de Minecraft ⛏️", "3 escritorios en 1"]),
         "en": dict(hook="I made my *OWN* operating system 🌋", head="MAGMA LINUX",
                    caps=["My own desktop", "My own terminal", "My own app store", "Tor mode 🧅",
                          "Hacker mode 💀", "Runs Windows .exe", "Minecraft launcher ⛏️", "3 desktops in 1"])}[lang]
    bar = 4 * PH
    d = bar
    shots = [shot(f("b-boot.webm"), 0, d, t0=0.6, crop=(160, 80, 960, 600), crop2=(320, 180, 640, 400))]
    seq = [  # (file, t0, speed, crop)
        ("m-desk-tour2.mp4", 7.9, 1.0, FULL),
        ("m-desk-tour2.mp4", 15.0, 1.0, (180, 120, 920, 575)),
        ("m-store.mp4", 10.2, 1.0, FULL),
        ("m-opsec.mp4", 30.6, 1.0, (0, 0, 1280, 800)),
        ("p-plasma-cyber.webm", 6.3, 1.0, (0, 100, 1040, 650)),
        ("m-wine.mp4", 14.0, 2.2, (330, 180, 620, 388)),
        ("m-vesper2.mp4", 3.6, 1.0, FULL),
        ("h-hypr.mp4", 18.5, 1.0, FULL),
    ]
    texts = [hook(T["hook"], 0, d)]
    for i, (src, t0, sp, cr) in enumerate(seq):
        at = d + i * bar
        shots.append(shot(f(src), at, bar, t0=t0, speed=sp, crop=cr))
        texts.append(cap(T["caps"][i], at + 0.05, bar - 0.1))
    texts.append(C.Text(T["head"], d, 8 * bar, y=300, style="big", anim="pop", out="none"))
    total = d + 8 * bar
    shots.append(end(lang, total, bar))
    v = C.Video("01-mi-propio-sistema", total + bar, ("phonk", [("build", 1), ("drop", 8), ("outro", 1)], 0),
                shots=shots, texts=texts, flashes=[d], glitches=[(d, 0.18)], shakes=[(d, 0.3, 14)],
                sfx=[("whoosh", d - 0.45, 0.5)] + [("tick", d + i * bar, 0.25) for i in range(1, 8)])
    return v


def v02(lang):
    """Before / after (vanilla Arch TTY -> Magma) on the drop."""
    T = {"es": dict(a="Arch Linux recién instalado 😐", w="espera al drop 👀", b="Arch Linux con *Magma* 🔥",
                    c=["Escritorio Magma", "Hyprland", "Todas tus apps", "Pantalla de bloqueo"]),
         "en": dict(a="Arch Linux after install 😐", w="wait for the drop 👀", b="Arch Linux with *Magma* 🔥",
                    c=["Magma Desktop", "Hyprland", "All your apps", "Lock screen"])}[lang]
    bar = 4 * TR
    drop = 2 * bar
    shots = [C.Shot(S.arch_tty, 0, drop, crop=[(0, (0, 0, 640, 400))], bg="black", bump=False)]
    seq = [("m-desk-tour2.mp4", 28.3, (0, 0, 1280, 800)), ("h-hypr.mp4", 8.2, FULL),
           ("m-desk-tour2.mp4", 7.9, FULL), ("m-lock-btop.mp4", 8.2, FULL)]
    texts = [hook(T["a"], 0, drop, anim="pop"), C.Text(T["w"], 1.6, drop - 1.6, y=1330, style="small", anim="slide")]
    for i, (src, t0, cr) in enumerate(seq):
        at = drop + i * bar
        shots.append(shot(f(src), at, bar, t0=t0, crop=cr, crop2=(40, 25, 1200, 750)))
        texts.append(cap(T["c"][i], at + 0.05, bar - 0.1, style="pill-dark"))
    texts.append(C.Text(T["b"], drop, 4 * bar, y=270, style="big", anim="pop", out="none", max_h=300))
    total = drop + 4 * bar
    shots.append(end(lang, total, bar))
    return C.Video("02-antes-despues", total + bar, ("trap", [("build", 2), ("drop", 4), ("outro", 1)], 0),
                   shots=shots, texts=texts, flashes=[drop], glitches=[(drop - 0.12, 0.3)],
                   shakes=[(drop, 0.35, 18)], sfx=[("riser", drop - 1.5, 0.5), ("glitch", drop - 0.1, 0.5)])


def v03(lang):
    """Pick your mode (pick-your-fighter format)."""
    T = {"es": dict(hook="Mi distro tiene 4 modos. ¿Cuál eres tú? 👇", head="ELIGE TU MODO",
                    modes=[("🏠 DIARIO", "Ofimática, correo y multimedia, como Linux Mint"),
                           ("💀 HACKER", "Herramientas de pentesting, como Kali"),
                           ("🎮 GAMING", "Steam, Proton y mi launcher de Minecraft"),
                           ("🪶 LITE", "Ligero, para PCs antiguos")],
                    cta="Comenta tu modo 👇"),
         "en": dict(hook="My distro has 4 modes. Which one are you? 👇", head="PICK YOUR MODE",
                    modes=[("🏠 DAILY", "Office, mail and media, like Linux Mint"),
                           ("💀 HACKER", "Pentesting tools, like Kali"),
                           ("🎮 GAMING", "Steam, Proton and my Minecraft launcher"),
                           ("🪶 LITE", "Lightweight, for old PCs")],
                    cta="Comment your mode 👇")}[lang]
    bar = 4 * TR
    intro = 2 * bar
    seg = 2 * bar
    shots = [shot(f("m-welcome2.mp4"), 0, intro, t0=6.3, crop=(330, 60, 950, 594))]
    seq = [("m-store.mp4", 0.6, FULL), ("p-plasma-cyber.webm", 6.2, (0, 100, 1040, 650)),
           ("m-store.mp4", 9.6, FULL), ("m-btop.mp4", 3.2, FULL)]
    texts = [hook(T["hook"], 0, intro)]
    ovs = []
    for i, (src, t0, cr) in enumerate(seq):
        at = intro + i * seg
        shots.append(shot(f(src), at, seg, t0=t0, crop=cr))
        name, desc = T["modes"][i]
        texts.append(C.Text(name, at, seg, y=330, style="huge", anim="pop", max_h=200))
        texts.append(cap(desc, at + 0.25, seg - 0.3, style="pill"))
        ovs.append(badge(str(i + 1), at, seg))
    texts.append(C.Text(T["head"], intro, 4 * seg, y=215, style="pill-accent", anim="pop", out="none"))
    total = intro + 4 * seg
    shots.append(end(lang, total, 2 * bar, cta=T["cta"]))
    return C.Video("03-elige-tu-modo", total + 2 * bar, ("trap", [("build", 2), ("drop", 8), ("outro", 2)], 0,
                                                         {"bpm": 140}),
                   shots=shots, texts=texts, overlays=ovs, flashes=[intro + i * seg for i in range(4)],
                   sfx=[("whoosh", intro + i * seg - 0.3, 0.45) for i in range(4)])


def v04(lang):
    """Privacy switch: Tor for the whole system with one command (real footage, real Tor check)."""
    T = {"es": dict(h="Mi sistema operativo tiene un *botón* de privacidad 🔒", a="Con 1 comando…",
                    b="…TODO mi tráfico pasa por *Tor* 🧅", c="Comprobado: IsTor = true ✅",
                    d="Privado por defecto. Gratis. Open source."),
         "en": dict(h="My operating system has a privacy *switch* 🔒", a="With 1 command…",
                    b="…ALL my traffic goes through *Tor* 🧅", c="Verified: IsTor = true ✅",
                    d="Private by default. Free. Open source.")}[lang]
    bar = 4 * LF
    shots = [
        shot(f("m-opsec.mp4"), 0, bar, t0=16.0, crop=(0, 84, 690, 340), crop2=(0, 84, 640, 315), yc=880),
        shot(f("m-opsec.mp4"), bar, 2 * bar, t0=21.0, speed=1.75, crop=(0, 440, 780, 172), yc=880),
        shot(f("m-opsec.mp4"), 3 * bar, bar, t0=31.2, crop=(760, 0, 520, 92), crop2=(800, 0, 480, 85), yc=880),
        shot(f("m-opsec.mp4"), 4 * bar, 2 * bar, t0=34.6, speed=1.1, crop=(0, 588, 700, 96), yc=880),
        shot(f("m-opsec.mp4"), 6 * bar, bar, t0=52.0, crop=(760, 0, 520, 92), yc=880),
    ]
    texts = [hook(T["h"], 0, bar), hook(T["a"], bar, 2 * bar, anim="pop"), hook(T["b"], 3 * bar, bar, anim="pop"),
             hook(T["c"], 4 * bar, 2 * bar, anim="pop"), cap(T["d"], 6 * bar, bar)]
    total = 7 * bar
    shots.append(end(lang, total, bar))
    return C.Video("04-boton-de-privacidad-tor", total + bar, ("lofi", [("build", 1), ("drop", 6), ("outro", 1)], 0),
                   shots=shots, texts=texts, bumps_from=99, flashes=[3 * bar], sfx=[("ding", 4 * bar + 0.6, 0.35)])


def v05(lang):
    """Install speedrun with a real-time clock (ISO boot -> installer -> first boot)."""
    T = {"es": dict(h="Speedrun: instalando *mi propia distro* ⏱️", lbl="tiempo real",
                    c=["Arrancar el USB", "Elegir modos y escritorio", "Instalando…", "¡Hecho! Primer arranque",
                       "Primer inicio de sesión"]),
         "en": dict(h="Speedrun: installing *my own distro* ⏱️", lbl="real time",
                    c=["Boot the USB", "Pick modes and desktop", "Installing…", "Done! First boot",
                       "First login"])}[lang]
    bar = 4 * PH
    A, B = f("a-live-install.webm"), f("b-boot.webm")
    inst = (90, 60, 750, 640)
    plan = [  # (src, out_dur, src_from, src_to, crop, caption idx, level)
        (A, 1 * bar, 0.4, 2.6, FULL, 0, False),
        (A, 3 * bar, 52.0, 128.0, inst, 1, False),
        (A, 3 * bar, 128.0, 420.0, inst, 2, False),
        (A, 2 * bar, 420.0, 1250.0, inst, 2, True),
        (B, 1 * bar, 0.4, 6.0, FULL, 3, False),
        (B, 2 * bar, 24.0, 47.0, FULL, 4, False),
    ]
    shots, texts, segs, tags = [], [hook(T["h"], 0, 2 * bar, anim="pop")], [], []
    at = 0.0
    last_cap = None
    for src, dur, a, b, cr, ci, lv in plan:
        sp = (b - a) / dur
        shots.append(C.Shot(src, at, dur, t0=a, speed=sp, crop=[(0, cr)], level=lv, bump=False))
        real_a = a if src == A else 1110 + 20 + a     # the installed system boots after the 1110 s install
        real_b = b if src == A else 1110 + 20 + b
        segs.append((at, at + dur, real_a, real_b))
        tags.append(speed_tag(f"x{round(sp)}", at, dur))
        if ci != last_cap:
            texts.append(cap(T["c"][ci], at + 0.05, dur - 0.1, y=1365, style="pill-dark"))
        last_cap = ci
        at += dur
    total = at
    shots.append(end(lang, total, bar))
    return C.Video("05-speedrun-instalacion", total + bar,
                   ("phonk", [("build", 1), ("drop", 11), ("outro", 1)], 0, {"transpose": -2}),
                   shots=shots, texts=texts + tags, overlays=[timer(segs, T["lbl"])], bumps_from=99,
                   flashes=[bar], sfx=[("whoosh", bar - 0.4, 0.4)])


def v06(lang):
    """Windows .exe on Linux: Minesweeper through Wine (and losing)."""
    T = {"es": dict(h="¿Programas de *Windows* en Linux? 🤔", a="Doble clic en el .exe…", b="…y funciona 😎",
                    c="(sigo siendo malísimo al Buscaminas 💀)"),
         "en": dict(h="*Windows* programs on Linux? 🤔", a="Double-click the .exe…", b="…and it just works 😎",
                    c="(still terrible at Minesweeper 💀)")}[lang]
    bar = 4 * SW
    shots = [
        shot(f("m-wine.mp4"), 0, bar, t0=2.0, crop=(0, 40, 760, 475)),
        shot(f("m-wine.mp4"), bar, 2 * bar, t0=4.6, speed=1.3, crop=(120, 60, 820, 512)),
        shot(f("m-wine.mp4"), 3 * bar, 2 * bar, t0=10.4, speed=2.6, crop=(400, 230, 480, 300), crop2=(470, 250, 340, 255)),
        shot(f("m-wine.mp4"), 5 * bar, bar, t0=23.6, speed=0.02, crop=(470, 250, 340, 255), crop2=(520, 265, 240, 205)),
    ]
    texts = [hook(T["h"], 0, bar, anim="pop"), cap(T["a"], bar, 2 * bar), cap(T["b"], 3 * bar, 2 * bar),
             hook(T["c"], 5 * bar, bar, anim="pop", style="mid")]
    total = 6 * bar
    shots.append(end(lang, total, bar))
    return C.Video("06-exe-de-windows", total + bar, ("synthwave", [("build", 1), ("drop", 6), ("outro", 1)], 0),
                   shots=shots, texts=texts, shakes=[(5 * bar, 0.4, 16)], flashes=[5 * bar],
                   sfx=[("impact", 5 * bar, 0.5)])


def v07(lang):
    """I wrote my own desktop (compositor) in C."""
    T = {"es": dict(h="Escribí casi *3.000 líneas de C* para hacer mi propio escritorio",
                    c=["Lanzador de apps", "Terminal propia", "Ventanas en mosaico", "Escritorios virtuales",
                       "Atajos de teclado", "Pantalla de bloqueo"], head="magma-wm 🔥"),
         "en": dict(h="I wrote almost *3,000 lines of C* to make my own desktop",
                    c=["App launcher", "My own terminal", "Tiling windows", "Workspaces",
                       "Keyboard shortcuts", "Lock screen"], head="magma-wm 🔥")}[lang]
    bar = 4 * PH
    drop = 2 * bar
    shots = [C.Shot(lambda t: S.code_scroll(t, drop), 0, drop, crop=[(0, (0, 0, 1280, 800))], bg="lava", bump=False)]
    seq = [("m-desk-tour2.mp4", 7.6, FULL), ("m-desk-tour2.mp4", 14.6, (180, 120, 920, 575)),
           ("m-desk-tour2.mp4", 26.9, FULL), ("m-desk-tour2.mp4", 33.0, FULL),
           ("m-desk-tour2.mp4", 37.6, FULL), ("m-lock-btop.mp4", 7.4, FULL)]
    texts = [hook(T["h"], 0, drop)]
    for i, (src, t0, cr) in enumerate(seq):
        at = drop + i * bar
        shots.append(shot(f(src), at, bar, t0=t0, crop=cr))
        texts.append(cap(T["c"][i], at + 0.05, bar - 0.1))
    texts.append(C.Text(T["head"], drop, 6 * bar, y=300, style="big", anim="pop", out="none"))
    total = drop + 6 * bar
    shots.append(end(lang, total, bar))
    return C.Video("07-mi-escritorio-en-c", total + bar,
                   ("phonk", [("build", 2), ("drop", 6), ("outro", 1)], 0, {"transpose": 3}),
                   shots=shots, texts=texts, flashes=[drop], glitches=[(drop, 0.2)], shakes=[(drop, 0.3, 14)],
                   sfx=[("glitch", drop - 0.05, 0.4)])


def v08(lang):
    """Try it in your browser (simulator)."""
    T = {"es": dict(h="Prueba mi distro *SIN instalarla* 👇", c=["Directamente en el navegador", "Terminal, modos, Tor…",
                                                                "También en el móvil 📱"],
                    cta="Pruébala en la web 👇"),
         "en": dict(h="Try my distro *WITHOUT installing it* 👇", c=["Right in your browser", "Terminal, modes, Tor…",
                                                                    "Works on your phone too 📱"],
                    cta="Try it on the website 👇")}[lang]
    bar = 4 * SW
    shots = [
        shot(f("m-sim.mp4"), 0, bar, t0=12.4, speed=1.4, crop=(0, 30, 1280, 760)),
        shot(f("m-sim.mp4"), bar, 2 * bar, t0=17.0, speed=2.9, crop=(0, 140, 1280, 600)),
        shot(f("m-sim.mp4"), 3 * bar, 2 * bar, t0=31.5, speed=2.0, crop=(180, 180, 860, 500)),
        shot(f("m-sim.mp4"), 5 * bar, bar, t0=44.5, speed=1.5, crop=(180, 140, 1100, 520)),
    ]
    texts = [hook(T["h"], 0, bar)] + [cap(T["c"][i], (1, 3, 5)[i] * bar, (2, 2, 1)[i] * bar) for i in range(3)]
    total = 6 * bar
    shots.append(end(lang, total, bar, cta=T["cta"], url="vicstyless.github.io/MagmaLinux/try"))
    return C.Video("08-pruebala-en-el-navegador", total + bar,
                   ("synthwave", [("build", 1), ("drop", 6), ("outro", 1)], 0, {"transpose": 2}),
                   shots=shots, texts=texts, flashes=[bar])


def v09(lang):
    """3 desktops — which one do you pick? (comment bait)"""
    T = {"es": dict(h="Mi distro tiene *3 escritorios*. ¿Cuál eliges? 👇",
                    d=[("Magma Desktop", "Hecho por mí desde cero"), ("KDE Plasma", "Clásico, tipo Windows"),
                       ("Hyprland", "Tiling para pros")], cta="Comenta 1, 2 o 3 👇"),
         "en": dict(h="My distro has *3 desktops*. Which one do you pick? 👇",
                    d=[("Magma Desktop", "Made by me from scratch"), ("KDE Plasma", "Classic, Windows-like"),
                       ("Hyprland", "Tiling for pros")], cta="Comment 1, 2 or 3 👇")}[lang]
    bar = 4 * TR
    intro = bar
    seg = 3 * bar
    shots = [shot(f("m-desk-tour2.mp4"), 0, intro, t0=6.0)]
    seq = [("m-desk-tour2.mp4", 26.8, 1.0), ("p-plasma-cyber.webm", 1.5, 1.0), ("h-hypr.mp4", 7.6, 1.0)]
    texts = [hook(T["h"], 0, intro)]
    ovs = []
    for i, (src, t0, sp) in enumerate(seq):
        at = intro + i * seg
        shots.append(shot(f(src), at, seg, t0=t0, speed=sp, crop2=(60, 38, 1160, 725)))
        name, sub = T["d"][i]
        texts.append(C.Text(name, at, seg, y=330, style="big", anim="pop", max_h=170))
        texts.append(cap(sub, at + 0.2, seg - 0.25))
        ovs.append(badge(str(i + 1), at, seg))
    total = intro + 3 * seg
    shots.append(end(lang, total, 2 * bar, cta=T["cta"]))
    return C.Video("09-cual-eliges", total + 2 * bar, ("trap", [("build", 1), ("drop", 9), ("outro", 2)], 0,
                                                        {"transpose": 2}),
                   shots=shots, texts=texts, overlays=ovs, flashes=[intro + i * seg for i in range(3)],
                   sfx=[("whoosh", intro + i * seg - 0.3, 0.45) for i in range(3)])


def v10(lang):
    """5 things my distro can do (#3 is crazy)."""
    T = {"es": dict(h="5 cosas que hace mi distro de Linux (la 3 es una locura) 🤯",
                    items=["Tor para todo el sistema con 1 comando 🧅", "Abre programas de Windows (.exe) 🪟",
                           "Se puede probar en el navegador, sin instalar 🤯",
                           "Tienda con apps de Linux, Flathub, Android y Windows",
                           "Trae mi launcher de Minecraft ⛏️"]),
         "en": dict(h="5 things my Linux distro can do (#3 is crazy) 🤯",
                    items=["System-wide Tor with 1 command 🧅", "Runs Windows programs (.exe) 🪟",
                           "You can try it in your browser, no install 🤯",
                           "App store with Linux, Flathub, Android and Windows apps",
                           "Ships with my Minecraft launcher ⛏️"])}[lang]
    bar = 4 * PH
    seg = 2 * bar
    shots = [shot(f("m-desk-tour2.mp4"), 0, bar, t0=7.7)]
    seq = [("m-opsec.mp4", 24.5, 2.2, (0, 0, 1280, 800)), ("m-wine.mp4", 6.0, 4.4, (120, 40, 900, 562)),
           ("m-sim.mp4", 24.0, 3.2, (0, 30, 1280, 760)), ("m-store.mp4", 0.4, 3.0, FULL),
           ("m-vesper2.mp4", 0.2, 1.5, FULL)]
    texts = [hook(T["h"], 0, bar)]
    ovs = []
    for i, (src, t0, sp, cr) in enumerate(seq):
        at = bar + i * seg
        shots.append(shot(f(src), at, seg, t0=t0, speed=sp, crop=cr))
        texts.append(hook(T["items"][i], at, seg, anim="pop", style="mid", y=300, max_h=260))
        ovs.append(badge(str(i + 1), at, seg, y=590))
    total = bar + 5 * seg
    shots.append(end(lang, total, bar))
    return C.Video("10-cinco-cosas", total + bar,
                   ("phonk", [("build", 1), ("drop", 10), ("outro", 1)], 0, {"transpose": 5}),
                   shots=shots, texts=texts, overlays=ovs, flashes=[bar + i * seg for i in range(5)],
                   sfx=[("whoosh", bar + i * seg - 0.35, 0.4) for i in range(5)])


VIDEOS = [v01, v02, v03, v04, v05, v06, v07, v08, v09, v10]


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    preview = None
    if "--preview" in sys.argv:
        preview = [float(x) for x in sys.argv[sys.argv.index("--preview") + 1].split(",")]
        args = [a for a in args if a != sys.argv[sys.argv.index("--preview") + 1]]
    which = [int(args[0])] if args and args[0] not in ("", "all") else range(1, 11)
    langs = [args[1]] if len(args) > 1 else ["es", "en"]
    for n in which:
        for lang in langs:
            v = VIDEOS[n - 1](lang)
            if preview:
                C.render(v, OUT / "preview" / lang / f"{v.name}.mp4", preview=preview)
            else:
                out = OUT / lang / f"{v.name}.mp4"
                C.render(v, out)
                print("rendered", out, f"{v.duration:.1f}s", flush=True)


if __name__ == "__main__":
    main()
