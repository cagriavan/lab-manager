"""Zero-config LAN UDP auto-discovery so Student Agents always find Teacher Server even if IP changes."""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import socket
import threading
import time
import urllib.request

DISCOVERY_PORT = 48080


def token_fingerprint(lab_token: str) -> str:
    return hashlib.sha256(lab_token.encode("utf-8")).hexdigest()[:16]


class TeacherDiscoveryBeacon:
    """Broadcasts Teacher Server presence on UDP 48080 and replies to student discovery probes."""

    def __init__(self, http_port: int, lab_token: str) -> None:
        self.http_port = http_port
        self.fingerprint = token_fingerprint(lab_token)
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    def _payload_bytes(self) -> bytes:
        return json.dumps(
            {
                "service": "lab-manager-teacher",
                "port": self.http_port,
                "fp": self.fingerprint,
            }
        ).encode("utf-8")

    def start(self) -> None:
        t_bcast = threading.Thread(target=self._broadcast_loop, daemon=True, name="DiscoveryBroadcast")
        t_reply = threading.Thread(target=self._reply_loop, daemon=True, name="DiscoveryReply")
        t_bcast.start()
        t_reply.start()
        self._threads = [t_bcast, t_reply]

    def stop(self) -> None:
        self._stop.set()

    def _broadcast_loop(self) -> None:
        data = self._payload_bytes()
        while not self._stop.is_set():
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                    s.sendto(data, ("255.255.255.255", DISCOVERY_PORT))
                    # Also send to localhost for same-machine testing
                    s.sendto(data, ("127.0.0.1", DISCOVERY_PORT))
            except Exception:
                pass
            self._stop.wait(3.0)

    def _reply_loop(self) -> None:
        data = self._payload_bytes()
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("", DISCOVERY_PORT + 1))
            sock.settimeout(1.0)
        except Exception:
            return

        with sock:
            while not self._stop.is_set():
                try:
                    raw, addr = sock.recvfrom(1024)
                    msg = json.loads(raw.decode("utf-8", errors="ignore"))
                    if msg.get("discover") == "lab-manager-teacher" and msg.get("fp") == self.fingerprint:
                        sock.sendto(data, addr)
                except socket.timeout:
                    continue
                except Exception:
                    continue


def discover_teacher_ws_url(lab_token: str, timeout_sec: float = 4.5) -> str | None:
    """Actively probe + listen on LAN for the Teacher Server matching lab_token."""
    fp = token_fingerprint(lab_token)
    probe = json.dumps({"discover": "lab-manager-teacher", "fp": fp}).encode("utf-8")

    # 1. Active probe to DISCOVERY_PORT + 1 (instant response!)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            s.settimeout(1.5)
            s.sendto(probe, ("255.255.255.255", DISCOVERY_PORT + 1))
            s.sendto(probe, ("127.0.0.1", DISCOVERY_PORT + 1))
            raw, addr = s.recvfrom(1024)
            msg = json.loads(raw.decode("utf-8", errors="ignore"))
            if msg.get("service") == "lab-manager-teacher" and msg.get("fp") == fp:
                port = int(msg.get("port") or 8080)
                return f"ws://{addr[0]}:{port}/ws/agent"
    except Exception:
        pass

    # 2. Passive listen on DISCOVERY_PORT broadcast beacon
    deadline = time.monotonic() + timeout_sec
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("", DISCOVERY_PORT))
            while time.monotonic() < deadline:
                remaining = max(0.1, deadline - time.monotonic())
                sock.settimeout(min(1.0, remaining))
                try:
                    raw, addr = sock.recvfrom(1024)
                    msg = json.loads(raw.decode("utf-8", errors="ignore"))
                    if msg.get("service") == "lab-manager-teacher" and msg.get("fp") == fp:
                        port = int(msg.get("port") or 8080)
                        return f"ws://{addr[0]}:{port}/ws/agent"
                except socket.timeout:
                    continue
    except Exception:
        pass
    # 3. Fast parallel TCP 8080 subnet scan (works even if UDP broadcast is blocked on school Wi-Fi/router!)
    found_tcp = _discover_via_tcp_subnet(fp, port=8080)
    if found_tcp:
        return found_tcp
    return None


def _get_own_ipv4_prefixes() -> list[str]:
    prefixes: set[str] = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            parts = ip.split(".")
            if len(parts) == 4 and not ip.startswith("127."):
                prefixes.add(".".join(parts[:3]))
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            parts = ip.split(".")
            if len(parts) == 4 and not ip.startswith(("127.", "169.254.")):
                prefixes.add(".".join(parts[:3]))
    except Exception:
        pass
    return list(prefixes)


def _probe_tcp_teacher(ip: str, port: int, expected_fp: str) -> str | None:
    try:
        with socket.create_connection((ip, port), timeout=0.35):
            pass
    except Exception:
        return None
    try:
        with urllib.request.urlopen(f"http://{ip}:{port}/api/health", timeout=1.0) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            if data.get("status") == "ok" and data.get("service") == "lab-manager-teacher":
                fp = data.get("fp", "")
                if not fp or fp == expected_fp:
                    return f"ws://{ip}:{port}/ws/agent"
    except Exception:
        return None
    return None


def _discover_via_tcp_subnet(expected_fp: str, port: int = 8080) -> str | None:
    candidates = ["127.0.0.1"]
    for prefix in _get_own_ipv4_prefixes():
        for last in range(1, 255):
            candidates.append(f"{prefix}.{last}")

    with concurrent.futures.ThreadPoolExecutor(max_workers=64) as pool:
        futures = [pool.submit(_probe_tcp_teacher, ip, port, expected_fp) for ip in candidates]
        for fut in concurrent.futures.as_completed(futures):
            try:
                res = fut.result()
                if res:
                    return res
            except Exception:
                continue
    return None
