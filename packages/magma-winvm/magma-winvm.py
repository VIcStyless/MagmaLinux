#!/usr/bin/env python3
"""magma-winvm — Windows 10 LTSC in a QEMU/KVM virtual machine, optionally with
GPU passthrough (VFIO) so a real graphics card is handed to Windows.

  magma-winvm check                       virtualization, IOMMU and GPU report
  magma-winvm passthrough <pci-address>   prepare the host to give a GPU to the VM (reboot needed)
  magma-winvm create --iso FILE [...]     unattended, optimized Windows 10 LTSC install
  magma-winvm start | stop | view | status | delete [--name NAME]

Microsoft does not allow Windows to be redistributed, so Magma never ships it:
bring your own ISO (e.g. Windows 10 IoT/Enterprise LTSC 2021, or the free
90-day evaluation from Microsoft's Evaluation Center) and your own licence.
"""
import argparse
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

VIRTIO_URL = "https://fedorapeople.org/groups/virt/virtio-win/direct-downloads/stable-virtio/virtio-win.iso"
STORE = Path(os.environ.get("MAGMA_WINVM_DIR", Path.home() / ".local/share/magma/winvm"))
URI = "qemu:///system"
O, B, G, R, Y, N = "\033[38;2;255;106;0m", "\033[1m", "\033[32m", "\033[31m", "\033[33m", "\033[0m"
if not sys.stdout.isatty():
    O = B = G = R = Y = N = ""


def info(msg):
    print(f"{O}::{N} {msg}")


def die(msg):
    print(f"{R}magma-winvm:{N} {msg}", file=sys.stderr)
    sys.exit(1)


def run(cmd, check=True, **kw):
    return subprocess.run(cmd, check=check, text=True, **kw)


def out(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True).stdout
    except OSError:
        return ""


def virsh(*args, check=True):
    return run(["virsh", "-c", URI, *args], check=check, capture_output=True)


# ------------------------------------------------------------------ check

def gpus():
    """[(address, vendor:device, description, iommu_group, others_in_group)]"""
    res = []
    for line in out(["lspci", "-Dnn"]).splitlines():
        if not re.search(r"VGA compatible|3D controller|Display controller", line):
            continue
        addr = line.split()[0]
        ids = re.findall(r"\[([0-9a-f]{4}:[0-9a-f]{4})\]", line)
        grp_link = Path(f"/sys/bus/pci/devices/{addr}/iommu_group")
        group, others = None, []
        if grp_link.exists():
            group = grp_link.resolve().name
            others = [d.name for d in (grp_link.resolve() / "devices").iterdir() if d.name != addr]
        cls = "3D controller" if "3D controller" in line else "VGA"
        res.append((addr, ids[-1] if ids else "?", line.split(": ", 1)[-1], group, others, cls))
    return res


def cmd_check(_a):
    ok = lambda b: f"{G}yes{N}" if b else f"{R}no{N}"
    cpu = Path("/proc/cpuinfo").read_text()
    vendor = "intel" if "GenuineIntel" in cpu else "amd"
    virt = bool(re.search(r"\b(vmx|svm)\b", cpu))
    print(f"{B}Magma Windows VM — host check{N}\n")
    print(f"  CPU virtualization ({'VT-x' if vendor == 'intel' else 'AMD-V'}):  {ok(virt)}")
    print(f"  KVM available:                {ok(os.path.exists('/dev/kvm'))}")
    groups = glob.glob("/sys/kernel/iommu_groups/*")
    print(f"  IOMMU enabled:                {ok(bool(groups))}  ({len(groups)} groups)")
    print(f"  libvirt:                      {ok(bool(shutil.which('virsh')))}")
    print(f"\n{B}Graphics cards{N}")
    cards = gpus()
    for addr, ids, desc, group, others, _cls in cards:
        print(f"  {addr}  [{ids}]  {desc}")
        if group is None:
            print(f"      {Y}IOMMU off — enable it with: sudo magma-winvm passthrough {addr}{N}")
        else:
            isolated = all(re.match(r".*\.\d$", o) and o.rsplit(".", 1)[0] == addr.rsplit(".", 1)[0] for o in others)
            print(f"      IOMMU group {group}: " + ("cleanly isolated ✔" if isolated else f"shared with {', '.join(others)}"))
    print()
    if len(cards) < 2:
        print(f"{Y}Only one GPU: passing it through leaves the host without a display while Windows runs.{N}")
        print("Windows still works great without passthrough (virtio + SPICE, 3D is software).")
    else:
        boot = next((c[0] for c in cards if Path(f"/sys/bus/pci/devices/{c[0]}/boot_vga").exists()
                     and Path(f"/sys/bus/pci/devices/{c[0]}/boot_vga").read_text().strip() == "1"), cards[0][0])
        other = next(c[0] for c in cards if c[0] != boot)
        print(f"Two GPUs found: keep {boot} (drives your screen) for Magma, give {other} to Windows:")
        print(f"   sudo magma-winvm passthrough {other}")
    if any(c[5] == "3D controller" for c in cards):
        print(f"{Y}Note:{N} a '3D controller' is usually a laptop (Optimus) GPU without its own display outputs.")
        print("      Passthrough can work but needs extra steps (vBIOS, Looking Glass); results vary per laptop.")


