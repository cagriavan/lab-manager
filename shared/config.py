"""Shared configuration utilities for Teacher Server and Student Agent."""

from __future__ import annotations

import json
import os
import secrets
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SERVER_CONFIG_PATH = PROJECT_ROOT / "teacher_server" / "server_config.json"
DEFAULT_AGENT_CONFIG_PATH = PROJECT_ROOT / "student_agent" / "config.json"


def load_or_create_server_config(path: Path = DEFAULT_SERVER_CONFIG_PATH) -> dict[str, Any]:
    if path.exists():
        with path.open("r", encoding="utf-8") as f:
            cfg = json.load(f)
        changed = False
        if "teacher_password" not in cfg:
            cfg["teacher_password"] = os.environ.get("LAB_TEACHER_PASSWORD", "ogretmen123")
            changed = True
        if "start_locked" not in cfg:
            cfg["start_locked"] = False
            changed = True
        if "lock_message" not in cfg:
            cfg["lock_message"] = "Öğretmen ekranı kilitledi. Lütfen tahtaya bakın."
            changed = True
        if changed:
            with path.open("w", encoding="utf-8") as f:
                json.dump(cfg, f, indent=2, ensure_ascii=False)
        return cfg

    config = {
        "host": "0.0.0.0",
        "port": 8080,
        "lab_token": os.environ.get("LAB_TOKEN") or secrets.token_hex(16),
        "teacher_password": os.environ.get("LAB_TEACHER_PASSWORD", "ogretmen123"),
        "network_alert_mbps": 5.0,
        "start_locked": False,
        "lock_message": "Öğretmen ekranı kilitledi. Lütfen tahtaya bakın.",
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)
    return config


def load_agent_config(path: Path | None = None) -> dict[str, Any]:
    candidates: list[Path] = []
    if path is not None:
        candidates.append(path)
    env_cfg = os.environ.get("LAB_AGENT_CONFIG")
    if env_cfg:
        candidates.append(Path(env_cfg))
    # Support running as frozen PyInstaller .exe (config.json next to .exe)
    import sys as _sys
    if getattr(_sys, "frozen", False):
        candidates.append(Path(_sys.executable).resolve().parent / "config.json")
    candidates.append(DEFAULT_AGENT_CONFIG_PATH)

    for cand in candidates:
        if cand.exists():
            with cand.open("r", encoding="utf-8") as f:
                return json.load(f)

    # Local dev fallback: read lab_token from server_config.json if present
    token = os.environ.get("LAB_TOKEN", "")
    port = 8080
    if not token and DEFAULT_SERVER_CONFIG_PATH.exists():
        with DEFAULT_SERVER_CONFIG_PATH.open("r", encoding="utf-8") as f:
            srv = json.load(f)
            token = srv.get("lab_token", "")
            port = srv.get("port", 8080)

    return {
        "server_url": os.environ.get("LAB_SERVER_URL", f"ws://127.0.0.1:{port}/ws/agent"),
        "lab_token": token,
        "telemetry_interval_sec": 2.0,
        "reconnect_interval_sec": 5.0,
    }
