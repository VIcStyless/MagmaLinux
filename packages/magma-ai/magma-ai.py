#!/usr/bin/env python3
"""Magma AI — an optional terminal agent for Magma Linux.

It chats, explains and fixes things on your system: it can run commands, read
and write files, but ONLY after you approve each action. Nothing is installed
by default; `sudo pacman -S magma-ai` (or the Magma Store) adds it.

Providers (pick with `magma-ai setup`):
  local   Ollama on this computer — fully offline and private (recommended)
  groq    Groq free tier (key from console.groq.com, no card)
  gemini  Google Gemini free tier (key from aistudio.google.com)
  custom  any OpenAI-compatible endpoint
"""
import argparse
import getpass
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

VERSION = "1.0.0"
CONFIG_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")), "magma-ai")
CONFIG = os.path.join(CONFIG_DIR, "config.json")
OLLAMA = "http://127.0.0.1:11434/v1"

PROVIDERS = {
    "local": {"label": "Local (Ollama, offline)", "base": OLLAMA, "cloud": False, "key": None,
              "models": []},
    "groq": {"label": "Groq (free tier, cloud)", "base": "https://api.groq.com/openai/v1", "cloud": True,
             "key": "gsk_", "url": "https://console.groq.com/keys",
             "models": ["openai/gpt-oss-120b", "llama-3.3-70b-versatile", "openai/gpt-oss-20b"]},
    "gemini": {"label": "Google Gemini (free tier, cloud)",
               "base": "https://generativelanguage.googleapis.com/v1beta/openai", "cloud": True,
               "key": "AIza", "url": "https://aistudio.google.com/apikey",
               "models": ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-2.5-flash-lite"]},
    "custom": {"label": "Custom OpenAI-compatible endpoint", "base": "", "cloud": True, "key": "",
               "models": []},
}

# ── terminal colours ────────────────────────────────────────────────────────
TTY = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
def c(code, s):
    return f"\033[{code}m{s}\033[0m" if TTY else s
ORANGE = lambda s: c("38;2;255;106;0", s)
GOLD = lambda s: c("38;2;255;176;0", s)
DIM = lambda s: c("2", s)
BOLD = lambda s: c("1", s)
RED = lambda s: c("38;2;255;80;80", s)
GREEN = lambda s: c("38;2;120;220;120", s)


def die(msg, code=1):
    print(RED("✗ ") + msg, file=sys.stderr)
    sys.exit(code)


# ── config ──────────────────────────────────────────────────────────────────
def load_config():
    try:
        with open(CONFIG) as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError) as e:
        die(f"can't read {CONFIG}: {e}")


def save_config(cfg):
    os.makedirs(CONFIG_DIR, mode=0o700, exist_ok=True)
    fd = os.open(CONFIG + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(cfg, f, indent=1)
    os.replace(CONFIG + ".tmp", CONFIG)


# ── system facts for the prompt ─────────────────────────────────────────────
def _read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return ""


def system_facts():
    modes = " ".join(_read("/etc/magma/modes/enabled").split()) or "unknown"
    m = re.search(r"^LEVEL=(\S+)", _read("/etc/magma/opsec.conf"), re.M)
    mem = re.search(r"MemTotal:\s+(\d+)", _read("/proc/meminfo"))
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "none (TTY)")
    return (f"Host facts: kernel {platform.release()}, desktop {desktop}, enabled Magma modes: {modes}, "
            f"OPSEC level: {m.group(1) if m else 'unknown'}, RAM: "
            f"{int(mem.group(1)) // 1024 // 1024 if mem else '?'} GB, shell {os.environ.get('SHELL', '?')}, "
            f"user {getpass.getuser()}, cwd {os.getcwd()}.")


