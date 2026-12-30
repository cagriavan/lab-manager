"""Silent software installation (winget / .msi / .exe), file distribution, collection, and URL opener."""

from __future__ import annotations

import io
import os
import shlex
import subprocess
import tempfile
import urllib.request
import uuid
import webbrowser
import zipfile
from pathlib import Path
from typing import Callable
from urllib.parse import quote, urlencode

ProgressCallback = Callable[[str, str], None]


def _desktop_dir() -> Path:
    override = os.environ.get("LAB_DESKTOP_DIR")
    if override:
        return Path(override)
    return Path(os.path.expanduser("~")) / "Desktop"


def _download_file(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=180) as resp, dest.open("wb") as out:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            out.write(chunk)


def _upload_multipart_file(
    url: str,
    field_name: str,
    filename: str,
    data: bytes,
    content_type: str = "application/zip",
) -> None:
    boundary = f"----LabManager{uuid.uuid4().hex}"
    body = io.BytesIO()
    body.write(f"--{boundary}\r\n".encode("utf-8"))
    body.write(
        f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'.encode("utf-8")
    )
    body.write(f"Content-Type: {content_type}\r\n\r\n".encode("utf-8"))
    body.write(data)
    body.write(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    payload = body.getvalue()

    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        if resp.status >= 400:
            raise RuntimeError(f"Sunucu yükleme hatası: HTTP {resp.status}")


def upload_student_file(http_base: str, token: str, client_id: str, file_path: str) -> str:
    p = Path(file_path)
    if not p.exists() or not p.is_file():
        raise FileNotFoundError(f"Dosya bulunamadı: {file_path}")
    data = p.read_bytes()
    query = urlencode({"token": token, "client_id": client_id})
    url = f"{http_base}/api/student-files/upload?{query}"
    _upload_multipart_file(url, "file", p.name, data, content_type="application/octet-stream")
    return p.name


def run_capture_hd_screenshot(
    http_base: str,
    token: str,
    client_id: str,
    task_id: str,
    report: ProgressCallback,
) -> None:
    from student_agent.screen import capture_full_hd_png_bytes

    report("running", "Tam çözünürlüklü ekran görüntüsü alınıyor...")
    png_bytes = capture_full_hd_png_bytes()
    query = urlencode({"token": token, "client_id": client_id, "task_id": task_id})
    url = f"{http_base}/api/screenshots/upload?{query}"
    _upload_multipart_file(url, "file", "screenshot.png", png_bytes, content_type="image/png")
    report("success", "Tam çözünürlüklü (HD) ekran görüntüsü kaydedildi")


def list_shared_folder_files(http_base: str, token: str) -> dict:
    import json

    url = f"{http_base}/api/shared-folder?{urlencode({'token': token})}"
    with urllib.request.urlopen(url, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def upload_to_shared_folder(http_base: str, token: str, client_id: str, file_path: str) -> str:
    p = Path(file_path)
    data = p.read_bytes()
    query = urlencode({"token": token, "client_id": client_id})
    url = f"{http_base}/api/shared-folder/upload?{query}"
    _upload_multipart_file(url, "file", p.name, data, content_type="application/octet-stream")
    return p.name


def download_from_shared_folder(http_base: str, token: str, filename: str) -> Path:
    url = f"{http_base}/api/shared-folder/download/{quote(filename)}?{urlencode({'token': token})}"
    target_dir = _desktop_dir() / "Ortak_Alan"
    target_dir.mkdir(parents=True, exist_ok=True)
    dest = target_dir / Path(filename).name
    _download_file(url, dest)
    return dest


def run_winget_install(winget_id: str, report: ProgressCallback) -> None:
    import sys as _sys

    if _sys.platform != "win32":
        # Pardus / Linux apt-get package install
        report("installing", f"apt ile kuruluyor (Pardus): {winget_id}")
        proc = subprocess.run(
            ["apt-get", "install", "-y", winget_id],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=600,
        )
        if proc.returncode == 0:
            report("success", f"Kuruldu (Pardus): {winget_id}")
        else:
            tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-2:]
            report("error", f"apt hatası ({proc.returncode}): {' | '.join(tail)[:200]}")
        return

    report("installing", f"winget ile kuruluyor: {winget_id}")
    cmd = [
        "winget",
        "install",
        "--id",
        winget_id,
        "--exact",
        "--silent",
        "--accept-package-agreements",
        "--accept-source-agreements",
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
        timeout=600,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if proc.returncode == 0:
        report("success", f"Kuruldu: {winget_id}")
    else:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-2:]
        msg = " | ".join(tail)[:220] or f"Çıkış kodu: {proc.returncode}"
        report("error", f"winget hatası ({proc.returncode}): {msg}")


def run_file_install(
    http_base: str,
    token: str,
    filename: str,
    silent_args: str,
    report: ProgressCallback,
) -> None:
    report("downloading", f"İndiriliyor: {filename}")
    download_url = f"{http_base}/api/packages/download/{quote(filename)}?{urlencode({'token': token})}"

    with tempfile.TemporaryDirectory(prefix="lab_install_") as tmpdir:
        local_path = Path(tmpdir) / Path(filename).name
        _download_file(download_url, local_path)

        ext = local_path.suffix.lower()
        if ext == ".deb":
            cmd = ["dpkg", "-i", str(local_path)]
        elif ext == ".msi":
            extra = shlex.split(silent_args) if silent_args else ["/qn", "/norestart"]
            cmd = ["msiexec", "/i", str(local_path), *extra]
        elif ext in (".bat", ".cmd"):
            cmd = ["cmd.exe", "/c", str(local_path)]
            if silent_args:
                cmd.extend(shlex.split(silent_args))
        elif ext == ".ps1":
            cmd = ["powershell", "-ExecutionPolicy", "Bypass", "-File", str(local_path)]
            if silent_args:
                cmd.extend(shlex.split(silent_args))
        else:
            extra = shlex.split(silent_args) if silent_args else ["/S"]
            cmd = [str(local_path), *extra]

        report("installing", f"Kuruluyor: {filename}")
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=600,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        # msiexec returns 0 (success) or 3010 (success, reboot recommended)
        if proc.returncode in (0, 3010):
            report("success", f"Kurulum tamamlandı: {filename}")
        else:
            tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-2:]
            msg = " | ".join(tail)[:220] or f"Çıkış kodu: {proc.returncode}"
            report("error", f"Kurulum hatası ({proc.returncode}): {msg}")