# ------------------------------------------------------------------ passthrough

def cmd_passthrough(a):
    if os.geteuid() != 0:
        die("needs root: sudo magma-winvm passthrough " + a.address)
    addr = a.address if a.address.count(":") == 2 else "0000:" + a.address
    dev = Path(f"/sys/bus/pci/devices/{addr}")
    if not dev.exists():
        die(f"no PCI device {addr} (see: magma-winvm check)")
    slot = addr.rsplit(".", 1)[0]
    funcs = sorted(Path("/sys/bus/pci/devices").glob(slot + ".*"))   # GPU + its HDMI audio etc.
    ids = []
    for f in funcs:
        v = (f / "vendor").read_text().strip()[2:]
        d = (f / "device").read_text().strip()[2:]
        ids.append(f"{v}:{d}")
    vendor = "intel" if "GenuineIntel" in Path("/proc/cpuinfo").read_text() else "amd"
    info(f"enabling IOMMU ({vendor}_iommu=on iommu=pt)")
    run(["magma-cmdline", "add", f"{vendor}_iommu=on", "iommu=pt"])
    info(f"binding {', '.join(f.name for f in funcs)} to vfio-pci at boot ({','.join(ids)})")
    Path("/etc/modprobe.d/magma-vfio.conf").write_text(
        "# written by magma-winvm passthrough\n"
        f"options vfio-pci ids={','.join(ids)}\n"
        "softdep nvidia pre: vfio-pci\nsoftdep nouveau pre: vfio-pci\n"
        "softdep amdgpu pre: vfio-pci\nsoftdep radeon pre: vfio-pci\nsoftdep i915 pre: vfio-pci\n")
    Path("/etc/mkinitcpio.conf.d").mkdir(exist_ok=True)
    Path("/etc/mkinitcpio.conf.d/magma-vfio.conf").write_text(
        "# written by magma-winvm passthrough\nMODULES+=(vfio_pci vfio vfio_iommu_type1)\n")
    Path("/etc/magma").mkdir(exist_ok=True)
    Path("/etc/magma/winvm-gpu").write_text(" ".join(f.name for f in funcs) + "\n")
    info("rebuilding the initramfs")
    run(["mkinitcpio", "-P"], check=False)
    print(f"\n{G}Done.{N} Reboot, then create the VM with:  magma-winvm create --iso <windows.iso> --gpu {addr}")
    print("Undo: sudo rm /etc/modprobe.d/magma-vfio.conf /etc/mkinitcpio.conf.d/magma-vfio.conf && "
          f"sudo magma-cmdline remove {vendor}_iommu iommu && sudo mkinitcpio -P")


# ------------------------------------------------------------------ unattended install