SYSTEM = """You are Magma AI, an assistant agent running in a terminal on the user's Magma Linux computer.

Magma Linux: Arch-based, CachyOS repositories and kernel, private by default. Package manager pacman (AUR helper paru
if installed); `magma-update` updates everything (with Btrfs snapshots first). Modes, mixable:
`sudo magma-mode enable|disable <daily|compat|cyber|gaming|winvm|lite>`, `magma-mode list`.
OPSEC: `magma-opsec status`, `sudo magma-opsec level <standard|strict|paranoid>`, `sudo magma-opsec anon on|off`
(Tor mode), `sudo magma-opsec killswitch on|off`, MAC randomisation, DNS-over-TLS (Quad9), ufw firewall, AppArmor.
Apps: Magma Store (`magma-store`), Magma Terminal, Magma Desktop (our own magma-wm compositor + magma-shell; control it with `magmactl`), KDE Plasma or Hyprland (Magma preset). Android apps via
Waydroid, Windows apps via Wine/Proton (`magma-compat`), Windows VM with GPU passthrough (`magma-winvm`).

Tools: you can call run_command, read_file and write_file. The user approves every call before it runs, so:
- Prefer reading/inspecting first (read-only commands) and explain briefly why you need each action.
- Commands run non-interactively with a timeout; never start editors, pagers or long-running servers. Use
  `--noconfirm` only when the user asked for the change. Use sudo only when needed (the user types the password).
- Never exfiltrate data, disable security features silently, or run destructive commands (rm -rf, mkfs, dd to disks)
  unless the user explicitly asked for exactly that.
Answers: concise and practical, in the user's language, Markdown is fine (code blocks for commands). If unsure, say so.
Security: help with defence, learning, CTFs and authorised testing only."""

TOOLS = [
    {"type": "function", "function": {
        "name": "run_command",
        "description": "Run a shell command (bash) on the user's computer after they approve it. Returns exit code "
                       "and output (truncated).",
        "parameters": {"type": "object", "properties": {
            "command": {"type": "string", "description": "The bash command line"},
            "reason": {"type": "string", "description": "One short sentence: why this is needed"}},
            "required": ["command"]}}},
    {"type": "function", "function": {
        "name": "read_file",
        "description": "Read a text file (first 20000 characters).",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "write_file",
        "description": "Create or overwrite a text file with the given content (user approves first; a .bak "
                       "backup is kept when overwriting).",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}}},
]


# ── HTTP ────────────────────────────────────────────────────────────────────
class APIError(Exception):
    pass


