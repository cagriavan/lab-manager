"""Windows remote mouse and keyboard control (pure ctypes, zero extra deps)."""

from __future__ import annotations

import ctypes
import sys
from typing import Any

# Mouse event flags
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800

# Keyboard event flags
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

# Browser key -> Windows Virtual-Key code mapping
SPECIAL_VK_MAP: dict[str, int] = {
    "Backspace": 0x08,
    "Tab": 0x09,
    "Enter": 0x0D,
    "Shift": 0x10,
    "Control": 0x11,
    "Alt": 0x12,
    "Escape": 0x1B,
    " ": 0x20,
    "PageUp": 0x21,
    "PageDown": 0x22,
    "End": 0x23,
    "Home": 0x24,
    "ArrowLeft": 0x25,
    "ArrowUp": 0x26,
    "ArrowRight": 0x27,
    "ArrowDown": 0x28,
    "Insert": 0x2D,
    "Delete": 0x2E,
    "Meta": 0x5B,
    "F1": 0x70,
    "F2": 0x71,
    "F3": 0x72,
    "F4": 0x73,
    "F5": 0x74,
    "F6": 0x75,
    "F7": 0x76,
    "F8": 0x77,
    "F9": 0x78,
    "F10": 0x79,
    "F11": 0x7A,
    "F12": 0x7B,
}


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_ushort),
        ("wScan", ctypes.c_ushort),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", ctypes.c_ulong),
        ("wParamL", ctypes.c_ushort),
        ("wParamH", ctypes.c_ushort),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_long),
        ("dy", ctypes.c_long),
        ("mouseData", ctypes.c_ulong),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_ulong),
        ("union", _INPUT_UNION),
    ]


def _get_primary_screen_size() -> tuple[int, int]:
    user32 = ctypes.windll.user32
    return (int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1)))


def _move_cursor_norm(x: float, y: float) -> None:
    w, h = _get_primary_screen_size()
    px = max(0, min(w - 1, int(round(x * w))))
    py = max(0, min(h - 1, int(round(y * h))))
    ctypes.windll.user32.SetCursorPos(px, py)


def _send_unicode_char(ch: str) -> None:
    user32 = ctypes.windll.user32
    code = ord(ch)
    down = INPUT(type=INPUT_KEYBOARD)
    down.union.ki = KEYBDINPUT(wVk=0, wScan=code, dwFlags=KEYEVENTF_UNICODE, time=0, dwExtraInfo=None)
    up = INPUT(type=INPUT_KEYBOARD)
    up.union.ki = KEYBDINPUT(
        wVk=0, wScan=code, dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, time=0, dwExtraInfo=None
    )
    arr = (INPUT * 2)(down, up)
    user32.SendInput(2, ctypes.byref(arr), ctypes.sizeof(INPUT))


def _send_vk(vk: int, key_up: bool = False) -> None:
    flags = KEYEVENTF_KEYUP if key_up else 0
    ctypes.windll.user32.keybd_event(vk, 0, flags, 0)


def handle_remote_input(payload: dict[str, Any]) -> None:
    """Execute a mouse or keyboard action sent by the Teacher Dashboard."""
    if sys.platform != "win32":
        return

    action = str(payload.get("action") or "")
    user32 = ctypes.windll.user32

    if action == "mouse_move":
        _move_cursor_norm(float(payload.get("x", 0)), float(payload.get("y", 0)))
    elif action in ("mouse_down", "mouse_up", "mouse_click", "mouse_dblclick"):
        _move_cursor_norm(float(payload.get("x", 0)), float(payload.get("y", 0)))
        btn = str(payload.get("button", "left"))
        down_flag, up_flag = {
            "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
            "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
            "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
        }.get(btn, (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP))

        if action == "mouse_down":
            user32.mouse_event(down_flag, 0, 0, 0, 0)
        elif action == "mouse_up":
            user32.mouse_event(up_flag, 0, 0, 0, 0)
        elif action == "mouse_click":
            user32.mouse_event(down_flag, 0, 0, 0, 0)
            user32.mouse_event(up_flag, 0, 0, 0, 0)
        elif action == "mouse_dblclick":
            for _ in range(2):
                user32.mouse_event(down_flag, 0, 0, 0, 0)
                user32.mouse_event(up_flag, 0, 0, 0, 0)
    elif action == "mouse_wheel":
        delta = int(payload.get("delta", 0))
        user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, delta, 0)
    elif action == "key_press":
        key = str(payload.get("key") or "")
        ctrl = bool(payload.get("ctrl", False))
        alt = bool(payload.get("alt", False))
        shift = bool(payload.get("shift", False))

        if key in SPECIAL_VK_MAP:
            vk = SPECIAL_VK_MAP[key]
            if ctrl:
                _send_vk(0x11, False)
            if alt:
                _send_vk(0x12, False)
            if shift and key != "Shift":
                _send_vk(0x10, False)
            _send_vk(vk, False)
            _send_vk(vk, True)
            if shift and key != "Shift":
                _send_vk(0x10, True)
            if alt:
                _send_vk(0x12, True)
            if ctrl:
                _send_vk(0x11, True)
        elif len(key) == 1:
            if ctrl or alt:
                vk = ord(key.upper())
                if ctrl:
                    _send_vk(0x11, False)
                if alt:
                    _send_vk(0x12, False)
                _send_vk(vk, False)
                _send_vk(vk, True)
                if alt:
                    _send_vk(0x12, True)
                if ctrl:
                    _send_vk(0x11, True)
            else:
                # Unicode input supports Turkish characters (ğ, ü, ş, ı, İ, ö, ç) natively
                _send_unicode_char(key)