UNATTEND = """<?xml version="1.0" encoding="utf-8"?>
<unattend xmlns="urn:schemas-microsoft-com:unattend" xmlns:wcm="http://schemas.microsoft.com/WMIConfig/2002/State">
  <settings pass="windowsPE">
    <component name="Microsoft-Windows-PnpCustomizationsWinPE" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
      <DriverPaths>
        <PathAndCredentials wcm:action="add" wcm:keyValue="1"><Path>E:\\viostor\\w10\\amd64</Path></PathAndCredentials>
        <PathAndCredentials wcm:action="add" wcm:keyValue="2"><Path>F:\\viostor\\w10\\amd64</Path></PathAndCredentials>
        <PathAndCredentials wcm:action="add" wcm:keyValue="3"><Path>E:\\NetKVM\\w10\\amd64</Path></PathAndCredentials>
        <PathAndCredentials wcm:action="add" wcm:keyValue="4"><Path>F:\\NetKVM\\w10\\amd64</Path></PathAndCredentials>
        <PathAndCredentials wcm:action="add" wcm:keyValue="5"><Path>D:\\viostor\\w10\\amd64</Path></PathAndCredentials>
        <PathAndCredentials wcm:action="add" wcm:keyValue="6"><Path>D:\\NetKVM\\w10\\amd64</Path></PathAndCredentials>
      </DriverPaths>
    </component>
    <component name="Microsoft-Windows-International-Core-WinPE" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
      <SetupUILanguage><UILanguage>en-US</UILanguage></SetupUILanguage>
      <InputLocale>{keyboard}</InputLocale><SystemLocale>en-US</SystemLocale><UILanguage>en-US</UILanguage><UserLocale>en-US</UserLocale>
    </component>
    <component name="Microsoft-Windows-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
      <DiskConfiguration>
        <Disk wcm:action="add">
          <DiskID>0</DiskID><WillWipeDisk>true</WillWipeDisk>
          <CreatePartitions>
            <CreatePartition wcm:action="add"><Order>1</Order><Type>EFI</Type><Size>300</Size></CreatePartition>
            <CreatePartition wcm:action="add"><Order>2</Order><Type>MSR</Type><Size>16</Size></CreatePartition>
            <CreatePartition wcm:action="add"><Order>3</Order><Type>Primary</Type><Extend>true</Extend></CreatePartition>
          </CreatePartitions>
          <ModifyPartitions>
            <ModifyPartition wcm:action="add"><Order>1</Order><PartitionID>1</PartitionID><Format>FAT32</Format><Label>System</Label></ModifyPartition>
            <ModifyPartition wcm:action="add"><Order>2</Order><PartitionID>3</PartitionID><Format>NTFS</Format><Label>Windows</Label><Letter>C</Letter></ModifyPartition>
          </ModifyPartitions>
        </Disk>
      </DiskConfiguration>
      <ImageInstall><OSImage>
        <InstallFrom><MetaData wcm:action="add"><Key>/IMAGE/INDEX</Key><Value>{index}</Value></MetaData></InstallFrom>
        <InstallTo><DiskID>0</DiskID><PartitionID>3</PartitionID></InstallTo>
      </OSImage></ImageInstall>
      <UserData>
        <AcceptEula>true</AcceptEula>
        {product_key}
      </UserData>
    </component>
  </settings>
  <settings pass="specialize">
    <component name="Microsoft-Windows-Shell-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
      <ComputerName>MAGMA-WIN</ComputerName>
    </component>
  </settings>
  <settings pass="oobeSystem">
    <component name="Microsoft-Windows-Shell-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
      <OOBE>
        <HideEULAPage>true</HideEULAPage><HideOnlineAccountScreens>true</HideOnlineAccountScreens>
        <HideWirelessSetupInOOBE>true</HideWirelessSetupInOOBE><ProtectYourPC>3</ProtectYourPC>
        <HideLocalAccountScreen>true</HideLocalAccountScreen>
      </OOBE>
      <UserAccounts><LocalAccounts><LocalAccount wcm:action="add">
        <Name>{user}</Name><Group>Administrators</Group><DisplayName>{user}</DisplayName>
        <Password><Value>{password}</Value><PlainText>true</PlainText></Password>
      </LocalAccount></LocalAccounts></UserAccounts>
      <AutoLogon><Enabled>true</Enabled><LogonCount>1</LogonCount><Username>{user}</Username>
        <Password><Value>{password}</Value><PlainText>true</PlainText></Password></AutoLogon>
      <FirstLogonCommands>
        <SynchronousCommand wcm:action="add"><Order>1</Order>
          <CommandLine>powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-PSDrive -PSProvider FileSystem | ForEach-Object {{ $p = $_.Root + 'magma-optimize.ps1'; if (Test-Path $p) {{ &amp; $p }} }}"</CommandLine>
          <Description>Magma: drivers, privacy and performance tweaks</Description>
        </SynchronousCommand>
      </FirstLogonCommands>
      <TimeZone>UTC</TimeZone>
    </component>
  </settings>
</unattend>
"""