def http(method, url, key=None, body=None, timeout=180):
    headers = {"Content-Type": "application/json", "User-Agent": f"magma-ai/{VERSION}"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        if e.code in (401, 403):
            raise APIError("the API key was rejected — run `magma-ai setup` again") from None
        if e.code == 429:
            raise APIError("rate limit reached (free tier) — wait a minute and retry") from None
        raise APIError(f"HTTP {e.code}: {detail}") from None
    except urllib.error.URLError as e:
        raise APIError(f"can't reach {url.split('/')[2]}: {e.reason}") from None
    except TimeoutError:
        raise APIError("the request timed out") from None


class Spinner:
    def __init__(self, text="thinking"):
        self.text, self._stop = text, threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        frames = "▖▘▝▗"
        i = 0
        while not self._stop.wait(0.12):
            sys.stderr.write(f"\r{ORANGE(frames[i % 4])} {DIM(self.text)} ")
            sys.stderr.flush()
            i += 1

    def __enter__(self):
        if sys.stderr.isatty():
            self._t.start()
        return self

    def __exit__(self, *a):
        self._stop.set()
        if self._t.is_alive():
            self._t.join()
            sys.stderr.write("\r\033[K")


# ── tools ───────────────────────────────────────────────────────────────────
class Approver:
    def __init__(self, auto_read=False):
        self.always_read = auto_read   # 'a' answer: allow read_file for the rest of the session

    def ask(self, title, body, readonly=False):
        if readonly and self.always_read:
            print(DIM(f"  ↳ {title} (auto-approved)"))
            return True
        print(GOLD("  ┌ ") + BOLD(title))
        for line in body.splitlines() or [""]:
            print(GOLD("  │ ") + line)
        opts = "[y]es / [N]o" + (" / [a]lways for file reads" if readonly else "")
        try:                                     # ask on the terminal even when stdin is a pipe
            with open("/dev/tty", "w") as out, open("/dev/tty") as inp:
                out.write(GOLD("  └ ") + f"Allow? {opts} ")
                out.flush()
                ans = inp.readline().strip().lower()
        except OSError:
            print(GOLD("  └ ") + RED("denied (no terminal to ask)"))
            return False
        if ans == "a" and readonly:
            self.always_read = True
            return True
        return ans in ("y", "yes", "s", "si", "sí")


def run_command(args, ap):
    cmd = (args.get("command") or "").strip()
    if not cmd:
        return "error: empty command"
    reason = args.get("reason") or ""
    if not ap.ask("Run command", f"$ {cmd}" + (f"\n{DIM(reason)}" if reason else "")):
        return "The user denied this command. Ask them or try another approach."
    print(DIM("  running…"))
    try:
        p = subprocess.run(["bash", "-c", cmd], stdin=subprocess.DEVNULL if "sudo" not in cmd else None,
                           capture_output=True, text=True, timeout=180)
        out = (p.stdout + ("\n" + p.stderr if p.stderr else "")).strip()
        code = p.returncode
    except subprocess.TimeoutExpired:
        return "error: timed out after 180 s"
    shown = out if len(out) < 1500 else out[:1500] + "\n…"
    print(DIM("\n".join("  │ " + l for l in shown.splitlines()[:25])))
    print(DIM(f"  └ exit {code}"))
    return f"exit code {code}\n{out[-12000:]}"


def read_file(args, ap):
    path = os.path.expanduser(args.get("path") or "")
    if not ap.ask("Read file", path, readonly=True):
        return "The user denied reading this file."
    try:
        with open(path, errors="replace") as f:
            return f.read(20000)
    except OSError as e:
        return f"error: {e}"


def write_file(args, ap):
    path = os.path.expanduser(args.get("path") or "")
    content = args.get("content") or ""
    preview = content if len(content) < 1200 else content[:1200] + "\n…"
    exists = os.path.exists(path)
    if not ap.ask(("Overwrite" if exists else "Create") + f" file {path}", preview):
        return "The user denied writing this file."
    try:
        if exists:
            shutil.copy2(path, path + ".bak")
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w") as f:
            f.write(content)
    except OSError as e:
        return f"error: {e} (system files need sudo: use run_command with sudo tee instead)"
    return f"wrote {len(content)} characters to {path}" + (" (backup: .bak)" if exists else "")


TOOL_FUNCS = {"run_command": run_command, "read_file": read_file, "write_file": write_file}


# ── agent loop ──────────────────────────────────────────────────────────────
class Agent:
    def __init__(self, cfg, agent=True):
        self.cfg, self.agent = cfg, agent
        self.messages = [{"role": "system", "content": SYSTEM + "\n\n" + system_facts()}]
        self.ap = Approver()

    def _call(self):
        body = {"model": self.cfg["model"], "messages": self.messages, "temperature": 0.4, "max_tokens": 2048}
        if self.agent:
            body["tools"] = TOOLS
        return http("POST", self.cfg["base"].rstrip("/") + "/chat/completions", self.cfg.get("key"), body)

    def ask(self, text):
        self.messages.append({"role": "user", "content": text})
        for _ in range(12):                      # at most 12 tool rounds per question
            with Spinner():
                try:
                    data = self._call()
                except APIError as e:
                    if self.agent and "tool" in str(e).lower():
                        # model without tool support: continue as plain chat
                        self.agent = False
                        print(DIM("  (this model can't use tools — chat only)"))
                        continue
                    self.messages.pop()
                    raise
            try:
                msg = data["choices"][0]["message"]
            except (KeyError, IndexError, TypeError):
                raise APIError(f"unexpected answer: {str(data)[:200]}") from None
            calls = msg.get("tool_calls") or []
            entry = {"role": "assistant", "content": msg.get("content") or ""}
            if calls:
                entry["tool_calls"] = calls
            self.messages.append(entry)
            if msg.get("content"):
                print_answer(msg["content"])
            if not calls:
                return
            for call in calls:
                fn = call.get("function", {})
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                func = TOOL_FUNCS.get(fn.get("name"))
                result = func(args, self.ap) if func else f"error: unknown tool {fn.get('name')}"
                self.messages.append({"role": "tool", "tool_call_id": call.get("id", ""),
                                      "name": fn.get("name", ""), "content": result})
        print(DIM("  (stopped after 12 steps — ask me to continue if needed)"))


def print_answer(text):
    out, code = [], False
    for line in text.strip().splitlines():
        if line.strip().startswith("```"):
            code = not code
            continue
        if code:
            out.append("  " + GOLD(line))
        else:
            line = re.sub(r"`([^`]+)`", lambda m: GOLD(m.group(1)), line)
            line = re.sub(r"\*\*([^*]+)\*\*", lambda m: BOLD(m.group(1)), line)
            line = re.sub(r"^#+\s*(.*)", lambda m: ORANGE(BOLD(m.group(1))), line)
            out.append(line)
    print("\n".join(out) + "\n")


# ── setup ───────────────────────────────────────────────────────────────────
def ollama_running():
    try:
        http("GET", OLLAMA + "/models", timeout=3)
        return True
    except APIError:
        return False


def pick_local_model():
    gb = int(re.search(r"MemTotal:\s+(\d+)", _read("/proc/meminfo") or "MemTotal: 8000000").group(1)) // 1024 // 1024
    if gb >= 15:
        return "qwen2.5:7b", gb
    if gb >= 7:
        return "qwen2.5:3b", gb
    return "qwen2.5:1.5b", gb


def setup_local():
    if not shutil.which("ollama"):
        gpu = subprocess.run(["bash", "-c", "lspci 2>/dev/null | grep -Ei 'vga|3d|display'"],
                             capture_output=True, text=True).stdout.lower()
        pkg = "ollama-cuda" if "nvidia" in gpu else "ollama-rocm" if ("amd" in gpu or "ati" in gpu) else "ollama"
        print(f"Local AI needs {BOLD(pkg)} (~{'1.5 GB' if pkg != 'ollama' else '50 MB'}).")
        if input(f"Install it now with sudo pacman? [Y/n] ").strip().lower() in ("n", "no"):
            die("cancelled")
        if subprocess.run(["sudo", "pacman", "-S", "--needed", pkg]).returncode:
            die(f"couldn't install {pkg}")
    if not ollama_running():
        print("Starting the Ollama service (listens only on 127.0.0.1)…")
        subprocess.run(["sudo", "systemctl", "enable", "--now", "ollama.service"])
        for _ in range(20):
            if ollama_running():
                break
            time.sleep(1)
        else:
            die("Ollama didn't start — check `systemctl status ollama`")
    model, gb = pick_local_model()
    print(f"Your PC has ~{gb} GB RAM → suggested model {BOLD(model)}.")
    m = input(f"Model [{model}]: ").strip() or model
    print(f"Downloading {m} (one time; it stays on your disk)…")
    if subprocess.run(["ollama", "pull", m]).returncode:
        die(f"couldn't download {m}")
    return {"provider": "local", "base": OLLAMA, "model": m, "key": None}


def setup(args):
    print(ORANGE(BOLD("Magma AI setup")) + "\n")
    names = list(PROVIDERS)
    for i, n in enumerate(names, 1):
        tag = GREEN("  private, offline") if not PROVIDERS[n]["cloud"] else ""
        print(f"  {i}) {PROVIDERS[n]['label']}{tag}")
    ch = input("\nChoose [1]: ").strip() or "1"
    try:
        name = names[int(ch) - 1]
    except (ValueError, IndexError):
        die("invalid choice")
    p = PROVIDERS[name]
    if name == "local":
        cfg = setup_local()
    else:
        print(RED("\n⚠ OPSEC: ") + "cloud providers receive everything you send, including command output. "
              "Don't use them for secrets; choose Local for private work.\n")
        base = p["base"] or input("Base URL (…/v1): ").strip()
        if p.get("url"):
            print(f"Get a free key at {BOLD(p['url'])}")
        key = getpass.getpass("API key (hidden): ").strip()
        if p["key"] and not key.startswith(p["key"]):
            die(f"that doesn't look like a {name} key (should start with {p['key']})")
        model = p["models"][0] if p["models"] else input("Model name: ").strip()
        cfg = {"provider": name, "base": base, "model": model, "key": key}
        try:
            ids = {m.get("id", "").removeprefix("models/") for m in http("GET", base.rstrip("/") + "/models",
                                                                          key).get("data", [])}
        except APIError as e:
            die(str(e))
        if ids and model not in ids:
            cfg["model"] = next((m for m in p["models"] if m in ids), model)
    save_config(cfg)
    print(GREEN("\n✔ ") + f"Ready: {PROVIDERS[cfg['provider']]['label']}, model {cfg['model']}. "
          f"Config: {CONFIG} (mode 600)\nTry: {BOLD('magma-ai')}  or  {BOLD('magma-ai \"why is my wifi slow?\"')}")


# ── main ────────────────────────────────────────────────────────────────────
def main():
    ap = argparse.ArgumentParser(prog="magma-ai", description="Magma AI — an optional AI agent for your terminal. "
                                 "Every command or file change needs your approval.")
    ap.add_argument("question", nargs="*", help="ask once and exit (otherwise: interactive chat)")
    ap.add_argument("--chat", action="store_true", help="chat only: no commands, no file access")
    ap.add_argument("--model", help="use another model for this run")
    ap.add_argument("--version", action="version", version=f"magma-ai {VERSION}")
    sub = sys.argv[1:2]
    if sub == ["setup"]:
        return setup(None)
    if sub == ["status"]:
        cfg = load_config()
        if not cfg:
            die("not set up yet — run `magma-ai setup`")
        p = PROVIDERS.get(cfg["provider"], PROVIDERS["custom"])
        print(f"provider: {p['label']}\nmodel:    {cfg['model']}\nprivacy:  "
              f"{'stays on this computer' if not p['cloud'] else 'prompts are sent to ' + cfg['base'].split('/')[2]}")
        return
    if sub == ["reset"]:
        if os.path.exists(CONFIG):
            os.remove(CONFIG)
        print("Magma AI settings removed (models downloaded by Ollama stay: `ollama rm <model>`).")
        return
    args = ap.parse_args()
    cfg = load_config()
    if not cfg:
        if sys.stdin.isatty():
            print("Magma AI isn't set up yet.\n")
            setup(None)
            cfg = load_config()
        else:
            die("not set up yet — run `magma-ai setup`")
    if args.model:
        cfg["model"] = args.model
    agent = Agent(cfg, agent=not args.chat)

    piped = "" if sys.stdin.isatty() else sys.stdin.read()[-20000:]
    if args.question or piped:
        q = " ".join(args.question) or "Explain this and point out problems:"
        if piped:
            q += f"\n\n```\n{piped}\n```"
        try:
            agent.ask(q)
        except APIError as e:
            die(str(e))
        return

    p = PROVIDERS.get(cfg["provider"], PROVIDERS["custom"])
    where = GREEN("local · private") if not p["cloud"] else RED("cloud: " + cfg["base"].split("/")[2])
    print(ORANGE(BOLD("🌋 Magma AI")) + DIM(f"  {cfg['model']} · ") + where +
          DIM(f" · {'agent' if agent.agent else 'chat only'}"))
    print(DIM("Ask anything. I can run commands and edit files only after you approve. "
              "/clear new chat · /exit quit\n"))
    while True:
        try:
            q = input(ORANGE("› ")).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if not q:
            continue
        if q in ("/exit", "/quit", "exit", "quit"):
            return
        if q == "/clear":
            agent = Agent(cfg, agent=agent.agent)
            print(DIM("new chat\n"))
            continue
        try:
            agent.ask(q)
        except APIError as e:
            print(RED("✗ ") + str(e) + "\n")
        except KeyboardInterrupt:
            print(DIM("\n  (interrupted)\n"))


if __name__ == "__main__":
    main()
