"""End-to-end smoke test for Faz 3 (Package Deploy, File Distribute, Homework Collect)."""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import time
import urllib.parse
import urllib.request
import uuid
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PYTHON = str(PROJECT_ROOT / "venv" / "Scripts" / "python.exe")
BASE = "http://127.0.0.1:8080"


def http_json(url: str, method: str = "GET", body: dict | None = None) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def upload_file(url: str, filename: str, content: bytes) -> dict:
    boundary = f"----TestBoundary{uuid.uuid4().hex}"
    buf = io.BytesIO()
    buf.write(f"--{boundary}\r\n".encode("utf-8"))
    buf.write(f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode("utf-8"))
    buf.write(b"Content-Type: application/octet-stream\r\n\r\n")
    buf.write(content)
    buf.write(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    req = urllib.request.Request(
        url,
        data=buf.getvalue(),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def wait_task_done(task_id: str, timeout: float = 15.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        tasks = http_json(f"{BASE}/api/tasks")["tasks"]
        for t in tasks:
            if t["task_id"] == task_id and t["status"] in ("success", "error"):
                return t
        time.sleep(0.25)
    raise RuntimeError(f"Task {task_id} zaman aşımına uğradı")


def main() -> None:
    test_subfolder = "_LabManagerTestDist"
    fake_desktop = PROJECT_ROOT / "tests" / "_tmp_desktop"
    fake_desktop.mkdir(parents=True, exist_ok=True)
    desktop_test_dir = fake_desktop / test_subfolder
    agent_env = {**os.environ, "LAB_DESKTOP_DIR": str(fake_desktop)}
    server_proc = subprocess.Popen(
        [PYTHON, "-m", "teacher_server.main"],
        cwd=str(PROJECT_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    agent_proc = None
    try:
        for _ in range(30):
            try:
                if http_json(f"{BASE}/api/health").get("status") == "ok":
                    break
            except Exception:
                time.sleep(0.3)

        agent_proc = subprocess.Popen(
            [PYTHON, "-m", "student_agent.agent"],
            cwd=str(PROJECT_ROOT),
            env=agent_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

        # Wait for online client
        for _ in range(30):
            clients = [c for c in http_json(f"{BASE}/api/clients")["clients"] if c["online"]]
            if clients:
                break
            time.sleep(0.3)
        assert clients, "Öğrenci ajanı bağlanamadı"

        # 1. Upload & silent install test script (.bat)
        up1 = upload_file(f"{BASE}/api/packages/upload", "test_installer.bat", b"@echo off\r\necho KURULDU\r\nexit /b 0\r\n")
        assert up1["ok"]
        res_inst = http_json(
            f"{BASE}/api/actions/install-package",
            method="POST",
            body={"mode": "file", "filename": "test_installer.bat"},
        )
        t1 = wait_task_done(res_inst["tasks"][0]["task_id"])
        assert t1["status"] == "success", f"Kurulum başarısız: {t1}"
        print("[OK] Sessiz paket kurulumu doğrulandı:", t1["message"])

        # 2. Upload & distribute lesson file to Desktop subfolder
        up2 = upload_file(f"{BASE}/api/packages/upload", "ders_notu.txt", "Merhaba Laboratuvar!".encode("utf-8"))
        assert up2["ok"]
        res_dist = http_json(
            f"{BASE}/api/actions/distribute-file",
            method="POST",
            body={"filename": "ders_notu.txt", "target_subfolder": test_subfolder},
        )
        t2 = wait_task_done(res_dist["tasks"][0]["task_id"])
        assert t2["status"] == "success", f"Dosya gönderme başarısız: {t2}"
        assert (desktop_test_dir / "ders_notu.txt").exists(), "Dosya masaüstüne ulaşmadı"
        print("[OK] Ders dosyası dağıtımı doğrulandı:", t2["message"])

        # 3. Collect files back from student Desktop subfolder
        res_col = http_json(
            f"{BASE}/api/actions/collect-files",
            method="POST",
            body={"source_subfolder": test_subfolder},
        )
        t3 = wait_task_done(res_col["tasks"][0]["task_id"])
        assert t3["status"] == "success", f"Ödev toplama başarısız: {t3}"
        subs = http_json(f"{BASE}/api/submissions")["submissions"]
        assert subs, "Toplanan ödev listesi boş"
        latest = subs[0]
        encoded_path = urllib.parse.quote(latest["path"], safe="/")
        with urllib.request.urlopen(f"{BASE}/api/submissions/download/{encoded_path}", timeout=10) as r:
            zip_bytes = r.read()
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            assert "ders_notu.txt" in zf.namelist()
            assert zf.read("ders_notu.txt").decode("utf-8") == "Merhaba Laboratuvar!"
        print("[OK] Ödev/dosya toplama ve ZIP doğrulaması başarılı:", latest["filename"])

        # Clean up test packages
        http_json(f"{BASE}/api/packages/test_installer.bat", method="DELETE")
        http_json(f"{BASE}/api/packages/ders_notu.txt", method="DELETE")
        print("\n=== FAZ 3 TÜM TESTLER BAŞARILI ===")
    finally:
        if fake_desktop.exists():
            shutil.rmtree(fake_desktop, ignore_errors=True)
        if agent_proc is not None:
            agent_proc.terminate()
            try:
                agent_proc.wait(timeout=5)
            except Exception:
                agent_proc.kill()
        server_proc.terminate()
        try:
            server_proc.wait(timeout=5)
        except Exception:
            server_proc.kill()


if __name__ == "__main__":
    main()