# --- Faz 4: Sınıf Kontrolü, Uygulama Kapatma, Wi-Fi, İnternet, USB, Güç & Temizlik ---

import os
import shutil
import subprocess
import tempfile
import xml.sax.saxutils as saxutils
from pathlib import Path
from typing import Callable

import psutil

PROTECTED_PROCESSES = {
    "system",
    "registry",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "services.exe",
    "lsass.exe",
    "winlogon.exe",
    "explorer.exe",
    "svchost.exe",
    "dwm.exe",
}

BROWSER_PROCESSES = {
    "chrome.exe",
    "msedge.exe",
    "firefox.exe",
    "opera.exe",
    "brave.exe",
}

ProgressCallback = Callable[[str, str], None]


def kill_target_process(pid: int | None, process_name: str, report: ProgressCallback) -> None:
    my_pid = os.getpid()
    killed = 0
    if pid:
        if pid == my_pid:
            report("error", "Ajanın kendisi kapatılamaz")
            return
        try:
            proc = psutil.Process(int(pid))
            if proc.name().lower() in PROTECTED_PROCESSES:
                report("error", f"Sistem süreci korunuyor: {proc.name()}")
                return
            proc.terminate()
            killed += 1
        except psutil.NoSuchProcess:
            report("error", f"Süreç bulunamadı (PID {pid})")
            return
    elif process_name:
        target_lower = process_name.lower()
        if target_lower in PROTECTED_PROCESSES:
            report("error", f"Sistem süreci korunuyor: {process_name}")
            return
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                if proc.info["pid"] == my_pid:
                    continue
                if (proc.info["name"] or "").lower() == target_lower:
                    proc.terminate()
                    killed += 1
            except Exception:
                continue

    if killed > 0:
        report("success", f"{killed} süreç kapatıldı ({process_name or pid})")
    else:
        report("error", f"Kapatılacak süreç bulunamadı ({process_name or pid})")


