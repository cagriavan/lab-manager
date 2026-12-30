"""End-to-end smoke test for Faz 4 (Lock, Chat, Process Network + Kill, WoL, Cleanup)."""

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
    fake_desktop = PROJECT_ROOT / "tests" / "_tmp_desktop_f4"
    lesson_dir = fake_desktop / "Ders_Dosyalari"
    lesson_dir.mkdir(parents=True, exist_ok=True)
    dummy_file = lesson_dir / "gecici_not.txt"
    dummy_file.write_text("temizlenecek", encoding="utf-8")

    agent_env = {
        **os.environ,
        "LAB_HEADLESS": "1",
        "LAB_DESKTOP_DIR": str(fake_desktop),
    }

    server_proc = subprocess.Popen(
        [PYTHON, "-m", "teacher_server.main"],
        cwd=str(PROJECT_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    agent_proc = None
    dummy_proc = None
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
        assert client is not None, "Öğrenci ajanı bağlanamadı"
        cid = client["client_id"]

        # Wait for 1 telemetry cycle to populate top_net_processes
        time.sleep(2.2)
        c_now = [c for c in http_json(f"{BASE}/api/clients")["clients"] if c["client_id"] == cid][0]
        assert isinstance(c_now.get("top_net_processes"), list)
        print(f"[OK] Program bazlı ağ listesi alındı ({len(c_now['top_net_processes'])} süreç)")

        # 1. Screen Lock & Unlock
        r_lock = http_json(f"{BASE}/api/actions/lock-screen", method="POST", body={"client_ids": [cid], "locked": True})
        t_lock = wait_task_done(r_lock["tasks"][0]["task_id"])
        assert t_lock["status"] == "success"
        r_unlock = http_json(f"{BASE}/api/actions/lock-screen", method="POST", body={"client_ids": [cid], "locked": False})
        t_unlock = wait_task_done(r_unlock["tasks"][0]["task_id"])
        assert t_unlock["status"] == "success"
        print("[OK] Ekran kilitleme ve kilit açma doğrulandı.")

        # 2. Teacher message
        r_msg = http_json(f"{BASE}/api/actions/send-message", method="POST", body={"client_ids": [cid], "text": "Ders 5 dk sonra başlıyor!"})
        assert r_msg["ok"] and r_msg["count"] == 1
        msgs = http_json(f"{BASE}/api/messages")["messages"]
        assert any(m["text"] == "Ders 5 dk sonra başlıyor!" for m in msgs)
        print("[OK] Öğretmen mesajı gönderimi ve SQLite kaydı doğrulandı.")

        # 3. Kill a safe dummy process by PID
        dummy_proc = subprocess.Popen([PYTHON, "-c", "import time; time.sleep(30)"])
        r_kill = http_json(
            f"{BASE}/api/actions/kill-process",
            method="POST",
            body={"client_id": cid, "pid": dummy_proc.pid, "process_name": "python.exe"},
        )
        t_kill = wait_task_done(r_kill["tasks"][0]["task_id"])
        assert t_kill["status"] == "success", f"Süreç kapatma hatası: {t_kill}"
        dummy_proc.wait(timeout=5)
        dummy_proc = None
        print("[OK] Uzaktan süreç kapatma (kill_process) doğrulandı.")

        # 4. Wake-on-LAN magic packet
        r_wol = http_json(f"{BASE}/api/actions/power", method="POST", body={"client_ids": [cid], "action": "wol"})
        assert r_wol["ok"] and r_wol["count"] >= 1
        print("[OK] Wake-on-LAN paketi gönderimi doğrulandı.")

        # 5. End-of-class cleanup
        r_clean = http_json(f"{BASE}/api/actions/cleanup", method="POST", body={"client_ids": [cid]})
        t_clean = wait_task_done(r_clean["tasks"][0]["task_id"])
        assert t_clean["status"] == "success"
        assert not dummy_file.exists(), "Ders dosyası temizlenmedi"
        print("[OK] Ders sonu hızlı temizlik doğrulandı:", t_clean["message"])

        print("\n=== FAZ 4 TÜM TESTLER BAŞARILI ===")
    finally:
        if dummy_proc is not None:
            dummy_proc.kill()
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
