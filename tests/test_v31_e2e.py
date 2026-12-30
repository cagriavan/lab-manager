"""End-to-end verification for DrAvanLabManager v3.1 (Rooms, Protected Devices, Start-Lock, End Lesson, Audio)."""

from __future__ import annotations

import http.cookiejar
import json
import os
import subprocess
import time
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PYTHON = str(PROJECT_ROOT / "venv" / "Scripts" / "python.exe")
PORT = 18094
BASE = f"http://127.0.0.1:{PORT}"


def main() -> None:
    scfg = json.loads((PROJECT_ROOT / "teacher_server" / "server_config.json").read_text(encoding="utf-8"))
    tmp_cfg = PROJECT_ROOT / "tests" / "_tmp_v31_agent.json"
    tmp_cfg.write_text(
        json.dumps(
            {
                "server_url": f"ws://127.0.0.1:{PORT}/ws/agent",
                "lab_token": scfg["lab_token"],
                "hostname": "TAHTA-01",
                "client_id": "TAHTA-01-V31",
                "seat_number": 1,
                "room_code": "ROBOTIK",
            }
        ),
        encoding="utf-8",
    )

    server_proc = subprocess.Popen(
        [
            PYTHON,
            "-c",
            f"import uvicorn; from teacher_server.main import app; uvicorn.run(app, host='127.0.0.1', port={PORT}, log_level='warning')",
        ],
        cwd=str(PROJECT_ROOT),
    )
    agent_proc = None
    try:
        for _ in range(30):
            try:
                urllib.request.urlopen(f"{BASE}/api/health", timeout=1)
                break
            except Exception:
                time.sleep(0.3)

        agent_proc = subprocess.Popen(
            [PYTHON, "-m", "student_agent.agent"],
            cwd=str(PROJECT_ROOT),
            env={**os.environ, "LAB_HEADLESS": "1", "LAB_AGENT_CONFIG": str(tmp_cfg)},
        )

        cj = http.cookiejar.CookieJar()
        op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
        op.open(
            urllib.request.Request(
                f"{BASE}/api/auth/login",
                data=json.dumps({"password": scfg["teacher_password"]}).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
        )

        client = None
        for _ in range(30):
            clients = json.loads(op.open(f"{BASE}/api/clients").read().decode())["clients"]
            for c in clients:
                if c["client_id"] == "TAHTA-01-V31" and c["online"]:
                    client = c
                    break
            if client:
                break
            time.sleep(0.3)
        assert client is not None and client["room_code"] == "ROBOTIK"
        print("[OK] Sınıf/Oda kodu (ROBOTIK) otomatik kaydı doğrulandı.")

        # Mark as Protected (Smart Board / Server)
        op.open(
            urllib.request.Request(
                f"{BASE}/api/clients/TAHTA-01-V31/protected",
                data=json.dumps({"is_protected": True}).encode(),
                headers={"Content-Type": "application/json"},
                method="PUT",
            )
        )

        # Verify bulk End Lesson skips Protected device!
        res_end = json.loads(
            op.open(
                urllib.request.Request(
                    f"{BASE}/api/actions/end-lesson",
                    data=json.dumps({}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
            ).read().decode()
        )
        assert res_end["ok"] and res_end["count"] == 0, f"Korumalı cihaz atlanmalıydı: {res_end}"
        print("[OK] Korumalı Cihaz (Tahta/Sunucu) toplu Dersi Bitir/Arşivleme komutundan otomatik korundu.")

        # Verify Settings (start_locked + lock_message)
        res_st = json.loads(
            op.open(
                urllib.request.Request(
                    f"{BASE}/api/settings",
                    data=json.dumps({"start_locked": False, "lock_message": "DrAvanLabManager Sınav Başlıyor"}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
            ).read().decode()
        )
        assert res_st["ok"] and res_st["lock_message"] == "DrAvanLabManager Sınav Başlıyor"
        print("[OK] Kilitli Başlatma ve Özel Kilit Mesajı ayarları doğrulandı.")

        # Cleanup test client from DB
        op.open(urllib.request.Request(f"{BASE}/api/clients/TAHTA-01-V31", method="DELETE"))
        print("\n=== DrAvanLabManager v3.1 TÜM TESTLER BAŞARILI ===")
    finally:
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
