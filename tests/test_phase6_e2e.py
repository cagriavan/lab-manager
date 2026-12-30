"""End-to-end verification for Faz 6 (Teacher Auth, Custom Desk Numbering, Exe Packaging)."""

from __future__ import annotations

import http.cookiejar
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PYTHON = str(PROJECT_ROOT / "venv" / "Scripts" / "python.exe")
BASE = "http://127.0.0.1:8080"


def main() -> None:
    tmp_cfg = PROJECT_ROOT / "tests" / "_tmp_agent_f6.json"
    srv_cfg_path = PROJECT_ROOT / "teacher_server" / "server_config.json"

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
                with urllib.request.urlopen(f"{BASE}/api/health", timeout=2) as r:
                    if json.loads(r.read().decode("utf-8")).get("status") == "ok":
                        break
            except Exception:
                time.sleep(0.3)

        srv_cfg = json.loads(srv_cfg_path.read_text(encoding="utf-8"))
        password = srv_cfg["teacher_password"]
        token = srv_cfg["lab_token"]

        # 1. Verify unauthenticated access to /api/clients returns 401
        try:
            urllib.request.urlopen(f"{BASE}/api/clients", timeout=5)
            raise AssertionError("Şifresiz /api/clients erişimi 401 dönmeliydi!")
        except urllib.error.HTTPError as e:
            assert e.code == 401
        print("[OK] Yetkisiz erişim 401 ile engellendi.")

        # 2. Verify wrong password fails, right password sets session cookie
        cj = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

        bad_req = urllib.request.Request(
            f"{BASE}/api/auth/login",
            data=json.dumps({"password": "yanlis_sifre"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            opener.open(bad_req, timeout=5)
            raise AssertionError("Yanlış şifre kabul edilmemeliydi!")
        except urllib.error.HTTPError as e:
            assert e.code == 401

        good_req = urllib.request.Request(
            f"{BASE}/api/auth/login",
            data=json.dumps({"password": password}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(good_req, timeout=5) as r:
            assert json.loads(r.read().decode("utf-8")).get("ok") is True
        print("[OK] Öğretmen giriş şifresi doğrulandı.")

        # 3. Verify custom desk number (PC-09 -> row 1, col 2) from config.json
        tmp_cfg.write_text(
            json.dumps(
                {
                    "server_url": "ws://127.0.0.1:8080/ws/agent",
                    "lab_token": token,
                    "hostname": "PC-09",
                    "client_id": "PC-09-TESTF6",
                    "seat_number": 9,
                    "telemetry_interval_sec": 2.0,
                    "reconnect_interval_sec": 5.0,
                }
            ),
            encoding="utf-8",
        )
        agent_env = {**os.environ, "LAB_HEADLESS": "1", "LAB_AGENT_CONFIG": str(tmp_cfg)}
        agent_proc = subprocess.Popen(
            [PYTHON, "-m", "student_agent.agent"],
            cwd=str(PROJECT_ROOT),
            env=agent_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

        found = None
        for _ in range(30):
            with opener.open(f"{BASE}/api/clients", timeout=5) as r:
                clients = json.loads(r.read().decode("utf-8"))["clients"]
            for c in clients:
                if c["client_id"] == "PC-09-TESTF6" and c["online"]:
                    found = c
                    break
            if found:
                break
            time.sleep(0.3)

        assert found is not None, "PC-09 ajanı bağlanamadı"
        assert found["hostname"] == "PC-09"
        assert found["seat_row"] == 1 and found["seat_col"] == 2, f"Beklenen (1,2), gelen ({found['seat_row']},{found['seat_col']})"
        print("[OK] Masa numarası (PC-09 -> Sıra 2, Masa 3) otomatik yerleşimi doğrulandı.")

        # 4. Verify standalone executables exist in dist/
        teacher_exe = PROJECT_ROOT / "dist" / "LabManager-Ogretmen.exe"
        student_exe = PROJECT_ROOT / "dist" / "LabManager-Ogrenci.exe"
        assert teacher_exe.exists() and teacher_exe.stat().st_size > 1_000_000, "LabManager-Ogretmen.exe eksik"
        assert student_exe.exists() and student_exe.stat().st_size > 1_000_000, "LabManager-Ogrenci.exe eksik"
        print(
            f"[OK] Tek .exe paketleri doğrulandı: "
            f"Ogretmen={teacher_exe.stat().st_size / (1024*1024):.1f} MB, "
            f"Ogrenci={student_exe.stat().st_size / (1024*1024):.1f} MB"
        )
        print("\n=== FAZ 6 TÜM TESTLER BAŞARILI ===")
    finally:
        if tmp_cfg.exists():
            tmp_cfg.unlink(missing_ok=True)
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
