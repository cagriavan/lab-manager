"""End-to-end smoke test for Faz 2 (Grid & Focus Live Screen Streaming + Mode Switching)."""

from __future__ import annotations

import asyncio
import base64
import json
import subprocess
import time
import urllib.request
from pathlib import Path

import websockets

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PYTHON = str(PROJECT_ROOT / "venv" / "Scripts" / "python.exe")


def wait_for_server() -> None:
    for _ in range(30):
        try:
            with urllib.request.urlopen("http://127.0.0.1:8080/api/health", timeout=2) as r:
                if json.loads(r.read().decode("utf-8")).get("status") == "ok":
                    return
        except Exception:
            time.sleep(0.3)
    raise RuntimeError("Teacher server did not start in time")


async def verify_streaming() -> None:
    async with websockets.connect(
        "ws://127.0.0.1:8080/ws/dashboard", max_size=8 * 1024 * 1024
    ) as ws:
        # 1. Wait for grid mode screen frame
        grid_frame = None
        client_id = None
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            raw = await asyncio.wait_for(ws.recv(), timeout=5.0)
            msg = json.loads(raw)
            if msg.get("type") == "screen_frame":
                p = msg["payload"]
                if p.get("mode") == "grid":
                    grid_frame = p
                    client_id = p["client_id"]
                    break

        assert grid_frame is not None and client_id is not None, "Grid screen_frame gelmedi"
        jpeg_bytes = base64.b64decode(grid_frame["image_b64"])
        assert jpeg_bytes[:2] == b"\xff\xd8", "Geçerli JPEG değil (grid)"
        print(
            f"[OK] Izgara (grid) canlı kare alındı: {grid_frame['width']}x{grid_frame['height']}, "
            f"{len(jpeg_bytes) / 1024:.1f} KB"
        )

        # 2. Switch to focus mode
        await ws.send(json.dumps({"type": "focus_client", "payload": {"client_id": client_id}}))
        focus_frame = None
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            raw = await asyncio.wait_for(ws.recv(), timeout=5.0)
            msg = json.loads(raw)
            if msg.get("type") == "screen_frame" and msg["payload"].get("mode") == "focus":
                focus_frame = msg["payload"]
                break

        assert focus_frame is not None, "Odak (focus) screen_frame gelmedi"
        focus_jpeg = base64.b64decode(focus_frame["image_b64"])
        assert focus_jpeg[:2] == b"\xff\xd8", "Geçerli JPEG değil (focus)"
        assert focus_frame["width"] > grid_frame["width"], "Focus çözünürlüğü grid'den yüksek olmalı"
        print(
            f"[OK] Odak (focus) canlı kare alındı: {focus_frame['width']}x{focus_frame['height']}, "
            f"{len(focus_jpeg) / 1024:.1f} KB"
        )

        # 3. Exit focus mode and verify return to grid
        await ws.send(json.dumps({"type": "focus_client", "payload": {"client_id": None}}))
        back_to_grid = False
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            raw = await asyncio.wait_for(ws.recv(), timeout=5.0)
            msg = json.loads(raw)
            if msg.get("type") == "screen_frame" and msg["payload"].get("mode") == "grid":
                back_to_grid = True
                break
        assert back_to_grid, "Odak modundan çıkınca grid moduna dönmedi"
        print("[OK] Odak modundan çıkışta tekrar düşük bant genişlikli ızgara (grid) moduna dönüldü.")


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
        wait_for_server()
        agent_proc = subprocess.Popen(
            [PYTHON, "-m", "student_agent.agent"],
            cwd=str(PROJECT_ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        asyncio.run(verify_streaming())
        print("\n=== FAZ 2 TÜM TESTLER BAŞARILI ===")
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