def connect_wifi(ssid: str, password: str, report: ProgressCallback) -> None:
    if sys.platform != "win32":
        # Pardus / Linux (NetworkManager nmcli)
        cmd = ["nmcli", "dev", "wifi", "connect", ssid]
        if password:
            cmd.extend(["password", password])
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore")
        if proc.returncode == 0:
            report("success", f"Wi-Fi ağına bağlanıldı (Pardus): {ssid}")
        else:
            report("error", f"nmcli Wi-Fi hatası: {(proc.stderr or proc.stdout).strip()[:160]}")
        return
    ssid_esc = saxutils.escape(ssid)
    pass_esc = saxutils.escape(password)
    if password:
        auth_block = f"""
            <authEncryption>
                <authentication>WPA2PSK</authentication>
                <encryption>AES</encryption>
                <useOneX>false</useOneX>
            </authEncryption>
            <sharedKey>
                <keyType>passPhrase</keyType>
                <protected>false</protected>
                <keyMaterial>{pass_esc}</keyMaterial>
            </sharedKey>"""
    else:
        auth_block = """
            <authEncryption>
                <authentication>open</authentication>
                <encryption>none</encryption>
                <useOneX>false</useOneX>
            </authEncryption>"""

    profile_xml = f"""<?xml version="1.0"?>
<WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1">
    <name>{ssid_esc}</name>
    <SSIDConfig>
        <SSID>
            <name>{ssid_esc}</name>
        </SSID>
    </SSIDConfig>
    <connectionType>ESS</connectionType>
    <connectionMode>auto</connectionMode>
    <MSM>
        <security>{auth_block}
        </security>
    </MSM>
</WLANProfile>
"""
    report("running", f"Wi-Fi profili ekleniyor: {ssid}")
    with tempfile.TemporaryDirectory(prefix="lab_wifi_") as tmp:
        xml_path = Path(tmp) / "profile.xml"
        xml_path.write_text(profile_xml, encoding="utf-8")
        add_proc = subprocess.run(
            ["netsh", "wlan", "add", "profile", f"filename={xml_path}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if add_proc.returncode != 0:
            report("error", f"Wi-Fi profili eklenemedi: {(add_proc.stderr or add_proc.stdout).strip()[:160]}")
            return

    conn_proc = subprocess.run(
        ["netsh", "wlan", "connect", f"name={ssid}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if conn_proc.returncode == 0:
        report("success", f"Wi-Fi ağına bağlanıldı: {ssid}")
    else:
        report("error", f"Wi-Fi bağlantı hatası: {(conn_proc.stderr or conn_proc.stdout).strip()[:160]}")


def set_internet_access(enabled: bool, teacher_host: str, report: ProgressCallback) -> None:
    if sys.platform != "win32":
        report("error", "İnternet kontrolü yalnızca Windows'ta desteklenir")
        return

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    # Always clean up previous LabManager firewall rules first
    for rule_name in ("LabManager_BlockInternet", "LabManager_AllowTeacher"):
        subprocess.run(
            ["netsh", "advfirewall", "firewall", "delete", "rule", f"name={rule_name}"],
            capture_output=True,
            creationflags=flags,
        )

    if enabled:
        subprocess.run(
            ["netsh", "advfirewall", "set", "allprofiles", "firewallpolicy", "blockinbound,allowoutbound"],
            capture_output=True,
            creationflags=flags,
        )
        report("success", "Dış internet erişimi açıldı")
        return

    # Allow Teacher Server IP explicitly before blocking outbound internet
    if teacher_host:
        subprocess.run(
            [
                "netsh",
                "advfirewall",
                "firewall",
                "add",
                "rule",
                "name=LabManager_AllowTeacher",
                "dir=out",
                "action=allow",
                f"remoteip={teacher_host}",
            ],
            capture_output=True,
            creationflags=flags,
        )
    res = subprocess.run(
        ["netsh", "advfirewall", "set", "allprofiles", "firewallpolicy", "blockinbound,blockoutbound"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
        creationflags=flags,
    )
    if res.returncode == 0:
        report("success", "Dış internet kesildi (öğretmen bağlantısı açık)")
    else:
        report("error", f"Güvenlik duvarı hatası (Yönetici yetkisi gerekir): {(res.stderr or res.stdout).strip()[:160]}")


def set_usb_storage(enabled: bool, report: ProgressCallback) -> None:
    if sys.platform != "win32":
        report("error", "USB kontrolü yalnızca Windows'ta desteklenir")
        return
    try:
        import winreg

        value = 3 if enabled else 4  # 3=Manual (enabled), 4=Disabled
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Services\USBSTOR",
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.SetValueEx(key, "Start", 0, winreg.REG_DWORD, value)
        report("success", "USB bellek erişimi açıldı" if enabled else "USB bellek erişimi kilitlendi")
    except PermissionError:
        report("error", "USB kontrolü için Yönetici yetkisi gerekiyor")
    except Exception as exc:
        report("error", f"USB ayar hatası: {exc}")


def run_power_action(action: str, report: ProgressCallback) -> None:
    if sys.platform != "win32":
        if action == "shutdown":
            report("success", "Pardus bilgisayar kapatılıyor...")
            subprocess.Popen(["shutdown", "-h", "now"])
        elif action == "restart":
            report("success", "Pardus bilgisayar yeniden başlatılıyor...")
            subprocess.Popen(["reboot"])
        else:
            report("error", f"Bilinmeyen güç komutu: {action}")
        return
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if action == "shutdown":
        report("success", "Bilgisayar kapatılıyor...")
        subprocess.Popen(["shutdown", "/s", "/f", "/t", "0"], creationflags=flags)
    elif action == "restart":
        report("success", "Bilgisayar yeniden başlatılıyor...")
        subprocess.Popen(["shutdown", "/r", "/f", "/t", "0"], creationflags=flags)
    else:
        report("error", f"Bilinmeyen güç komutu: {action}")


HOSTS_BEGIN = "# BEGIN DRAVAN_WEB_FILTER"
HOSTS_END = "# END DRAVAN_WEB_FILTER"


def set_website_filter(domains: list[str], report: ProgressCallback) -> None:
    """Block specified domains via OS hosts file (Windows & Pardus/Linux), or clear if empty."""
    hosts_path = (
        Path(os.environ.get("LAB_HOSTS_FILE"))
        if os.environ.get("LAB_HOSTS_FILE")
        else (
            Path(r"C:\Windows\System32\drivers\etc\hosts")
            if sys.platform == "win32"
            else Path("/etc/hosts")
        )
    )

    try:
        existing = hosts_path.read_text(encoding="utf-8", errors="ignore") if hosts_path.exists() else ""
        # Strip previous DrAvan filter block
        lines = existing.splitlines()
        cleaned: list[str] = []
        skip = False
        for line in lines:
            if line.strip() == HOSTS_BEGIN:
                skip = True
                continue
            if line.strip() == HOSTS_END:
                skip = False
                continue
            if not skip:
                cleaned.append(line)

        clean_domains: list[str] = []
        for d in domains:
            item = d.strip().lower()
            item = item.replace("https://", "").replace("http://", "").split("/")[0].strip()
            if item and "." in item:
                if item not in clean_domains:
                    clean_domains.append(item)
                if not item.startswith("www.") and f"www.{item}" not in clean_domains:
                    clean_domains.append(f"www.{item}")

        if clean_domains:
            cleaned.append("")
            cleaned.append(HOSTS_BEGIN)
            for dom in clean_domains:
                cleaned.append(f"0.0.0.0 {dom}")
            cleaned.append(HOSTS_END)

        hosts_path.write_text("\n".join(cleaned).rstrip() + "\n", encoding="utf-8")

        if sys.platform == "win32" and not os.environ.get("LAB_HOSTS_FILE"):
            subprocess.run(
                ["ipconfig", "/flushdns"],
                capture_output=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )

        if clean_domains:
            report("success", f"{len(clean_domains)} alan adı engellendi")
        else:
            report("success", "Tüm web sitesi engelleri kaldırıldı")
    except PermissionError:
        report("error", "Web sitesi engelleme için Yönetici (Admin) yetkisi gerekiyor")
    except Exception as exc:
        report("error", f"Web filtresi hatası: {exc}")


def run_class_cleanup(mode: str, report: ProgressCallback) -> None:
    from datetime import datetime

    closed = 0
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            if (proc.info["name"] or "").lower() in BROWSER_PROCESSES:
                proc.terminate()
                closed += 1
        except Exception:
            continue

    desktop_ov = os.environ.get("LAB_DESKTOP_DIR")
    desktop = Path(desktop_ov) if desktop_ov else Path(os.path.expanduser("~")) / "Desktop"
    docs_ov = os.environ.get("LAB_DOCS_DIR")
    docs = Path(docs_ov) if docs_ov else Path(os.path.expanduser("~")) / "Documents"
    dl_ov = os.environ.get("LAB_DOWNLOADS_DIR")
    downloads = Path(dl_ov) if dl_ov else Path(os.path.expanduser("~")) / "Downloads"

    protected_exts = {".lnk", ".url", ".ini"}
    protected_names = {"desktop.ini"}

    if mode == "archive":
        ts = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        archive_dir = docs / "Lab_Arsiv" / ts
        moved = 0
        if desktop.exists():
            for item in list(desktop.iterdir()):
                if item.name.lower() in protected_names:
                    continue
                if item.is_file() and item.suffix.lower() in protected_exts:
                    continue
                try:
                    archive_dir.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(item), str(archive_dir / item.name))
                    moved += 1
                except Exception:
                    continue
        report(
            "success",
            f"Arşivlendi: {moved} öğe Belgeler\\Lab_Arsiv\\{ts} klasörüne taşındı ({closed} tarayıcı kapatıldı)",
        )
        return

    if mode == "full_wipe":
        removed = 0
        if desktop.exists():
            for item in list(desktop.iterdir()):
                if item.name.lower() in protected_names:
                    continue
                if item.is_file() and item.suffix.lower() in protected_exts:
                    continue
                try:
                    if item.is_file():
                        item.unlink()
                    elif item.is_dir():
                        shutil.rmtree(item, ignore_errors=True)
                    removed += 1
                except Exception:
                    continue
        if downloads.exists():
            for item in list(downloads.iterdir()):
                try:
                    if item.is_file():
                        item.unlink()
                    elif item.is_dir():
                        shutil.rmtree(item, ignore_errors=True)
                    removed += 1
                except Exception:
                    continue
        report("success", f"Tam temizlik bitti: {closed} tarayıcı kapatıldı, {removed} dosya/klasör silindi")
        return

    # Default: "lesson_only"
    lesson_dir = desktop / "Ders_Dosyalari"
    removed_files = 0
    if lesson_dir.exists():
        for item in lesson_dir.iterdir():
            try:
                if item.is_file():
                    item.unlink()
                    removed_files += 1
                elif item.is_dir():
                    shutil.rmtree(item, ignore_errors=True)
                    removed_files += 1
            except Exception:
                continue
    report("success", f"Temizlik bitti: {closed} tarayıcı kapatıldı, {removed_files} ders dosyası temizlendi")


def enforce_banned_processes(banned_names: list[str], report: ProgressCallback) -> None:
    my_pid = os.getpid()
    banned_set = {b.strip().lower() for b in banned_names if b.strip()}
    killed_names: list[str] = []
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            if proc.info["pid"] == my_pid:
                continue
            pname = (proc.info["name"] or "").lower()
            if pname in banned_set and pname not in PROTECTED_PROCESSES:
                proc.terminate()
                killed_names.append(pname)
        except Exception:
            continue
    if killed_names:
        report("success", f"Yasaklı uygulamalar kapatıldı: {', '.join(sorted(set(killed_names)))}")
    else:
        report("success", "Yasaklı çalışan uygulama bulunmadı")


def prepare_student_folder() -> None:
    desktop_ov = os.environ.get("LAB_DESKTOP_DIR")
    desktop = Path(desktop_ov) if desktop_ov else Path(os.path.expanduser("~")) / "Desktop"
    try:
        (desktop / "Odev").mkdir(parents=True, exist_ok=True)
    except Exception:
        pass


def set_audio_mute(muted: bool, report: ProgressCallback) -> None:
    """Mute or unmute system master audio on Windows (CoreAudio) or Pardus/Linux (pactl)."""
    if sys.platform != "win32":
        val = "1" if muted else "0"
        proc = subprocess.run(
            ["pactl", "set-sink-mute", "@DEFAULT_SINK@", val],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
        )
        if proc.returncode == 0:
            report("success", "Ses kapatıldı (Pardus)" if muted else "Ses açıldı (Pardus)")
        else:
            report("error", f"Ses kontrolü hatası: {(proc.stderr or proc.stdout).strip()[:140]}")
        return

    ps_flag = "$true" if muted else "$false"
    ps_script = f"""
$code = @'
using System;
using System.Runtime.InteropServices;
[Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioEndpointVolume {{
    int f(); int g(); int h(); int i(); int j(); int k(); int l(); int m(); int n(); int o(); int p();
    int SetMute([MarshalAs(UnmanagedType.Bool)] bool bMute, Guid pguidEventContext);
}}
[Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDevice {{
    int Activate(ref Guid iid, int dwClsCtx, IntPtr pActivationParams, [MarshalAs(UnmanagedType.IUnknown)] out object ppInterface);
}}
[Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceEnumerator {{
    int f();
    int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice ppDevice);
}}
[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")]
class MMDeviceEnumeratorComObject {{}}
public class AudioHelper {{
    public static void SetMute(bool mute) {{
        var enumerator = (IMMDeviceEnumerator)(new MMDeviceEnumeratorComObject());
        IMMDevice dev;
        enumerator.GetDefaultAudioEndpoint(0, 1, out dev);
        var iid = typeof(IAudioEndpointVolume).GUID;
        object obj;
        dev.Activate(ref iid, 23, IntPtr.Zero, out obj);
        ((IAudioEndpointVolume)obj).SetMute(mute, Guid.Empty);
    }}
}}
'@
Add-Type -TypeDefinition $code -Language CSharp
[AudioHelper]::SetMute({ps_flag})
"""
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
        timeout=15,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if proc.returncode == 0:
        report("success", "Ses kapatıldı (Sessiz)" if muted else "Ses açıldı")
    else:
        report("error", f"Ses kontrolü hatası: {(proc.stderr or proc.stdout).strip()[:140]}")
