// Magma simulator UI — a simulated Magma Desktop in the browser.
"use strict";
(async function () {
  const $ = (s, el = document) => el.querySelector(s);
  const el = (tag, attrs = {}, html = "") => {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "class") e.className = v; else if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else e.setAttribute(k, v);
    }
    if (html) e.innerHTML = html;
    return e;
  };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const DISCORD = "https://discord.gg/7Z6QDQkqsU";

  const data = await (await fetch("commands.json")).json();
  const user = (localStorage.getItem("magma-sim-user") || "you").replace(/[^a-z0-9_-]/gi, "").slice(0, 16) || "you";
  const sim = new MagmaSim(data, user);
  let catalog = null;

  // ------------------------------------------------------------ boot
  const bootLines = [
    "linux: Loading kernel 'boot():/magma/linux-cachyos/vmlinuz'...",
    "linux: Loading module 'boot():/magma/linux-cachyos/initramfs'...",
    "[    0.000000] Linux version 7.3.8-1-cachyos (BORE scheduler)",
    "[    0.412871] Kernel command line: lsm=landlock,lockdown,yama,integrity,apparmor,bpf init_on_free=1 ...",
    "[    1.204556] AppArmor: AppArmor initialized",
    "[  OK  ] Started Magma OPSEC: re-arm the VPN kill switch.",
    "[  OK  ] Started Uncomplicated firewall.",
    "[  OK  ] Started Network Name Resolution (DNS-over-TLS).",
    "[  OK  ] Started Network Manager (random MAC).",
    "[  OK  ] Reached target Graphical Interface.",
    "[  OK  ] Started Simple Desktop Display Manager.",
    "Starting Magma Desktop…",
  ];
  // Deep links: #run=cmd1;cmd2  #app=store  #fast (skip the boot log)
  const hash = new URLSearchParams(location.hash.slice(1));
  const deepRun = (hash.get("run") || "").split(";").map((c) => c.trim()).filter(Boolean).slice(0, 8);
  const deepApp = hash.get("app");
  const fast = hash.has("fast") || deepRun.length > 0 || !!deepApp;

  async function boot() {
    if (fast) {
      $("#boot").classList.add("hidden");
      $("#desktop").classList.remove("hidden");
      startDesktop();
      return;
    }
    $("#boot-menu").classList.add("hidden");
    const log = $("#boot-log");
    log.classList.remove("hidden");
    for (const l of bootLines) {
      log.innerHTML += l.replace("[  OK  ]", '[  <span class="ok">OK</span>  ]') + "\n";
      await sleep(l.startsWith("[  OK") ? 160 : 260);
    }
    await sleep(300);
    $("#boot").classList.add("hidden");
    $("#desktop").classList.remove("hidden");
    startDesktop();
  }
  $("#boot-start").addEventListener("click", boot);
  document.addEventListener("keydown", (e) => {
    if (!$("#boot").classList.contains("hidden") && e.key === "Enter" && !$("#boot-menu").classList.contains("hidden")) boot();
  });

  // ------------------------------------------------------------ desktop shell
  const APPS = {
    terminal: { name: "Magma Terminal", icon: '<img src="../assets/icons/magma-terminal.png" class="pixel" alt="">', w: 820, h: 500, open: openTerminal },
    store: { name: "Magma Store", icon: '<img src="../assets/icons/magma-store.png" class="pixel" alt="">', w: 900, h: 580, open: openStore },
    welcome: { name: "Welcome", icon: '<img src="../assets/magma-logo-64.png" class="pixel" alt="">', w: 860, h: 560, open: openWelcome },
    vesper: { name: "Vesper", icon: "⛏️", w: 900, h: 560, open: openVesper },
    settings: { name: "Settings", icon: "⚙️", w: 720, h: 520, open: openSettings },
    installer: { name: "Install Magma Linux", icon: "💿", w: 860, h: 560, open: openInstaller },
  };
  const DOCK = ["terminal", "store", "welcome", "vesper", "settings", "installer"];
  const running = {};
  let z = 10;

  function startDesktop() {
    const dock = $("#dock");
    for (const id of DOCK) {
      const b = el("button", { title: APPS[id].name, onclick: () => launch(id) }, APPS[id].icon);
      b.dataset.app = id;
      dock.append(b);
    }
    $("#bar-logo").addEventListener("click", toggleLauncher);
    $("#chip-opsec").addEventListener("click", () => { launch("terminal"); typeInTerminal("magma-opsec status"); });
    $("#bar-power").addEventListener("click", powerMenu);
    setInterval(clock, 1000); clock();
    refreshBar();
    if (deepRun.length) {
      launch("terminal");
      (async () => { for (const c of deepRun) { await sleep(150); await termApi.exec(c); } })();
    } else if (deepApp && APPS[deepApp]) {
      launch(deepApp);
    } else {
      launch("welcome");
      toast("Welcome to the Magma simulator", "Everything here is simulated — try the terminal, the store and the installer.");
    }
  }
  function clock() {
    const d = new Date();
    $("#bar-clock").textContent = d.toLocaleDateString("en-GB", { weekday: "short", day: "2-digit", month: "short" }) +
      "  " + d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  }
  function refreshBar() {
    const c = $("#chip-opsec");
    c.textContent = "🛡 " + sim.summary();
    c.classList.toggle("tor", sim.s.anon);
    for (const b of document.querySelectorAll("#dock button")) b.classList.toggle("running", !!running[b.dataset.app]);
  }
  function toast(title, text) {
    const t = el("div", { class: "toast" }, `<b>${title}</b>${text}`);
    $("#toasts").append(t);
    setTimeout(() => t.remove(), 5200);
  }

  function launch(id) {
    $("#launcher").classList.add("hidden");
    if (running[id]) { focus(running[id]); return running[id]; }
    const app = APPS[id];
    const n = Object.keys(running).length;
    const vw = innerWidth, vh = innerHeight;
    const w = Math.min(app.w, vw - 16), h = Math.min(app.h, vh - 130);
    const win = el("div", { class: "win" });
    win.style.cssText = `width:${w}px;height:${h}px;left:${Math.max(8, (vw - w) / 2 + n * 28 - 40)}px;top:${Math.max(42, (vh - h) / 2 - 30 + n * 24)}px`;
    const bar = el("div", { class: "titlebar" }, `<span>${app.name}</span>`);
    const close = el("button", { class: "close", title: "Close", onclick: () => closeWin(id) }, "✕");
    bar.append(close);
    const body = el("div", { class: "win-body" });
    win.append(bar, body);
    $("#windows").append(win);
    drag(win, bar);
    bar.addEventListener("dblclick", () => win.classList.toggle("max"));
    win.addEventListener("mousedown", () => focus(win));
    win.dataset.app = id;
    running[id] = win;
    focus(win);
    app.open(body, win);
    refreshBar();
    return win;
  }
  function closeWin(id) {
    running[id]?.remove();
    delete running[id];
    refreshBar();
    $("#bar-title").textContent = "";
  }
  function focus(win) {
    document.querySelectorAll(".win").forEach((w) => w.classList.remove("focused"));
    win.classList.add("focused");
    win.style.zIndex = ++z;
    $("#bar-title").textContent = APPS[win.dataset.app].name;
  }
  function drag(win, handle) {
    let sx, sy, ox, oy;
    handle.addEventListener("pointerdown", (e) => {
      if (e.target.closest("button")) return;
      sx = e.clientX; sy = e.clientY; ox = win.offsetLeft; oy = win.offsetTop;
      handle.setPointerCapture(e.pointerId);
      const move = (ev) => { win.style.left = ox + ev.clientX - sx + "px"; win.style.top = Math.max(36, oy + ev.clientY - sy) + "px"; };
      const up = () => { handle.removeEventListener("pointermove", move); handle.removeEventListener("pointerup", up); };
      handle.addEventListener("pointermove", move);
      handle.addEventListener("pointerup", up);
    });
  }

  // launcher
  function toggleLauncher() {
    const l = $("#launcher");
    l.classList.toggle("hidden");
    if (!l.classList.contains("hidden")) { $("#launcher-search").value = ""; fillLauncher(); $("#launcher-search").focus(); }
  }
  function fillLauncher() {
    const q = $("#launcher-search").value.toLowerCase();
    const g = $("#launcher-grid");
    g.innerHTML = "";
    Object.entries(APPS).filter(([, a]) => a.name.toLowerCase().includes(q)).forEach(([id, a], i) => {
      const b = el("button", { class: i === 0 ? "sel" : "", onclick: () => launch(id) }, `<span class="ico">${a.icon}</span>${a.name}`);
      b.dataset.app = id;
      g.append(b);
    });
  }
  $("#launcher-search").addEventListener("input", fillLauncher);
  $("#launcher-search").addEventListener("keydown", (e) => {
    if (e.key === "Escape") $("#launcher").classList.add("hidden");
    if (e.key === "Enter") { const s = $("#launcher-grid .sel"); if (s) launch(s.dataset.app); }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") $("#launcher").classList.add("hidden");
    if (e.altKey && e.key.toLowerCase() === "t") launch("terminal");
  });

  function powerMenu() {
    if (confirm("Restart the simulation? (resets Tor, modes and installed apps)")) {
      sim.reset();
      Object.keys(running).forEach(closeWin);
      refreshBar();
      toast("Simulation restarted", "Everything is back to a fresh install.");
      launch("welcome");
    }
  }

  // ------------------------------------------------------------ terminal
  let termApi = null;
  function openTerminal(body) {
    const t = el("div", { class: "term" });
    body.append(t);
    const history = [];
    let hIdx = 0;
    const promptHtml = () => `<span class="prompt">┌──(<b>${user}</b>@<b>magma</b>)-[~]${sim.s.anon ? ' <b>[tor]</b>' : ""}\n└─<b>❯</b> </span>`;
    const print = (html) => { t.insertBefore(el("div", {}, html), inputLine); t.scrollTop = t.scrollHeight; };
    const inputLine = el("div");
    const input = el("input", { spellcheck: "false", autocomplete: "off", "aria-label": "terminal input" });
    const pr = el("span");
    inputLine.append(pr, input);
    t.append(inputLine);
    const setPrompt = () => { pr.innerHTML = promptHtml(); };
    setPrompt();
    print(ansiToHtml(sim.run("fastfetch").out) + "\n" + ansiToHtml(`\x1b[2mType \x1b[0m\x1b[38;2;255;106;0mhelp\x1b[0m\x1b[2m to see what you can try.\x1b[0m`) + "\n");
    t.addEventListener("click", () => input.focus());
    async function exec(cmd) {
      print(promptHtml() + escapeHtml(cmd));
      if (cmd.trim()) { history.push(cmd); hIdx = history.length; }
      const c = cmd.trim();
      if (c === "clear") { t.querySelectorAll("div:not(:last-child)").forEach((d) => d !== inputLine && d.remove()); return; }
      if (c === "history") { print(history.map((h, i) => `${String(i + 1).padStart(4)}  ${escapeHtml(h)}`).join("\n")); return; }
      if (c === "date") { print(new Date().toString()); return; }
      if (c.startsWith("echo ")) { print(escapeHtml(c.slice(5))); return; }
      if (c === "exit") { closeWin("terminal"); return; }
      if (c.startsWith("magma-store") || c === "magma-welcome" || c === "vesper") {
        launch(c === "vesper" ? "vesper" : c === "magma-welcome" ? "welcome" : "store"); return;
      }
      const r = sim.run(c);
      if (r.delay) {
        input.disabled = true;
        const busy = el("div", { class: "busy" });
        t.insertBefore(busy, inputLine);
        await sleep(Math.min(r.delay, 2500));
        busy.remove();
        input.disabled = false;
      }
      if (r.out) print(ansiToHtml(r.out));
      setPrompt();
      refreshBar();
      input.focus();
      if (/anon on/.test(c)) toast("Anonymous mode on", "All traffic is routed through Tor (simulated).");
      if (/enable (\w+)/.test(c) && r.out.includes("enabled")) toast("Mode enabled", c.split(" ").pop());
    }
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") { const v = input.value; input.value = ""; exec(v); }
      else if (e.key === "ArrowUp") { if (hIdx > 0) input.value = history[--hIdx]; e.preventDefault(); }
      else if (e.key === "ArrowDown") { input.value = hIdx < history.length - 1 ? history[++hIdx] : (hIdx = history.length, ""); e.preventDefault(); }
      else if (e.key === "Tab") {
        e.preventDefault();
        const opts = sim.completions(input.value);
        if (opts.length === 1) input.value = opts[0] + " ";
        else if (opts.length > 1) print(opts.join("   "));
      } else if (e.key === "l" && e.ctrlKey) { e.preventDefault(); exec("clear"); }
    });
    setTimeout(() => input.focus(), 50);
    termApi = { exec };
  }
  function typeInTerminal(cmd) {
    setTimeout(() => termApi && termApi.exec(cmd), 120);
  }
  function escapeHtml(s) { return s.replace(/&/g, "&amp;").replace(/</g, "&lt;"); }

  // ------------------------------------------------------------ store
  async function openStore(body) {
    if (!catalog) catalog = await (await fetch("../store/catalog.json")).json();
    const app = el("div", { class: "app" });
    const side = el("div", { class: "side" }, "<h3>Magma Store</h3>");
    const main = el("div", { class: "main" });
    app.append(side, main);
    body.append(app);
    const pages = ["Featured", "Installed", ...catalog.categories];
    const SRC = { pacman: "Magma · Arch · CachyOS", flatpak: "Flathub", android: "Android (F-Droid)", windows: "Windows" };
    function show(page) {
      side.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.textContent === page));
      const apps = catalog.apps.filter((a) =>
        page === "Featured" ? a.featured : page === "Installed" ? sim.s.installed.includes(a.source.id) : a.category === page);
      main.innerHTML = `<h1>${page}</h1><div class="muted">${apps.length} apps · simulated installs</div>`;
      const cards = el("div", { class: "cards" });
      for (const a of apps) {
        const inst = sim.s.installed.includes(a.source.id);
        const c = el("div", { class: "card" }, `<div class="name">${a.name}</div><div class="src">● ${SRC[a.source.type]}</div><div class="muted">${a.summary}</div>`);
        const prog = el("div", { class: "progress hidden" }, "<i></i>");
        const btn = el("button", { class: "btn " + (inst ? "" : "primary") }, inst ? "Remove" : "Install");
        btn.addEventListener("click", async () => {
          if (inst) { sim.s.installed = sim.s.installed.filter((x) => x !== a.source.id); show(page); return; }
          if (a.source.type === "android" && !sim.s.modes.includes("compat")) {
            toast("Android apps need a mode", "Enable it in the terminal: sudo magma-mode enable compat"); return;
          }
          btn.disabled = true; btn.textContent = "Installing…"; prog.classList.remove("hidden");
          for (let p = 0; p <= 100; p += 10) { prog.firstChild.style.width = p + "%"; await sleep(120); }
          sim.s.installed.push(a.source.id);
          toast("Installed", a.name);
          show(page);
        });
        c.append(prog, btn);
        cards.append(c);
      }
      main.append(cards);
    }
    for (const p of pages) side.append(el("button", { onclick: () => show(p) }, p));
    show("Featured");
  }

  // ------------------------------------------------------------ welcome
  function openWelcome(body) {
    const app = el("div", { class: "app" });
    const main = el("div", { class: "main" }, `
      <div style="display:flex;gap:20px;align-items:center">
        <img src="../assets/magma-logo-anim.gif" class="pixel" width="110" alt="">
        <div><h1>Welcome to Magma Linux</h1>
        <div class="muted">Arch-based, CachyOS-fast and private by default. This is a simulation — click around, nothing can break.</div></div>
      </div><h3 style="color:#ff9a3c">First steps</h3>`);
    const cards = el("div", { class: "cards" });
    const steps = [
      ["Try the terminal", "Run magma-opsec, magma-mode and more.", () => launch("terminal")],
      ["Go anonymous", "Route everything through Tor.", () => { launch("terminal"); typeInTerminal("sudo magma-opsec anon on"); }],
      ["Choose your modes", "Cybersecurity, Gaming, Lite…", () => { launch("terminal"); typeInTerminal("magma-mode list"); }],
      ["Magma Store", "Arch, Flathub, Android and Windows apps.", () => launch("store")],
      ["Wallpapers", "Six original Magma wallpapers.", () => launch("settings")],
      ["Install Magma", "Walk through the installer.", () => launch("installer")],
    ];
    for (const [t, d, fn] of steps) {
      const c = el("div", { class: "card" }, `<div class="name">${t}</div><div class="muted">${d}</div>`);
      c.append(el("button", { class: "btn", onclick: fn }, "Open"));
      cards.append(c);
    }
    main.append(cards);
    const links = el("div", { style: "margin-top:18px;display:flex;gap:10px;flex-wrap:wrap" });
    links.append(el("a", { class: "btn primary", href: "https://github.com/VIcStyless/MagmaLinux/releases/latest", target: "_blank", rel: "noopener" }, "Download the real thing"));
    links.append(el("a", { class: "btn discord", href: DISCORD, target: "_blank", rel: "noopener" }, "Join our Discord"));
    main.append(links);
    app.append(main);
    body.append(app);
  }

  function openVesper(body) {
    body.append(el("div", { class: "main" }, `<img src="../assets/screens/vesper.png" alt="Vesper" style="width:100%;border-radius:8px">
      <p class="muted">Vesper, the Minecraft launcher by VicStyles, comes preinstalled with GameMode and tuned Java. (Screenshot of the real app.)</p>`));
  }

  // ------------------------------------------------------------ settings
  function openSettings(body) {
    const WALLS = [["Embers", "wallpaper-MagmaEmbers"], ["Magma", "wallpaper-magma"], ["Minimal", "wallpaper-magma-minimal"],
                   ["Pixel Field", "wallpaper-MagmaPixelField"], ["Lava Flow", "wallpaper-MagmaLavaFlow"], ["Volcano Dusk", "wallpaper-MagmaVolcano"]];
    const main = el("div", { class: "main" }, "<h1>Settings</h1><h3 style='color:#ff9a3c'>Wallpaper</h3>");
    const walls = el("div", { class: "walls" });
    for (const [name, file] of WALLS) {
      const img = el("img", { src: `../assets/wallpapers/${file}-thumb.jpg`, alt: name, title: name });
      img.addEventListener("click", () => {
        $("#desktop").style.backgroundImage = `url("../assets/wallpapers/${file}.jpg")`;
        walls.querySelectorAll("img").forEach((i) => i.classList.remove("on"));
        img.classList.add("on");
      });
      walls.append(img);
    }
    main.append(walls, el("h3", { style: "color:#ff9a3c;margin-top:22px" }, "OPSEC level"));
    for (const [lvl, desc] of [["standard", "Kernel & network hardening, random Wi-Fi MAC, encrypted DNS when available."],
                               ["strict", "Adds memory zeroing, random wired MAC, encrypted DNS required."],
                               ["paranoid", "Adds SMT off, kernel lockdown, RAM-only logs, Bluetooth off."]]) {
      const l = el("label", { class: "opt" }, `<input type="radio" name="lvl" ${sim.s.level === lvl ? "checked" : ""}><span><b>${lvl}</b><br><span class="muted">${desc}</span></span>`);
      l.querySelector("input").addEventListener("change", () => { sim.run(`sudo magma-opsec level ${lvl}`); refreshBar(); toast("OPSEC level", lvl); });
      main.append(l);
    }
    body.append(main);
  }

  // ------------------------------------------------------------ installer
  function openInstaller(body) {
    const STEPS = ["Welcome", "Location", "Desktop", "Modes", "Users", "Summary", "Install", "Finish"];
    const choice = { desktop: "Magma Desktop + KDE Plasma", modes: new Set(["daily", "compat"]), user: user };
    const app = el("div", { class: "app" });
    const side = el("div", { class: "side steps" }, '<h3><img src="../assets/magma-logo-64.png" class="pixel" width="40" alt=""></h3>');
    const main = el("div", { class: "main" });
    app.append(side, main);
    body.append(app);
    STEPS.forEach((s) => side.append(el("button", {}, s)));
    let i = 0;
    const nav = (prev, next = "Next") => {
      const row = el("div", { style: "display:flex;gap:10px;justify-content:flex-end;margin-top:22px" });
      if (prev) row.append(el("button", { class: "btn", onclick: () => go(i - 1) }, "Back"));
      if (next) row.append(el("button", { class: "btn primary", onclick: () => go(i + 1) }, next));
      return row;
    };
    async function go(n) {
      i = n;
      side.querySelectorAll("button").forEach((b, k) => b.classList.toggle("on", k === i));
      main.innerHTML = "";
      const s = STEPS[i];
      if (s === "Welcome") {
        main.innerHTML = `<h1>Welcome to the Magma Linux installer</h1><p class="muted">This program will ask you some questions and set up Magma Linux on your computer — simulated: no disk is touched.</p><img src="../assets/magma-wordmark.png" style="max-width:420px;width:100%;margin:20px auto;display:block" alt="">`;
        main.append(nav(false));
      } else if (s === "Location") {
        main.innerHTML = `<h1>Location</h1><p class="muted">No GeoIP lookup — Magma does not phone home. Pick your timezone:</p><select class="btn" style="padding:8px"><option>Europe/Madrid</option><option>America/New_York</option><option>America/Mexico_City</option><option>Europe/London</option></select>`;
        main.append(nav(true));
      } else if (s === "Desktop") {
        main.innerHTML = "<h1>Desktop</h1>";
        for (const d of ["Magma Desktop + KDE Plasma", "Magma Desktop", "KDE Plasma"]) {
          const l = el("label", { class: "opt" }, `<input type="radio" name="de" ${choice.desktop === d ? "checked" : ""}><b>${d}</b>`);
          l.querySelector("input").addEventListener("change", () => (choice.desktop = d));
          main.append(l);
        }
        main.append(nav(true));
      } else if (s === "Modes") {
        main.innerHTML = "<h1>Modes &amp; software</h1>";
        const names = { daily: "Daily Use", compat: "Android & Windows apps", cyber: "Cybersecurity", gaming: "Gaming", winvm: "Windows VM", lite: "Lite" };
        for (const [id, n] of Object.entries(names)) {
          const l = el("label", { class: "opt" }, `<input type="checkbox" ${choice.modes.has(id) ? "checked" : ""}><span><b>${n}</b><br><span class="muted">${data.mode_pkgs[id]}</span></span>`);
          l.querySelector("input").addEventListener("change", (e) => (e.target.checked ? choice.modes.add(id) : choice.modes.delete(id)));
          main.append(l);
        }
        main.append(nav(true));
      } else if (s === "Users") {
        main.innerHTML = `<h1>Users</h1><p>What name do you want to use to log in?</p><input class="btn" style="padding:8px" value="${user}" id="inst-user"><p class="muted">Computer name: <b>magma</b> (generic on purpose — it never identifies you). Root stays locked; you use sudo.</p>`;
        main.append(nav(true));
      } else if (s === "Summary") {
        const u = $("#inst-user", body)?.value || user;
        choice.user = u;
        main.innerHTML = `<h1>Summary</h1><ul><li>Desktop: <b>${choice.desktop}</b></li><li>Modes: <b>${[...choice.modes].join(", ") || "none"}</b></li><li>User: <b>${escapeHtml(choice.user)}</b> on <b>magma</b></li><li>Erase disk · Btrfs · Limine bootloader · OPSEC level strict</li></ul>`;
        main.append(nav(true, "Install"));
      } else if (s === "Install") {
        const slides = ["Welcome to Magma Linux|Arch at its core, CachyOS speed, privacy from the first boot.",
                        "Modes for everything|Daily · Android & Windows · Cybersecurity · Gaming · Lite",
                        "Private by default|Encrypted DNS, random MAC, firewall, hardened kernel, Tor mode.",
                        "Your desktop, every app|Magma Desktop · Magma Terminal · Magma Store"];
        main.innerHTML = `<div class="inst-slide"><div><b></b><span></span></div></div><p id="inst-step" class="muted"></p><div class="progress"><i></i></div>`;
        const tasks = ["Partitioning /dev/nvme0n1 (Btrfs)", "Ranking mirrors", "Installing the base system (pacstrap)",
                       "Installing your desktop", ...[...choice.modes].map((m) => `Installing mode: ${m}`),
                       "Configuring Limine with Btrfs snapshots", "Applying Magma OPSEC (strict)", "Cleaning up"];
        for (let k = 0; k < tasks.length; k++) {
          const [t, d] = slides[k % slides.length].split("|");
          $(".inst-slide b", main).textContent = t; $(".inst-slide span", main).textContent = d;
          $("#inst-step", main).textContent = tasks[k] + "…";
          $(".progress i", main).style.width = Math.round(((k + 1) / tasks.length) * 100) + "%";
          await sleep(900);
        }
        go(i + 1);
      } else if (s === "Finish") {
        main.innerHTML = `<h1>All done.</h1><p class="muted">Magma Linux has been installed (in the simulation). Restart now to apply your choices to this simulated system.</p>`;
        main.append(el("button", { class: "btn primary", onclick: () => {
          sim.s.modes = [...choice.modes];
          refreshBar();
          closeWin("installer");
          toast("Restarted into your new system", `Modes: ${sim.s.modes.join(", ") || "none"}`);
        } }, "Restart now"));
      }
    }
    go(0);
  }

  if (fast) boot();
})();
