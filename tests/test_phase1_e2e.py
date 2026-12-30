"""End-to-end smoke test for Faz 0 + Faz 1 (Teacher Server + Student Agent)."""

from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PYTHON = str(PROJECT_ROOT / "venv" / "Scripts" / "python.exe")


def http_json(url: str, method: str = "GET", body: dict | None = None) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> None:
    server_proc = subprocess.Popen(
        [PYTHON, "-m", "teacher_server.main"],
        cwd=str(PROJECT_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    agent_proc = None
    try:
        # Wait for server to come up
        for _ in range(30):
            try:
                health = http_json("http://127.0.0.1:8080/api/health")
                if health.get("status") == "ok":
                    break
            except Exception:
                time.sleep(0.3)
        else:
            raise RuntimeError("Teacher server did not start in time")

        print("[OK] Teacher server ayakta:", health)

        # Start student agent
        agent_proc = subprocess.Popen(
            [PYTHON, "-m", "student_agent.agent"],
            cwd=str(PROJECT_ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

        # Wait for agent to connect and send at least 1 telemetry sample
        client = None
        for _ in range(30):
            data = http_json("http://127.0.0.1:8080/api/clients")
            online_clients = [c for c in data["clients"] if c["online"]]
            if online_clients:
                client = online_clients[0]
                break
            time.sleep(0.3)

        if client is None:
            raise RuntimeError("Student agent did not appear online")

        time.sleep(2.2)
        data = http_json("http://127.0.0.1:8080/api/clients")
        client = [c for c in data["clients"] if c["client_id"] == client["client_id"]][0]
        print(
            "[OK] Öğrenci ajanı bağlı:",
            {
                "client_id": client["client_id"],
                "hostname": client["hostname"],
                "ip": client["ip_address"],
                "mac": client["mac_address"],
                "cpu": client["cpu_percent"],
                "ram": client["ram_percent"],
                "down_kbps": client["net_down_kbps"],
                "up_kbps": client["net_up_kbps"],
                "network_type": client["network_type"],
            },
        )

        cid = client["client_id"]
        http_json(f"http://127.0.0.1:8080/api/clients/{cid}/seat", method="PUT", body={"seat_row": 2, "seat_col": 3})
        http_json(f"http://127.0.0.1:8080/api/clients/{cid}/student-name", method="PUT", body={"student_name": "Test Öğrenci"})

        data2 = http_json("http://127.0.0.1:8080/api/clients")
        updated = [c for c in data2["clients"] if c["client_id"] == cid][0]
        assert updated["seat_row"] == 2 and updated["seat_col"] == 3, "Seat update failed"
        assert updated["student_name"] == "Test Öğrenci", "Student name update failed"
        print("[OK] Oturma planı ve öğrenci adı SQLite kaydı doğrulandı.")

        # Stop agent and verify offline detection
        agent_proc.terminate()
        agent_proc.wait(timeout=5)
        agent_proc = None

        for _ in range(20):
            data3 = http_json("http://127.0.0.1:8080/api/clients")
            after = [c for c in data3["clients"] if c["client_id"] == cid][0]
            if not after["online"]:
                break
            time.sleep(0.2)
        assert not after["online"], "Offline transition failed"
        print("[OK] Ajan kapandığında çevrimdışı tespiti doğrulandı.")

        # Verify static web dashboard loads
        with urllib.request.urlopen("http://127.0.0.1:8080/", timeout=5) as resp:
            html = resp.read().decode("utf-8")
            assert "Lab Manager" in html
        print("[OK] Öğretmen web paneli (HTML/CSS/JS) doğrulandı.")
        print("\n=== FAZ 0 + FAZ 1 TÜM TESTLER BAŞARILI ===")
    finally:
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
