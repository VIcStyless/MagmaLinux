#!/usr/bin/env python3
# Calamares job: final Magma Linux configuration of the installed system.
#  * enables the modes selected on the "Modes & software" page
#  * applies the OPSEC level (strict, or standard when Gaming is selected)
#  * locks root, restores the DNS-over-TLS resolver link, fixes branding
import os
import shutil

import libcalamares
from libcalamares.utils import debug, target_env_call, warning


def pretty_name():
    return "Configuring Magma Linux (modes and OPSEC)"


def selected_packages():
    names = set()
    for op in libcalamares.globalstorage.value("packageOperations") or []:
        for key in ("install", "try_install"):
            for p in op.get(key) or []:
                names.add(p["package"] if isinstance(p, dict) else p)
    return names


def mode_sentinels(root):
    """{first package of a mode: mode id}, read from the installed system."""
    out = {}
    mdir = os.path.join(root, "usr/share/magma/modes")
    for f in sorted(os.listdir(mdir)):
        if not f.endswith(".conf"):
            continue
        with open(os.path.join(mdir, f)) as fh:
            for line in fh:
                if line.startswith("packages="):
                    pk = line.split("=", 1)[1].split()
                    if pk:
                        out[pk[0]] = f[:-5]
    return out


def remove_install_repo(root):
    """Drop the temporary [magma] repo that prepare-target added for pacstrap."""
    conf = os.path.join(root, "etc/pacman.conf")
    try:
        with open(conf) as fh:
            lines = fh.readlines()
        out, skip = [], False
        for line in lines:
            if line.startswith("# >>> magma-install-repo"):
                skip = True
                continue
            if line.startswith("# <<< magma-install-repo"):
                skip = False
                continue
            if not skip:
                out.append(line)
        with open(conf, "w") as fh:
            fh.writelines(out)
    except OSError as e:
        warning("magmasetup: pacman.conf cleanup: {}".format(e))
    # the permanent, signed online repo for magma-* updates (GitHub Pages)
    try:
        with open(conf) as fh:
            text = fh.read()
        if "\n[magma]" not in text:
            with open(conf, "a") as fh:
                fh.write("\n# Magma Linux packages (signed)\n[magma]\n"
                         "SigLevel = Required DatabaseOptional\n"
                         "Server = https://vicstyless.github.io/MagmaLinux/repo/$arch\n"
                         "Server = https://magma-linux.fly.dev/repo/$arch\n")
    except OSError as e:
        warning("magmasetup: adding [magma] repo: {}".format(e))
    target_env_call(["pacman-key", "--populate", "magma"])
    shutil.rmtree(os.path.join(root, "opt/magma-repo"), ignore_errors=True)
    try:
        os.rmdir(os.path.join(root, "opt"))
    except OSError:
        pass


def run():
    root = libcalamares.globalstorage.value("rootMountPoint")
    if not root:
        return ("No root mount point", "globalstorage has no rootMountPoint")

    chosen = selected_packages()
    modes = [m for sentinel, m in mode_sentinels(root).items() if sentinel in chosen]
    debug("magmasetup: selected modes: {}".format(modes))
    libcalamares.job.setprogress(0.1)

    if modes:
        if target_env_call(["magma-mode", "enable", "--no-install"] + modes) != 0:
            warning("magmasetup: magma-mode enable failed")
    libcalamares.job.setprogress(0.4)

    # strict by default, standard when Gaming was chosen; rewrites kernel params
    if target_env_call(["magma-opsec", "level", "auto"]) != 0:
        warning("magmasetup: magma-opsec level auto failed")
    libcalamares.job.setprogress(0.7)

    # resolv.conf was copied from the live system for pacman; point it back to
    # systemd-resolved so every lookup uses DNS-over-TLS
    resolv = os.path.join(root, "etc/resolv.conf")
    try:
        if os.path.lexists(resolv):
            os.remove(resolv)
        os.symlink("../run/systemd/resolve/stub-resolv.conf", resolv)
    except OSError as e:
        warning("magmasetup: resolv.conf: {}".format(e))

    target_env_call(["passwd", "-l", "root"])
    target_env_call(["/usr/share/magma/scripts/magma-os-release"])
    target_env_call(["sed", "-i", 's/^ENABLED=.*/ENABLED=yes/', "/etc/ufw/ufw.conf"])
    limine_snapper = os.path.join(root, "etc/limine-snapper-sync.conf")
    if os.path.exists(limine_snapper):
        target_env_call(["sed", "-i", 's/TARGET_OS_NAME=".*"/TARGET_OS_NAME="Magma Linux"/',
                         "/etc/limine-snapper-sync.conf"])
    # default session: Magma Desktop when installed, otherwise Plasma
    session = None
    for s in ("magma.desktop", "plasma.desktop", "magma-hyprland.desktop"):
        if os.path.exists(os.path.join(root, "usr/share/wayland-sessions", s)):
            session = s
            break
    if session:
        state = os.path.join(root, "var/lib/sddm")
        os.makedirs(state, exist_ok=True)
        with open(os.path.join(state, "state.conf"), "w") as fh:
            fh.write("[Last]\nSession=/usr/share/wayland-sessions/{}\n".format(session))
        target_env_call(["chown", "-R", "sddm:sddm", "/var/lib/sddm"])

    remove_install_repo(root)
    target_env_call(["sync"])
    libcalamares.job.setprogress(1.0)
    return None
