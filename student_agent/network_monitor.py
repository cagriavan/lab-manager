"""Network speed, MAC/IP, and Wi-Fi SSID monitoring for Student Agent."""

from __future__ import annotations

import re
import socket
import subprocess
import time
import uuid
from typing import Any

import psutil


def get_local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return "127.0.0.1"


def get_mac_address() -> str:
    node = uuid.getnode()
    return ":".join(f"{(node >> ele) & 0xFF:02X}" for ele in range(40, -1, -8))


def get_wifi_info() -> tuple[str, str]:
    """Return (network_type, wifi_ssid) on Windows (netsh) or Pardus/Linux (nmcli)."""
    import sys as _sys

    if _sys.platform != "win32":
        try:
            out = subprocess.check_output(
                ["nmcli", "-t", "-f", "active,ssid", "dev", "wifi"],
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=2.0,
            )
            for line in out.splitlines():
                if line.startswith("yes:") or line.startswith("evet:"):
                    ssid = line.split(":", 1)[1].strip()
                    if ssid:
                        return ("Wi-Fi", ssid)
        except Exception:
            pass
        return ("Ethernet", "")

    try:
        out = subprocess.check_output(
            ["netsh", "wlan", "show", "interfaces"],
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=2.0,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        state_match = re.search(r"^\s*State\s*:\s*(.+)$", out, re.MULTILINE | re.IGNORECASE)
        ssid_match = re.search(r"^\s*SSID\s*:\s*(.+)$", out, re.MULTILINE | re.IGNORECASE)
        if state_match and "connected" in state_match.group(1).lower() and ssid_match:
            ssid = ssid_match.group(1).strip()
            if ssid:
                return ("Wi-Fi", ssid)
    except Exception:
        pass
    return ("Ethernet", "")


class NetworkSpeedMonitor:
    def __init__(self) -> None:
        counters = psutil.net_io_counters()
        self._start_recv = counters.bytes_recv
        self._start_sent = counters.bytes_sent
        self._last_recv = counters.bytes_recv
        self._last_sent = counters.bytes_sent
        self._last_ts = time.monotonic()
        self._proc_io_prev: dict[int, tuple[int, float]] = {}
        self._cached_top_procs: list[dict[str, Any]] = []
        self._last_procs_ts: float = 0.0

    def get_top_network_processes(self, limit: int = 5) -> list[dict[str, Any]]:
        """List active network-using processes with connection counts and I/O rate."""
        now = time.monotonic()
        conn_counts: dict[int, int] = {}
        try:
            for conn in psutil.net_connections(kind="inet"):
                if conn.pid and conn.status in ("ESTABLISHED", "SYN_SENT", "CLOSE_WAIT"):
                    conn_counts[conn.pid] = conn_counts.get(conn.pid, 0) + 1
        except Exception:
            return []

        results: list[dict[str, Any]] = []
        active_pids = set(conn_counts.keys())
        for pid in active_pids:
            try:
                proc = psutil.Process(pid)
                name = proc.name()
                io_kbps = 0.0
                try:
                    io_c = proc.io_counters()
                    total_bytes = int(io_c.read_bytes + io_c.write_bytes + getattr(io_c, "other_bytes", 0))
                    prev = self._proc_io_prev.get(pid)
                    if prev is not None:
                        dt = max(0.1, now - prev[1])
                        io_kbps = max(0.0, (total_bytes - prev[0]) / 1024.0 / dt)
                    self._proc_io_prev[pid] = (total_bytes, now)
                except Exception:
                    pass
                results.append(
                    {
                        "pid": pid,
                        "name": name,
                        "connections": conn_counts[pid],
                        "io_kbps": round(io_kbps, 1),
                    }
                )
            except Exception:
                continue

        # Prune dead PIDs
        for stale in list(self._proc_io_prev.keys()):
            if stale not in active_pids:
                self._proc_io_prev.pop(stale, None)

        results.sort(key=lambda item: (item["io_kbps"], item["connections"]), reverse=True)
        return results[:limit]

    def sample(self) -> dict[str, Any]:
        now = time.monotonic()
        counters = psutil.net_io_counters()
        dt = max(0.1, now - self._last_ts)

        down_kbps = max(0.0, (counters.bytes_recv - self._last_recv) / 1024.0 / dt)
        up_kbps = max(0.0, (counters.bytes_sent - self._last_sent) / 1024.0 / dt)
        total_down_mb = max(0.0, (counters.bytes_recv - self._start_recv) / (1024.0 * 1024.0))
        total_up_mb = max(0.0, (counters.bytes_sent - self._start_sent) / (1024.0 * 1024.0))

        self._last_recv = counters.bytes_recv
        self._last_sent = counters.bytes_sent
        self._last_ts = now

        if (now - self._last_procs_ts) >= 9.0:
            self._cached_top_procs = self.get_top_network_processes(5)
            self._last_procs_ts = now

        return {
            "net_down_kbps": round(down_kbps, 1),
            "net_up_kbps": round(up_kbps, 1),
            "net_total_down_mb": round(total_down_mb, 2),
            "net_total_up_mb": round(total_up_mb, 2),
            "top_net_processes": self._cached_top_procs,
        }