def run_distribute_file(
    http_base: str,
    token: str,
    filename: str,
    target_subfolder: str,
    report: ProgressCallback,
) -> None:
    report("downloading", f"Dosya indiriliyor: {filename}")
    download_url = f"{http_base}/api/packages/download/{quote(filename)}?{urlencode({'token': token})}"
    target_dir = _desktop_dir() / target_subfolder
    target_dir.mkdir(parents=True, exist_ok=True)
    dest = target_dir / Path(filename).name
    _download_file(download_url, dest)
    report("success", f"Masaüstü\\{target_subfolder}\\{dest.name} konumuna kaydedildi")


def run_collect_files(
    http_base: str,
    token: str,
    client_id: str,
    task_id: str,
    source_subfolder: str,
    report: ProgressCallback,
) -> None:
    source_dir = _desktop_dir() / source_subfolder
    if not source_dir.exists():
        report("error", f"Klasör bulunamadı: Masaüstü\\{source_subfolder}")
        return

    files = [p for p in source_dir.rglob("*") if p.is_file()]
    if not files:
        report("error", f"Klasör boş: Masaüstü\\{source_subfolder}")
        return

    report("running", f"{len(files)} dosya paketleniyor...")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in files:
            arcname = file_path.relative_to(source_dir).as_posix()
            zf.write(file_path, arcname=arcname)

    report("running", "Öğretmen bilgisayarına yükleniyor...")
    query = urlencode({"token": token, "client_id": client_id, "task_id": task_id})
    upload_url = f"{http_base}/api/submissions/upload?{query}"
    _upload_multipart_file(upload_url, "file", f"{source_subfolder}.zip", buf.getvalue())
    report("success", f"{len(files)} dosya öğretmene gönderildi")


def run_open_url(url: str, report: ProgressCallback) -> None:
    webbrowser.open(url)
    report("success", f"Açıldı: {url}")


def run_self_update(http_base: str, token: str, filename: str, report: ProgressCallback) -> None:
    import sys

    if not getattr(sys, "frozen", False):
        report("error", "Uzaktan güncelleme yalnızca paketlenmiş (.exe) ajanlarda çalışır")
        return

    report("downloading", f"Yeni ajan sürümü indiriliyor: {filename}")
    download_url = f"{http_base}/api/packages/download/{quote(filename)}?{urlencode({'token': token})}"
    current_exe = Path(sys.executable).resolve()
    new_exe = current_exe.with_suffix(".exe.new")
    _download_file(download_url, new_exe)

    updater_bat = current_exe.parent / "_apply_update.bat"
    updater_bat.write_text(
        "@echo off\r\n"
        "ping -n 3 127.0.0.1 >nul\r\n"
        "for /L %%i in (1,1,15) do (\r\n"
        f'  move /y "{new_exe}" "{current_exe}" >nul 2>&1\r\n'
        f'  if not exist "{new_exe}" goto :launch\r\n'
        "  ping -n 2 127.0.0.1 >nul\r\n"
        ")\r\n"
        ":launch\r\n"
        f'start "" /D "{current_exe.parent}" "{current_exe}"\r\n'
        'del "%~f0"\r\n',
        encoding="utf-8",
    )
    report("success", "Yeni sürüm indirildi, ajan kendini güncelliyor...")
    import time as _t

    _t.sleep(0.5)
    subprocess.Popen(
        ["cmd.exe", "/c", str(updater_bat)],
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200),
    )
    os._exit(0)


def run_agent_control(action: str, report: ProgressCallback) -> None:
    import sys
    import time

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if action == "uninstall":
        subprocess.run(
            ["schtasks", "/Delete", "/TN", "LabManagerStudentAgent", "/F"],
            capture_output=True,
            creationflags=flags,
        )
        report("success", "Öğrenci ajanı kaldırılıyor ve kapatılıyor...")
        time.sleep(0.6)
        if getattr(sys, "frozen", False):
            install_dir = Path(sys.executable).resolve().parent
            cleanup_bat = Path(tempfile.gettempdir()) / f"_lab_uninstall_{uuid.uuid4().hex[:6]}.bat"
            cleanup_bat.write_text(
                "@echo off\r\n"
                "ping -n 4 127.0.0.1 >nul\r\n"
                f'rmdir /s /q "{install_dir}" >nul 2>&1\r\n'
                'del "%~f0"\r\n',
                encoding="utf-8",
            )
            subprocess.Popen(
                ["cmd.exe", "/c", str(cleanup_bat)],
                creationflags=flags | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200),
            )
        os._exit(0)
    else:
        report("success", "Öğrenci ajanı kapatılıyor...")
        time.sleep(0.6)
        os._exit(0)