OPTIMIZE = r"""# Magma Linux — first-logon optimisation for Windows 10 LTSC in a VM
$ErrorActionPreference = 'SilentlyContinue'
Write-Host 'Magma: installing VirtIO drivers and guest agent...'
Get-PSDrive -PSProvider FileSystem | ForEach-Object {
  $gt = $_.Root + 'virtio-win-guest-tools.exe'
  if (Test-Path $gt) { Start-Process $gt -ArgumentList '/install','/passive','/norestart' -Wait }
}
Write-Host 'Magma: privacy (telemetry, advertising ID, suggestions off)...'
$p = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows'
New-Item "$p\DataCollection" -Force | Out-Null
Set-ItemProperty "$p\DataCollection" AllowTelemetry 0 -Type DWord
New-Item "$p\AdvertisingInfo" -Force | Out-Null
Set-ItemProperty "$p\AdvertisingInfo" DisabledByGroupPolicy 1 -Type DWord
New-Item "$p\CloudContent" -Force | Out-Null
Set-ItemProperty "$p\CloudContent" DisableWindowsConsumerFeatures 1 -Type DWord
New-Item "$p\Windows Search" -Force | Out-Null
Set-ItemProperty "$p\Windows Search" AllowCortana 0 -Type DWord
Set-ItemProperty "$p\Windows Search" DisableWebSearch 1 -Type DWord
foreach ($s in 'DiagTrack','dmwappushservice','WerSvc','RetailDemo') { Stop-Service $s -Force; Set-Service $s -StartupType Disabled }
Get-ScheduledTask -TaskPath '\Microsoft\Windows\Customer Experience Improvement Program\' | Disable-ScheduledTask | Out-Null
Get-ScheduledTask -TaskPath '\Microsoft\Windows\Application Experience\' | Disable-ScheduledTask | Out-Null
Write-Host 'Magma: performance (high performance power plan, no hibernation, visual effects for performance)...'
powercfg /setactive 8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c
powercfg /hibernate off
Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects' VisualFXSetting 2 -Type DWord
Set-Service SysMain -StartupType Disabled; Stop-Service SysMain -Force
Set-Service WSearch -StartupType Manual
Set-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\GraphicsDrivers' HwSchMode 2 -Type DWord
Write-Host 'Magma: done. Windows is ready.'
"""


def ensure_virtio():
    iso = STORE / "virtio-win.iso"
    if not iso.exists():
        info("downloading the VirtIO drivers for Windows (Fedora project)")
        STORE.mkdir(parents=True, exist_ok=True)
        tmp = iso.with_suffix(".part")
        urllib.request.urlretrieve(VIRTIO_URL, tmp)
        tmp.rename(iso)
    return iso


def build_unattend_iso(name, a):
    keyboard = a.keyboard
    key = f"<ProductKey><Key>{a.key}</Key><WillShowUI>OnError</WillShowUI></ProductKey>" if a.key else \
        "<ProductKey><WillShowUI>OnError</WillShowUI></ProductKey>"
    xml = UNATTEND.format(keyboard=keyboard, index=a.index, product_key=key, user=a.user, password=a.password)
    tmp = Path(tempfile.mkdtemp())
    (tmp / "autounattend.xml").write_text(xml)
    (tmp / "magma-optimize.ps1").write_text(OPTIMIZE)
    iso = STORE / f"{name}-unattend.iso"
    run(["xorriso", "-as", "mkisofs", "-quiet", "-J", "-r", "-V", "MAGMA_UNATTEND", "-o", str(iso), str(tmp)],
        capture_output=True)
    shutil.rmtree(tmp)
    return iso


