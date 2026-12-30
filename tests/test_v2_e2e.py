"""End-to-end smoke test for v2 (Student File Upload, Message Delete/Clear, Quiz, Inventory CSV)."""

from __future__ import annotations

import http.cookiejar
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
from student_agent.installer import upload_student_file

PYTHON = str(PROJECT_ROOT / "venv" / "Scripts" / "python.exe")
PORT = 18092
BASE = f"http://127.0.0.1:{PORT}"


def main() -> None:
    scfg = json.loads((PROJECT_ROOT / "teacher_server" / "server_config.json").read_text(encoding="utf-8"))
    tmp_file = PROJECT_ROOT / "tests" / "_tmp_student_upload.txt"
    tmp_file.write_text("Ogrenciden ogretmene odev dosyasi!", encoding="utf-8")

    server_proc = subprocess.Popen(
        [
            PYTHON,
            "-c",
            f"import uvicorn; from teacher_server.main import app; uvicorn.run(app, host='127.0.0.1', port={PORT}, log_level='warning')",
        ],
        cwd=str(PROJECT_ROOT),
    )
    try:
        for _ in range(30):
            try:
                urllib.request.urlopen(f"{BASE}/api/health", timeout=1)
                break
            except Exception:
                time.sleep(0.3)

        cj = http.cookiejar.CookieJar()
        op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
        login_req = urllib.request.Request(
            f"{BASE}/api/auth/login",
            data=json.dumps({"password": scfg["teacher_password"]}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        op.open(login_req)

        # 1. Student -> Teacher file upload
        fname = upload_student_file(BASE, scfg["lab_token"], "PC-01-V2", str(tmp_file))
        assert fname == "_tmp_student_upload.txt"
        msgs = json.loads(op.open(f"{BASE}/api/messages").read().decode())["messages"]
        file_msg = next((m for m in msgs if "/api/student-files/download/" in m["text"]), None)
        assert file_msg is not None, "Öğrenci dosya mesajı düşmedi"
        dl_url = file_msg["text"].split("||")[1].strip()
        downloaded = op.open(f"{BASE}{dl_url}").read().decode("utf-8")
        assert downloaded == "Ogrenciden ogretmene odev dosyasi!"
        print("[OK] Öğrenci -> Öğretmen dosya gönderme ve indirme doğrulandı.")

        # 2. Delete single message & clear all messages
        del_req = urllib.request.Request(f"{BASE}/api/messages/{file_msg['id']}", method="DELETE")
        assert json.loads(op.open(del_req).read().decode())["ok"] is True
        clr_req = urllib.request.Request(f"{BASE}/api/messages", method="DELETE")
        assert json.loads(op.open(clr_req).read().decode())["ok"] is True
        assert len(json.loads(op.open(f"{BASE}/api/messages").read().decode())["messages"]) == 0
        print("[OK] Tekil mesaj silme ve tüm mesajları temizleme doğrulandı.")

        # 3. Mini Quiz start & stop
        q_req = urllib.request.Request(
            f"{BASE}/api/quiz/start",
            data=json.dumps({"question": "Konu anlaşıldı mı?", "options": ["Evet", "Hayır"]}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        q_res = json.loads(op.open(q_req).read().decode())
        assert q_res["ok"] and q_res["quiz"]["active"] is True
        op.open(urllib.request.Request(f"{BASE}/api/quiz/stop", method="POST"))
        print("[OK] Hızlı Mini Quiz başlatma ve durdurma doğrulandı.")

        # 4. Hardware & Disk Inventory CSV export
        csv_text = op.open(f"{BASE}/api/inventory/export.csv").read().decode("utf-8-sig")
        assert "Bilgisayar;Öğrenci;Durum;IP;MAC" in csv_text and "Disk C %" in csv_text
        print("[OK] Donanım ve Disk Sağlığı Envanteri (Excel CSV) doğrulandı.")

        print("\n=== v2 TÜM TESTLER BAŞARILI ===")
    finally:
        tmp_file.unlink(missing_ok=True)
        server_proc.terminate()
        try:
            server_proc.wait(timeout=5)
        except Exception:
            server_proc.kill()


if __name__ == "__main__":
    main()
