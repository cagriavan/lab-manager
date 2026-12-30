import json
import subprocess
import sys
import time
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))

from shared.discovery import _discover_via_tcp_subnet, token_fingerprint

cfg = json.loads((root / "teacher_server" / "server_config.json").read_text(encoding="utf-8"))
p = subprocess.Popen(
    [
        str(root / "venv" / "Scripts" / "python.exe"),
        "-c",
        "import uvicorn; from teacher_server.main import app; uvicorn.run(app, host='127.0.0.1', port=18089, log_level='warning')",
    ],
    cwd=str(root),
)
try:
    time.sleep(2.5)
    t0 = time.monotonic()
    url = _discover_via_tcp_subnet(token_fingerprint(cfg["lab_token"]), port=18089)
    dt = time.monotonic() - t0
    print(f"TCP_DISCOVERED: {url} ({dt:.2f}s)")
    assert url == "ws://127.0.0.1:18089/ws/agent"
finally:
    p.terminate()
    p.wait(timeout=5)
