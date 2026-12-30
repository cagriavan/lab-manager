import http.cookiejar
import json
import os
import subprocess
import time
import urllib.request
from pathlib import Path

root = Path(__file__).resolve().parent.parent
s_exe = root / "release" / "Ogrenci_USB" / "LabManager-Ogrenci.exe"
scfg = json.loads((root / "teacher_server" / "server_config.json").read_text(encoding="utf-8"))

p_t = subprocess.Popen(
    [
        str(root / "venv" / "Scripts" / "python.exe"),
        "-c",
        "import uvicorn; from teacher_server.main import app; uvicorn.run(app, host='127.0.0.1', port=18088, log_level='warning')",
    ],
    cwd=str(root),
)
p_s = None
tmp_cfg = root / "tests" / "_tmp_exe_agent.json"
try:
    for _ in range(30):
        try:
            urllib.request.urlopen("http://127.0.0.1:18088/api/health", timeout=1)
            break
        except Exception:
            time.sleep(0.3)

    tmp_cfg.write_text(
        json.dumps(
            {
                "server_url": "ws://127.0.0.1:18088/ws/agent",
                "lab_token": scfg["lab_token"],
                "hostname": "PC-99",
                "client_id": "PC-99-FROZEN",
                "seat_number": 99,
            }
        ),
        encoding="utf-8",
    )
    env = {**os.environ, "LAB_HEADLESS": "1", "LAB_AGENT_CONFIG": str(tmp_cfg)}
    p_s = subprocess.Popen([str(s_exe)], env=env)
    time.sleep(4)
    print("STUDENT_POLL:", p_s.poll())

    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    req = urllib.request.Request(
        "http://127.0.0.1:18088/api/auth/login",
        data=json.dumps({"password": scfg["teacher_password"]}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    op.open(req)
    clients = json.loads(op.open("http://127.0.0.1:18088/api/clients").read().decode())["clients"]
    print("ONLINE_CLIENTS:", [c["hostname"] for c in clients if c["online"]])
finally:
    if p_s is not None:
        p_s.terminate()
    p_t.terminate()
    tmp_cfg.unlink(missing_ok=True)