def cmd_create(a):
    iso = Path(a.iso).expanduser().resolve()
    if not iso.exists():
        die(f"no such ISO: {iso}")
    for tool in ("virt-install", "virsh", "xorriso", "qemu-img"):
        if not shutil.which(tool):
            die(f"{tool} is missing — enable the Windows VM mode: sudo magma-mode enable winvm")
    if virsh("dominfo", a.name, check=False).returncode == 0:
        die(f"a VM called {a.name} already exists (magma-winvm delete --name {a.name})")
    STORE.mkdir(parents=True, exist_ok=True)
    disk = STORE / f"{a.name}.qcow2"
    if a.dry_run:   # nothing is downloaded or written: point at empty placeholders
        tmpd = Path(tempfile.mkdtemp())
        virtio, unattend, disk = tmpd / "virtio-win.iso", tmpd / "unattend.iso", tmpd / "disk.qcow2"
        for f in (virtio, unattend, disk):
            f.touch()
    else:
        virtio = ensure_virtio()
        unattend = build_unattend_iso(a.name, a)
        run(["qemu-img", "create", "-f", "qcow2", "-o", "preallocation=metadata", str(disk), f"{a.disk}G"],
            capture_output=True)
    cpus = a.cpus or max(2, (os.cpu_count() or 4) - 2)
    cmd = ["virt-install", "--connect", URI, "--name", a.name, "--osinfo", "win10",
           "--memory", str(a.ram), "--vcpus", f"{cpus},sockets=1,cores={cpus},threads=1",
           "--cpu", "host-passthrough,cache.mode=passthrough",
           "--boot", "uefi", "--machine", "q35",
           "--features", "hyperv.relaxed.state=on,hyperv.vapic.state=on,hyperv.spinlocks.state=on,"
                         "hyperv.spinlocks.retries=8191,hyperv.vpindex.state=on,hyperv.synic.state=on,"
                         "hyperv.stimer.state=on,hyperv.frequencies.state=on,kvm.hidden.state=on",
           "--clock", "offset=localtime,hypervclock_present=yes",
           "--disk", f"path={disk},bus=virtio,cache=none,io=native,discard=unmap",
           "--disk", f"path={iso},device=cdrom,bus=sata",
           "--disk", f"path={virtio},device=cdrom,bus=sata",
           "--disk", f"path={unattend},device=cdrom,bus=sata",
           "--network", "network=default,model=virtio",
           "--graphics", "spice", "--video", "qxl", "--channel", "spicevmc",
           "--tpm", "none", "--noautoconsole", "--wait", "0"]
    if a.gpu:
        cmd += ["--hostdev", a.gpu]
        gpu_slot = a.gpu.rsplit(".", 1)[0]
        for f in sorted(Path("/sys/bus/pci/devices").glob(gpu_slot + ".*")):
            if f.name != a.gpu and f.name.rsplit(".", 1)[0] == gpu_slot:
                cmd += ["--hostdev", f.name]
    if a.dry_run:
        cmd += ["--print-xml"]
        print(run(cmd, capture_output=True).stdout)
        return
    info(f"creating {a.name}: {cpus} vCPUs, {a.ram} MB RAM, {a.disk} GB disk" + (f", GPU {a.gpu}" if a.gpu else ""))
    run(cmd)
    info(f"{G}Windows is installing unattended{N} (~15–25 min, a few reboots). Watch it with: magma-winvm view")
    print(f"   user: {a.user}   password: {a.password}   — change it after the first login")


def cmd_simple(a):
    name = a.name
    if a.cmd == "start":
        virsh("start", name)
        info(f"{name} started — open it with: magma-winvm view")
    elif a.cmd == "stop":
        virsh("shutdown", name)
        info(f"asked {name} to shut down")
    elif a.cmd == "view":
        os.execvp("virt-viewer", ["virt-viewer", "-c", URI, "--attach", name])
    elif a.cmd == "status":
        print(virsh("dominfo", name, check=False).stdout or f"no VM called {name}")
    elif a.cmd == "delete":
        virsh("destroy", name, check=False)
        virsh("undefine", name, "--nvram", check=False)
        for f in STORE.glob(f"{name}*"):
            f.unlink()
        info(f"{name} deleted")


def main():
    p = argparse.ArgumentParser(prog="magma-winvm", description="Windows 10 LTSC in QEMU/KVM with optional GPU passthrough")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    pt = sub.add_parser("passthrough")
    pt.add_argument("address", help="PCI address of the GPU, e.g. 0000:01:00.0")
    c = sub.add_parser("create")
    c.add_argument("--iso", required=True, help="Windows 10 (LTSC) installation ISO")
    c.add_argument("--name", default="windows")
    c.add_argument("--disk", type=int, default=64, help="disk size in GB (thin provisioned)")
    c.add_argument("--ram", type=int, default=8192, help="MB")
    c.add_argument("--cpus", type=int, default=0)
    c.add_argument("--gpu", help="PCI address to pass through (after: magma-winvm passthrough)")
    c.add_argument("--user", default="magma")
    c.add_argument("--password", default="magma")
    c.add_argument("--key", help="Windows product key (not needed for evaluation ISOs)")
    c.add_argument("--index", type=int, default=1, help="edition index inside install.wim")
    c.add_argument("--keyboard", default="0409:00000409", help="input locale, e.g. 040a:0000040a for Spanish")
    c.add_argument("--dry-run", action="store_true", help="print the libvirt XML instead of creating the VM")
    for s in ("start", "stop", "view", "status", "delete"):
        sp = sub.add_parser(s)
        sp.add_argument("--name", default="windows")
    a = p.parse_args()
    {"check": cmd_check, "passthrough": cmd_passthrough, "create": cmd_create}.get(a.cmd, cmd_simple)(a)


if __name__ == "__main__":
    main()
