"""End-to-end smoke test for Faz 5 (Archive Cleanup, Attendance CSV, Exam Mode, Demo Broadcast)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import urllib.request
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


def wait_task_done(task_id: str, timeout: float = 12.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        tasks = http_json(f"{BASE}/api/tasks")["tasks"]
        for t in tasks:
            if t["task_id"] == task_id and t["status"] in ("success", "error"):
                return t
        time.sleep(0.2)
    raise RuntimeError(f"Task {task_id} zaman aşımına uğradı")


def main() -> None:
    tmp_root = PROJECT_ROOT / "tests" / "_tmp_f5"
    fake_desktop = tmp_root / "Desktop"
    fake_docs = tmp_root / "Documents"
    fake_desktop.mkdir(parents=True, exist_ok=True)
    fake_docs.mkdir(parents=True, exist_ok=True)

    # Create 1 shortcut (must be preserved) and 1 student file (must be archived)
    shortcut = fake_desktop / "Chrome.lnk"
    shortcut.write_text("shortcut", encoding="utf-8")
    stray_file = fake_desktop / "odevim.txt"
    stray_file.write_text("ogrenci calismasi", encoding="utf-8")

    agent_env = {
        **os.environ,
        "LAB_HEADLESS": "1",
        "LAB_DESKTOP_DIR": str(fake_desktop),
        "LAB_DOCS_DIR": str(fake_docs),
    }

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

        client = None
        for _ in range(30):
            online = [c for c in http_json(f"{BASE}/api/clients")["clients"] if c["online"]]
            if online:
                client = online[0]
                break
            time.sleep(0.3)
        assert client is not None
        cid = client["client_id"]

        # 1. Archive cleanup mode (preserves .lnk, moves stray student file to Documents\Lab_Arsiv)
        r_arch = http_json(
            f"{BASE}/api/actions/cleanup",
            method="POST",
            body={"client_ids": [cid], "mode": "archive"},
        )
        t_arch = wait_task_done(r_arch["tasks"][0]["task_id"])
        assert t_arch["status"] == "success", f"Arşivleme hatası: {t_arch}"
        assert shortcut.exists(), "Kısayol (.lnk) korunmalıydı!"
        assert not stray_file.exists(), "Öğrenci dosyası masaüstünden taşınmalıydı!"
        archived_files = list((fake_docs / "Lab_Arsiv").rglob("odevim.txt"))
        assert len(archived_files) == 1, "Arşiv klasöründe odevim.txt bulunamadı!"
        print("[OK] Akıllı Arşivleme/Klasörleme doğrulandı (kısayol korundu, dosya taşındı).")

        # 2. Exam mode config & enforce
        r_cfg = http_json(
            f"{BASE}/api/exam-config",
            method="POST",
            body={"exam_mode": True, "auto_kill": False, "banned_processes": ["robloxplayerbeta.exe", "steam.exe"]},
        )
        assert r_cfg["ok"] and r_cfg["exam_mode"] is True
        r_enf = http_json(f"{BASE}/api/actions/exam-enforce", method="POST", body={"client_ids": [cid]})
        t_enf = wait_task_done(r_enf["tasks"][0]["task_id"])
        assert t_enf["status"] == "success"
        print("[OK] Sınav Modu yapılandırması ve yasaklı uygulama kontrolü doğrulandı.")

        # 3. Attendance request + CSV export
        r_att = http_json(
            f"{BASE}/api/actions/request-attendance",
            method="POST",
            body={"client_ids": [cid], "session_name": "7A Bilişim"},
        )
        assert r_att["ok"] and r_att["count"] == 1
        with urllib.request.urlopen(f"{BASE}/api/attendance/export.csv", timeout=5) as r:
            csv_text = r.read().decode("utf-8-sig")
            assert "Oturum;Bilgisayar;Sınıf;Öğrenci Adı" in csv_text
        print("[OK] Yoklama isteği ve Excel (UTF-8-SIG CSV) dışa aktarımı doğrulandı.")

        # 4. Demo mode broadcast start & stop
        r_d1 = http_json(f"{BASE}/api/actions/demo-start", method="POST", body={"client_ids": [cid]})
        assert r_d1["ok"] and r_d1["active"] is True
        time.sleep(1.0)
        r_d2 = http_json(f"{BASE}/api/actions/demo-stop", method="POST")
        assert r_d2["ok"] and r_d2["active"] is False
        print("[OK] Öğretmen ekranı canlı yansıtma (Demo Modu) başlatma/durdurma doğrulandı.")

        print("\n=== FAZ 5 TÜM TESTLER BAŞARILI ===")
    finally:
        if tmp_root.exists():
            shutil.rmtree(tmp_root, ignore_errors=True)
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
