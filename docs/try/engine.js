// Magma simulator engine — shared logic, mirrored in discord/simengine.py.
// A simulation, not an emulator: commands map to outputs modelled on a real
// Magma Linux install (docs/try/commands.json), with a little state.
"use strict";

class MagmaSim {
  constructor(data, user = "you") {
    this.d = data;
    this.user = user;
    this.reset();
  }

  reset() {
    this.s = JSON.parse(JSON.stringify(this.d.state));
  }

  summary() {
    let s = `${this.s.level} · firewall`;
    if (this.s.anon) s += " · Tor";
    if (this.s.ks) s += " · killswitch";
    return s;
  }

  fill(text, ctx) {
    const t = this.d.texts;
    const vals = {
      user: this.user,
      level: this.s.level,
      modes: this.s.modes.length ? this.s.modes.join(",") : "none",
      summary: this.summary(),
      dns: this.s.level === "standard" ? t.dns_opportunistic : t.dns_required,
      mac: this.s.level === "standard" ? t.mac_wifi : t.mac_random,
      anon: this.s.anon ? t.anon_on : t.anon_off,
      ks: this.s.ks ? t.ks_on : t.ks_off,
      ...ctx,
    };
    return text.replace(/\{(mark:)?([a-z0-9_]+)\}/g, (m, mark, key) => {
      if (mark) return this.s.modes.includes(key) ? t.mode_on : t.mode_off;
      return key in vals ? String(vals[key]) : m;
    });
  }

  // Find the command entry and the {arg} value, following aliases.
  match(line) {
    const C = this.d.commands;
    for (let hops = 0; hops < 5; hops++) {
      if (C[line] && C[line].alias) { line = C[line].alias; continue; }
      if (C[line]) return { key: line, e: C[line], arg: null };
      break;
    }
    for (const key of Object.keys(C)) {
      if (!key.includes("{arg}")) continue;
      const prefix = key.slice(0, key.indexOf("{arg}"));
      if (line.startsWith(prefix) && line.length > prefix.length && !line.slice(prefix.length).includes(" ")) {
        return { key, e: C[key], arg: line.slice(prefix.length) };
      }
    }
    return null;
  }

  // Returns {out, delay, clear?}
  run(raw) {
    const line = raw.trim().replace(/\s+/g, " ");
    if (!line) return { out: "" };
    const t = this.d.texts;
    const m = this.match(line);
    if (!m) return { out: this.fill(t.unknown, { cmd: line.split(" ")[0] }) };
    const { e, arg } = m;
    const ctx = { arg: arg ?? "", pkgs: arg && this.d.mode_pkgs[arg] ? this.d.mode_pkgs[arg] : "" };
    if (e.args && !e.args.includes(arg)) {
      return { out: this.fill(t.bad_arg, { arg, choices: e.args.join(" | ") }) };
    }
    if (e.requires_mode && !this.s.modes.includes(e.requires_mode)) {
      return { out: this.fill(t.needs_mode, { cmd0: line.split(" ")[0], mode: e.requires_mode }) };
    }
    if (e.set) {
      for (const [k, v] of Object.entries(e.set)) this.s[k] = typeof v === "string" ? v.replace("{arg}", arg ?? "") : v;
    }
    if (e.add_mode) {
      const mode = e.add_mode.replace("{arg}", arg);
      if (!this.s.modes.includes(mode)) this.s.modes.push(mode);
    }
    if (e.remove_mode) {
      const mode = e.remove_mode.replace("{arg}", arg);
      this.s.modes = this.s.modes.filter((x) => x !== mode);
    }
    if (e.install) {
      const p = e.install.replace("{arg}", arg);
      if (!this.s.installed.includes(p)) this.s.installed.push(p);
    }
    let out = e.out;
    for (const w of e.when || []) {
      if (Object.entries(w.if).every(([k, v]) => this.s[k] === v)) { out = w.out; break; }
    }
    return { out: this.fill(out, ctx), delay: e.delay || 0 };
  }

  completions(prefix) {
    const keys = Object.keys(this.d.commands).filter((k) => !k.includes("{arg}"));
    const extra = ["clear", "history", "echo", "date", "help"];
    return [...new Set([...keys, ...extra])].filter((k) => k.startsWith(prefix)).sort();
  }
}

// ANSI (SGR) to HTML: bold, dim, 8 colours, 24-bit fg/bg.
function ansiToHtml(text) {
  const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const basic = { 30: "#231a16", 31: "#ed4034", 32: "#78c85a", 33: "#ffaa1e", 34: "#5a96e6", 35: "#c864be", 36: "#ff6a00", 37: "#d2c6be" };
  let st = {}, html = "", open = false;
  const parts = text.split(/\x1b\[([0-9;]*)m/);
  for (let i = 0; i < parts.length; i++) {
    if (i % 2 === 0) {
      if (!parts[i]) continue;
      const css = [];
      if (st.fg) css.push(`color:${st.fg}`);
      if (st.bg) css.push(`background:${st.bg}`);
      if (st.bold) css.push("font-weight:700");
      if (st.dim) css.push("opacity:.62");
      html += css.length ? `<span style="${css.join(";")}">${esc(parts[i])}</span>` : esc(parts[i]);
    } else {
      const p = parts[i] === "" ? [0] : parts[i].split(";").map(Number);
      for (let j = 0; j < p.length; j++) {
        const c = p[j];
        if (c === 0) st = {};
        else if (c === 1) st.bold = true;
        else if (c === 2) st.dim = true;
        else if (basic[c]) st.fg = basic[c];
        else if ((c === 38 || c === 48) && p[j + 1] === 2) {
          const col = `rgb(${p[j + 2]},${p[j + 3]},${p[j + 4]})`;
          if (c === 38) st.fg = col; else st.bg = col;
          j += 4;
        }
      }
    }
  }
  return html;
}

if (typeof module !== "undefined") module.exports = { MagmaSim, ansiToHtml };
