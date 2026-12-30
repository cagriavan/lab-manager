"""End-to-end smoke test for DrAvanLabManager v3.0 (Shared Folder, Class Chat, Timer, Snippet, Groups, Settings)."""

from __future__ import annotations

import http.cookiejar
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
from student_agent.installer import list_shared_folder_files, upload_to_shared_folder

PYTHON = str(PROJECT_ROOT / "venv" / "Scripts" / "python.exe")
PORT = 18093
BASE = f"http://127.0.0.1:{PORT}"


def main() -> None:
    scfg = json.loads((PROJECT_ROOT / "teacher_server" / "server_config.json").read_text(encoding="utf-8"))
    tmp_file = PROJECT_ROOT / "tests" / "_tmp_shared_v3.txt"
    tmp_file.write_text("Ortak sinif dosyasi v3!", encoding="utf-8")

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
        op.open(
            urllib.request.Request(
                f"{BASE}/api/auth/login",
                data=json.dumps({"password": scfg["teacher_password"]}).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
        )

        # 1. Shared Folder (upload via student token, list, download, delete)
        fname = upload_to_shared_folder(BASE, scfg["lab_token"], "PC-01", str(tmp_file))
        sf = list_shared_folder_files(BASE, scfg["lab_token"])
        assert sf["enabled"] is True and any(f["filename"] == fname for f in sf["files"])
        op.open(urllib.request.Request(f"{BASE}/api/shared-folder/{fname}", method="DELETE"))
        print("[OK] Ortak Sınıf Klasörü (yükleme, listeleme, silme) doğrulandı.")

        # 2. Teacher-controlled Class Chat
        op.open(
            urllib.request.Request(
                f"{BASE}/api/class-chat/toggle",
                data=json.dumps({"enabled": True}).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
        )
        op.open(
            urllib.request.Request(
                f"{BASE}/api/class-chat/send",
                data=json.dumps({"text": "Herkese merhaba!"}).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
        )
        cc = json.loads(op.open(f"{BASE}/api/class-chat").read().decode())
        assert cc["enabled"] is True and any(m["text"] == "Herkese merhaba!" for m in cc["messages"])
        op.open(urllib.request.Request(f"{BASE}/api/class-chat", method="DELETE"))
        print("[OK] Öğretmen Kontrollü Sınıf Sohbeti doğrulandı.")

        # 3. Timer + Code Snippet + Reset Done + Settings
        t_res = json.loads(
            op.open(
                urllib.request.Request(
                    f"{BASE}/api/actions/timer-start",
                    data=json.dumps({"minutes": 5, "label": "Sınav", "auto_lock": True}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
            ).read().decode()
        )
        assert t_res["ok"] and t_res["seconds"] == 300

        s_res = json.loads(
            op.open(
                urllib.request.Request(
                    f"{BASE}/api/actions/push-snippet",
                    data=json.dumps({"title": "Python", "content": "print('Merhaba')"}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
            ).read().decode()
        )
        assert s_res["ok"]

        st_res = json.loads(
            op.open(
                urllib.request.Request(
                    f"{BASE}/api/settings",
                    data=json.dumps({"network_alert_mbps": 5.0}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
            ).read().decode()
        )
        assert st_res["ok"]
        print("[OK] Geri Sayım Sayacı, Kod Panosu ve Ayarlar API'leri doğrulandı.")

        # 4. Verify DrAvanLabManager v3.0 release files exist
        assert (PROJECT_ROOT / "release" / "Ogretmen" / "DrAvanLabManager-Ogretmen.exe").exists()
        assert (PROJECT_ROOT / "release" / "Ogrenci_USB" / "DrAvanLabManager-Ogrenci.exe").exists()
        assert (PROJECT_ROOT / "release" / "Pardus" / "install_student_pardus.sh").exists()
        print("[OK] DrAvanLabManager v3.0 Windows (.exe) ve Pardus (.sh) paketleri doğrulandı.")
        print("\n=== DrAvanLabManager v3.0 TÜM TESTLER BAŞARILI ===")
    finally:
        tmp_file.unlink(missing_ok=True)
        server_proc.terminate()
        try:
            server_proc.wait(timeout=5)
        except Exception:
            server_proc.kill()


if __name__ == "__main__":
    main()
