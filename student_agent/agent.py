"""Student Agent: connects to Teacher Server, streams telemetry & live screen, handles controls."""

from __future__ import annotations

import asyncio
import ctypes
import json
import logging
import os
import platform
import socket
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlparse

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

_LOG_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
try:
    logging.basicConfig(
        filename=str(_LOG_DIR / "agent.log"),
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        encoding="utf-8",
    )
except Exception:
    logging.basicConfig(level=logging.INFO)
LOGGER = logging.getLogger("lab_agent")

import psutil
import websockets

from shared.config import load_agent_config
from shared.discovery import discover_teacher_ws_url
from shared.protocol import MessageType, make_message
from student_agent.controls import (
    connect_wifi,
    enforce_banned_processes,
    handle_remote_input,
    kill_target_process,
    prepare_student_folder,
    run_class_cleanup,
    run_power_action,
    set_audio_mute,
    set_internet_access,
    set_usb_storage,
    set_website_filter,
)
from student_agent.installer import (
    download_from_shared_folder,
    list_shared_folder_files,
    run_agent_control,
    run_capture_hd_screenshot,
    run_collect_files,
    run_distribute_file,
    run_file_install,
    run_open_url,
    run_self_update,
    run_winget_install,
    upload_student_file,
    upload_to_shared_folder,
)
from student_agent.network_monitor import (
    NetworkSpeedMonitor,
    get_local_ip,
    get_mac_address,
    get_wifi_info,
)
from student_agent.screen import STREAM_PROFILES, capture_screen_frame
from student_agent.student_ui import StudentUI


def get_active_window_info() -> tuple[str, str]:
    """Return (window_title, process_name) of the foreground window on Windows or Pardus/Linux."""
    if sys.platform != "win32":
        try:
            import subprocess as _sp

            title = _sp.check_output(
                ["xdotool", "getactivewindow", "getwindowname"],
                stderr=_sp.DEVNULL,
                text=True,
                timeout=1.0,
            ).strip()
            return (title, "")
        except Exception:
            return ("", "")
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ("", "")

        length = user32.GetWindowTextLengthW(hwnd)
        title = ""
        if length > 0:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.strip()

        pid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc_name = ""
        if pid.value:
            try:
                proc_name = psutil.Process(pid.value).name()
            except Exception:
                proc_name = ""
        return (title, proc_name)
    except Exception:
        return ("", "")


class StudentAgent:
    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config
        self.hostname = str(config.get("hostname") or socket.gethostname())
        self.seat_number = config.get("seat_number")
        self.room_code = str(config.get("room_code") or "LAB-1").strip() or "LAB-1"
        self.mac_address = get_mac_address()
        self.client_id = config.get("client_id") or f"MAC-{self.mac_address.replace(':', '')}"
        self.net_monitor = NetworkSpeedMonitor()
        self._wifi_check_counter = 0
        self._net_type, self._wifi_ssid = get_wifi_info()
        self.stream_mode: str = "off"
        self._mode_changed_event = asyncio.Event()
        self._active_ws: Any = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self.ui = StudentUI(
            on_send_message=self._emit_student_message,
            on_raise_hand=self._emit_raise_hand,
            on_attendance_reply=self._emit_attendance_reply,
            on_send_file=self._emit_student_file,
            on_quiz_answer=self._emit_quiz_answer,
            on_toggle_done=self._emit_done_toggle,
            on_send_class_chat=self._emit_class_chat,
            on_list_shared=lambda: list_shared_folder_files(self._http_base_url(), str(self.config.get("lab_token") or "")),
            on_upload_shared=lambda fp: upload_to_shared_folder(self._http_base_url(), str(self.config.get("lab_token") or ""), self.client_id, fp),
            on_download_shared=lambda fn: str(download_from_shared_folder(self._http_base_url(), str(self.config.get("lab_token") or ""), fn)),
        )
        # Prime psutil CPU counter
        psutil.cpu_percent(interval=None)

    def _teacher_host(self) -> str:
        parsed = urlparse(self.config["server_url"])
        return parsed.hostname or ""

    def _emit_student_message(self, text: str) -> None:
        if self._loop and self._active_ws:
            asyncio.run_coroutine_threadsafe(
                self._active_ws.send(
                    json.dumps(make_message(MessageType.STUDENT_MESSAGE, {"text": text}))
                ),
                self._loop,
            )

    def _emit_raise_hand(self) -> None:
        if self._loop and self._active_ws:
            asyncio.run_coroutine_threadsafe(
                self._active_ws.send(json.dumps(make_message(MessageType.RAISE_HAND, {}))),
                self._loop,
            )

    def _emit_attendance_reply(self, session_name: str, student_name: str, class_name: str) -> None:
        prepare_student_folder()
        if self._loop and self._active_ws:
            asyncio.run_coroutine_threadsafe(
                self._active_ws.send(
                    json.dumps(
                        make_message(
                            MessageType.ATTENDANCE_REPLY,
                            {
                                "session_name": session_name,
                                "student_name": student_name,
                                "class_name": class_name,
                            },
                        )
                    )
                ),
                self._loop,
            )

    def _emit_student_file(self, file_path: str) -> None:
        async def _upload() -> None:
            try:
                fname = await asyncio.to_thread(
                    upload_student_file,
                    self._http_base_url(),
                    str(self.config.get("lab_token") or ""),
                    self.client_id,
                    file_path,
                )
                self.ui.show_teacher_message(f"Dosyanız öğretmene iletildi: {fname}")
            except Exception as exc:
                LOGGER.error("Ogrenci dosya gonderme hatasi: %s", exc)
                self.ui.show_teacher_message(f"Dosya gönderilemedi: {exc}")

        if self._loop:
            asyncio.run_coroutine_threadsafe(_upload(), self._loop)

    def _emit_quiz_answer(self, quiz_id: str, option_index: int, option_text: str) -> None:
        if self._loop and self._active_ws:
            asyncio.run_coroutine_threadsafe(
                self._active_ws.send(
                    json.dumps(
                        make_message(
                            MessageType.QUIZ_ANSWER,
                            {
                                "quiz_id": quiz_id,
                                "option_index": option_index,
                                "option_text": option_text,
                            },
                        )
                    )
                ),
                self._loop,
            )

    def _emit_done_toggle(self, done: bool) -> None:
        if self._loop and self._active_ws:
            asyncio.run_coroutine_threadsafe(
                self._active_ws.send(json.dumps(make_message(MessageType.STUDENT_DONE, {"done": done}))),
                self._loop,
            )

    def _emit_class_chat(self, text: str) -> None:
        if self._loop and self._active_ws:
            asyncio.run_coroutine_threadsafe(
                self._active_ws.send(json.dumps(make_message(MessageType.CLASS_CHAT_SEND, {"text": text}))),
                self._loop,
            )

    def _build_ws_url(self) -> str:
        base = str(self.config["server_url"]).strip().rstrip("/")
        query = urlencode({"token": str(self.config.get("lab_token", "")).strip()})
        sep = "&" if "?" in base else "?"
        return f"{base}{sep}{query}"

    def _http_base_url(self) -> str:
        raw = self.config["server_url"]
        if raw.startswith("wss://"):
            http_url = "https://" + raw[len("wss://") :]
        elif raw.startswith("ws://"):
            http_url = "http://" + raw[len("ws://") :]
        else:
            http_url = raw
        idx = http_url.find("/ws/")
        return http_url[:idx].rstrip("/") if idx != -1 else http_url.rstrip("/")

    async def _send_task_status(self, ws: Any, task_id: str, status: str, message: str) -> None:
        if not task_id:
            return
        try:
            await ws.send(
                json.dumps(
                    make_message(
                        MessageType.TASK_STATUS,
                        {"task_id": task_id, "status": status, "message": message},
                    )
                )
            )
        except Exception:
            pass

    async def _run_background_task(
        self,
        ws: Any,
        task_id: str,
        fn: Any,
        *args: Any,
    ) -> None:
        loop = asyncio.get_running_loop()

        def report(status: str, message: str) -> None:
            asyncio.run_coroutine_threadsafe(
                self._send_task_status(ws, task_id, status, message), loop
            )

        try:
            await asyncio.to_thread(fn, *args, report)
        except Exception as exc:
            await self._send_task_status(ws, task_id, "error", f"Hata: {exc}")

    def _hello_payload(self) -> dict[str, Any]:
        return {
            "client_id": self.client_id,
            "hostname": self.hostname,
            "ip_address": get_local_ip(),
            "mac_address": self.mac_address,
            "os_info": f"{platform.system()} {platform.release()}",
            "network_type": self._net_type,
            "wifi_ssid": self._wifi_ssid,
            "seat_number": self.seat_number,
            "room_code": self.room_code,
        }

    def _telemetry_payload(self) -> dict[str, Any]:
        self._wifi_check_counter += 1
        if self._wifi_check_counter % 15 == 0:
            self._net_type, self._wifi_ssid = get_wifi_info()

        title, proc_name = get_active_window_info()
        net_stats = self.net_monitor.sample()
        disk_pct = 0.0
        disk_free_gb = 0.0
        try:
            du = psutil.disk_usage("C:\\" if sys.platform == "win32" else "/")
            disk_pct = float(du.percent)
            disk_free_gb = round(du.free / (1024**3), 1)
        except Exception:
            pass
        return {
            "active_window": title,
            "active_process": proc_name,
            "cpu_percent": psutil.cpu_percent(interval=None),
            "ram_percent": psutil.virtual_memory().percent,
            "disk_percent": disk_pct,
            "disk_free_gb": disk_free_gb,
            "network_type": self._net_type,
            "wifi_ssid": self._wifi_ssid,
            **net_stats,
        }

    def _set_stream_mode(self, mode: str) -> None:
        normalized = mode if mode in ("off", "grid", "focus", "demo") else "off"
        if normalized != self.stream_mode:
            self.stream_mode = normalized
            self._mode_changed_event.set()

    async def _telemetry_loop(self, ws: Any, interval_sec: float) -> None:
        while True:
            payload = await asyncio.to_thread(self._telemetry_payload)
            await ws.send(json.dumps(make_message(MessageType.TELEMETRY, payload)))
            await asyncio.sleep(interval_sec)

    async def _screen_loop(self, ws: Any) -> None:
        while True:
            self._mode_changed_event.clear()
            mode = self.stream_mode
            if mode == "off" or mode not in STREAM_PROFILES:
                await self._mode_changed_event.wait()
                continue

            try:
                frame = await asyncio.to_thread(capture_screen_frame, mode)
                if frame is not None:
                    await ws.send(json.dumps(make_message(MessageType.SCREEN_FRAME, frame)))
            except Exception as exc:
                print(f"[Student Agent] Ekran yakalama hatası: {exc}")

            interval = float(STREAM_PROFILES[mode]["interval_sec"])
            try:
                await asyncio.wait_for(self._mode_changed_event.wait(), timeout=interval)
            except asyncio.TimeoutError:
                pass

    async def _receive_loop(self, ws: Any) -> None:
        async for raw in ws:
            msg = json.loads(raw)
            msg_type = msg.get("type")
            payload = msg.get("payload") or {}

            if msg_type == MessageType.PING.value:
                await ws.send(json.dumps(make_message(MessageType.PONG)))
            elif msg_type == MessageType.SET_STREAM_MODE.value:
                self._set_stream_mode(str(payload.get("mode", "off")))
            elif msg_type == MessageType.REMOTE_INPUT.value:
                await asyncio.to_thread(handle_remote_input, payload)
            elif msg_type == MessageType.INSTALL_PACKAGE.value:
                task_id = str(payload.get("task_id") or "")
                mode = str(payload.get("mode") or "")
                if mode == "winget":
                    asyncio.create_task(
                        self._run_background_task(
                            ws, task_id, run_winget_install, str(payload.get("winget_id") or "")
                        )
                    )
                elif mode == "file":
                    asyncio.create_task(
                        self._run_background_task(
                            ws,
                            task_id,
                            run_file_install,
                            self._http_base_url(),
                            str(self.config.get("lab_token") or ""),
                            str(payload.get("filename") or ""),
                            str(payload.get("silent_args") or ""),
                        )
                    )
            elif msg_type == MessageType.DISTRIBUTE_FILE.value:
                task_id = str(payload.get("task_id") or "")
                asyncio.create_task(
                    self._run_background_task(
                        ws,
                        task_id,
                        run_distribute_file,
                        self._http_base_url(),
                        str(self.config.get("lab_token") or ""),
                        str(payload.get("filename") or ""),
                        str(payload.get("target_subfolder") or "Ders_Dosyalari"),
                    )
                )
            elif msg_type == MessageType.COLLECT_FILES.value:
                task_id = str(payload.get("task_id") or "")
                asyncio.create_task(
                    self._run_background_task(
                        ws,
                        task_id,
                        run_collect_files,
                        self._http_base_url(),
                        str(self.config.get("lab_token") or ""),
                        self.client_id,
                        task_id,
                        str(payload.get("source_subfolder") or "Odev"),
                    )
                )
            elif msg_type == MessageType.OPEN_URL.value:
                task_id = str(payload.get("task_id") or "")
                asyncio.create_task(
                    self._run_background_task(
                        ws, task_id, run_open_url, str(payload.get("url") or "")
                    )
                )
            elif msg_type == MessageType.LOCK_SCREEN.value:
                task_id = str(payload.get("task_id") or "")
                locked = bool(payload.get("locked", False))
                message = str(payload.get("message") or "Öğretmen ekranı kilitledi. Lütfen tahtaya bakın.")
                self.ui.set_lock(locked, message)
                await self._send_task_status(
                    ws, task_id, "success", "Ekran kilitlendi" if locked else "Ekran kilidi açıldı"
                )
            elif msg_type == MessageType.TEACHER_MESSAGE.value:
                text = str(payload.get("text") or "")
                if text:
                    self.ui.show_teacher_message(text)
            elif msg_type == MessageType.KILL_PROCESS.value:
                task_id = str(payload.get("task_id") or "")
                pid_val = payload.get("pid")
                pid = int(pid_val) if pid_val is not None else None
                proc_name = str(payload.get("process_name") or "")
                asyncio.create_task(
                    self._run_background_task(ws, task_id, kill_target_process, pid, proc_name)
                )
            elif msg_type == MessageType.WIFI_CONNECT.value:
                task_id = str(payload.get("task_id") or "")
                asyncio.create_task(
                    self._run_background_task(
                        ws,
                        task_id,
                        connect_wifi,
                        str(payload.get("ssid") or ""),
                        str(payload.get("password") or ""),
                    )
                )
            elif msg_type == MessageType.INTERNET_CONTROL.value:
                task_id = str(payload.get("task_id") or "")
                enabled = bool(payload.get("enabled", True))
                asyncio.create_task(
                    self._run_background_task(
                        ws, task_id, set_internet_access, enabled, self._teacher_host()
                    )
                )
            elif msg_type == MessageType.USB_CONTROL.value:
                task_id = str(payload.get("task_id") or "")
                enabled = bool(payload.get("enabled", True))
                asyncio.create_task(
                    self._run_background_task(ws, task_id, set_usb_storage, enabled)
                )
            elif msg_type == MessageType.POWER_ACTION.value:
                task_id = str(payload.get("task_id") or "")
                action = str(payload.get("action") or "")
                asyncio.create_task(
                    self._run_background_task(ws, task_id, run_power_action, action)
                )
            elif msg_type == MessageType.CLEANUP_CLASS.value:
                task_id = str(payload.get("task_id") or "")
                mode = str(payload.get("mode") or "archive")
                asyncio.create_task(
                    self._run_background_task(ws, task_id, run_class_cleanup, mode)
                )
            elif msg_type == MessageType.REQUEST_ATTENDANCE.value:
                session_name = str(payload.get("session_name") or "Ders Yoklaması")
                self.ui.request_attendance(session_name)
            elif msg_type == MessageType.EXAM_ENFORCE.value:
                task_id = str(payload.get("task_id") or "")
                banned = payload.get("banned_processes") or []
                asyncio.create_task(
                    self._run_background_task(ws, task_id, enforce_banned_processes, banned)
                )
            elif msg_type == MessageType.DEMO_FRAME.value:
                self.ui.show_demo_frame(str(payload.get("image_b64") or ""))
            elif msg_type == MessageType.DEMO_STOP.value:
                self.ui.stop_demo()
            elif msg_type == MessageType.SELF_UPDATE.value:
                task_id = str(payload.get("task_id") or "")
                asyncio.create_task(
                    self._run_background_task(
                        ws,
                        task_id,
                        run_self_update,
                        self._http_base_url(),
                        str(self.config.get("lab_token") or ""),
                        str(payload.get("filename") or ""),
                    )
                )
            elif msg_type == MessageType.AGENT_CONTROL.value:
                task_id = str(payload.get("task_id") or "")
                action = str(payload.get("action") or "stop")
                asyncio.create_task(
                    self._run_background_task(ws, task_id, run_agent_control, action)
                )
            elif msg_type == MessageType.QUIZ_START.value:
                self.ui.show_quiz(
                    str(payload.get("quiz_id") or ""),
                    str(payload.get("question") or ""),
                    list(payload.get("options") or []),
                    str(payload.get("quiz_type") or "choice"),
                    str(payload.get("image_b64") or ""),
                )
            elif msg_type == MessageType.QUIZ_STOP.value:
                self.ui.stop_quiz()
            elif msg_type == MessageType.CAPTURE_HD_SCREENSHOT.value:
                task_id = str(payload.get("task_id") or "")
                asyncio.create_task(
                    self._run_background_task(
                        ws,
                        task_id,
                        run_capture_hd_screenshot,
                        self._http_base_url(),
                        str(self.config.get("lab_token") or ""),
                        self.client_id,
                        task_id,
                    )
                )
            elif msg_type == MessageType.SHARED_FOLDER_STATE.value:
                self.ui.set_shared_folder_enabled(bool(payload.get("enabled", False)))
            elif msg_type == MessageType.CLASS_CHAT_STATE.value:
                self.ui.set_class_chat_state(
                    bool(payload.get("enabled", False)),
                    list(payload.get("messages") or []),
                )
            elif msg_type == MessageType.CLASS_CHAT_MESSAGE.value:
                self.ui.add_class_chat_message(payload)
            elif msg_type == MessageType.TIMER_START.value:
                self.ui.start_timer(
                    int(payload.get("seconds", 60)),
                    str(payload.get("label") or "Süre"),
                    bool(payload.get("auto_lock", False)),
                )
            elif msg_type == MessageType.TIMER_STOP.value:
                self.ui.stop_timer()
            elif msg_type == MessageType.PUSH_SNIPPET.value:
                self.ui.show_snippet(
                    str(payload.get("title") or "Kod / Metin"),
                    str(payload.get("content") or ""),
                )
            elif msg_type == MessageType.STUDENT_DONE.value:
                self.ui.set_done_state(bool(payload.get("done", False)))
            elif msg_type == MessageType.WEB_FILTER.value:
                task_id = str(payload.get("task_id") or "")
                domains = list(payload.get("domains") or [])
                asyncio.create_task(
                    self._run_background_task(ws, task_id, set_website_filter, domains)
                )
            elif msg_type == MessageType.AUDIO_CONTROL.value:
                task_id = str(payload.get("task_id") or "")
                muted = bool(payload.get("muted", True))
                asyncio.create_task(
                    self._run_background_task(ws, task_id, set_audio_mute, muted)
                )

    async def run_forever(self) -> None:
        self._loop = asyncio.get_running_loop()
        self.ui.start()
        if self.config.get("start_locked"):
            self.ui.set_lock(True, str(self.config.get("lock_message") or "Ders başlamak üzere, lütfen bekleyin."))
        reconnect_sec = float(self.config.get("reconnect_interval_sec", 5.0))
        default_interval = float(self.config.get("telemetry_interval_sec", 2.0))
        token = str(self.config.get("lab_token") or "").strip()
        self.config["lab_token"] = token
        LOGGER.info("Ajan baslatildi: hostname=%s, server_url=%s", self.hostname, self.config.get("server_url"))

        while True:
            try:
                raw_url = str(self.config.get("server_url") or "auto").strip()
                if not raw_url or raw_url.lower() == "auto":
                    LOGGER.info("Ogretmen sunucusu agda otomatik araniyor (UDP)...")
                    discovered = await asyncio.to_thread(discover_teacher_ws_url, token, 4.0)
                    if not discovered:
                        LOGGER.warning("Otomatik kesifte ogretmen bulunamadi, tekrar denenecek...")
                        await asyncio.sleep(reconnect_sec)
                        continue
                    self.config["server_url"] = discovered
                    LOGGER.info("Ogretmen otomatik bulundu: %s", discovered)

                url = self._build_ws_url()
                LOGGER.info("Sunucuya baglaniliyor: %s", self.config["server_url"])
                async with websockets.connect(
                    url, ping_interval=30, ping_timeout=45, max_size=8 * 1024 * 1024
                ) as ws:
                    self._active_ws = ws
                    await ws.send(json.dumps(make_message(MessageType.HELLO, self._hello_payload())))
                    raw_welcome = await ws.recv()
                    welcome = json.loads(raw_welcome)
                    welcome_payload = welcome.get("payload") or {}
                    interval = float(welcome_payload.get("telemetry_interval_sec", default_interval))
                    self._set_stream_mode(str(welcome_payload.get("stream_mode", "off")))
                    if welcome_payload.get("unlock_password"):
                        self.ui.unlock_password = str(welcome_payload["unlock_password"])
                    if welcome_payload.get("start_locked"):
                        self.ui.set_lock(
                            True,
                            str(welcome_payload.get("lock_message") or "Ders başlamak üzere, lütfen bekleyin."),
                        )
                    LOGGER.info("BAGLANDI! client_id=%s stream=%s", self.client_id, self.stream_mode)

                    telemetry_task = asyncio.create_task(self._telemetry_loop(ws, interval))
                    screen_task = asyncio.create_task(self._screen_loop(ws))
                    receive_task = asyncio.create_task(self._receive_loop(ws))
                    done, pending = await asyncio.wait(
                        {telemetry_task, screen_task, receive_task},
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    for task in pending:
                        task.cancel()
                    for task in done:
                        exc = task.exception()
                        if exc:
                            raise exc
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._active_ws = None
                self.stream_mode = "off"
                LOGGER.error("Baglanti hatasi: %s", exc)
                # If teacher's IP changed on reboot, auto-discover the new IP on the LAN!
                discovered = await asyncio.to_thread(discover_teacher_ws_url, token, 3.0)
                if discovered:
                    self.config["server_url"] = discovered
                    LOGGER.info("Yeni ogretmen IP bulundu: %s", discovered)
                await asyncio.sleep(reconnect_sec)


def _prompt_first_run_config() -> dict[str, Any] | None:
    """Show a simple tkinter setup window if LabManager-Ogrenci.exe is launched without config.json."""
    import os
    from pathlib import Path

    if os.environ.get("LAB_HEADLESS", "0") == "1":
        return None
    try:
        import tkinter as tk
        from tkinter import messagebox
    except Exception:
        return None

    result: dict[str, Any] = {}
    root = tk.Tk()
    root.title("DrAvanLabManager Öğrenci — İlk Kurulum")
    root.geometry("400x325")
    root.configure(bg="#0f172a")
    root.attributes("-topmost", True)

    tk.Label(
        root,
        text="DrAvanLabManager Öğrenci Kurulumu",
        fg="#38bdf8",
        bg="#0f172a",
        font=("Segoe UI", 12, "bold"),
    ).pack(pady=(14, 10))

    def _field(label: str, default: str = "") -> tk.Entry:
        tk.Label(root, text=label, fg="#cbd5e1", bg="#0f172a", font=("Segoe UI", 9)).pack(anchor="w", padx=18)
        e = tk.Entry(root, bg="#1e293b", fg="#f1f5f9", insertbackground="#f1f5f9", font=("Segoe UI", 10))
        if default:
            e.insert(0, default)
        e.pack(fill="x", padx=18, pady=(2, 8))
        return e

    ip_entry = _field("Öğretmen IP (IP değişiyorsa 'auto' bırakın):", "auto")
    tok_entry = _field("LAB_TOKEN (Öğretmen Panelindeki Sistem Bilgisi'nden):")
    room_entry = _field("Sınıf / Oda Kodu (örn. LAB-1, LAB-2):", "LAB-1")
    seat_entry = _field("Masa / Bilgisayar Numarası (örn. 1, 2, 3...):", "1")

    def on_save() -> None:
        ip = ip_entry.get().strip() or "auto"
        tok = tok_entry.get().strip()
        room_code = room_entry.get().strip() or "LAB-1"
        seat_raw = seat_entry.get().strip() or "1"
        if not tok:
            messagebox.showwarning("Eksik Bilgi", "Lütfen LAB_TOKEN alanını doldurun.", parent=root)
            return
        try:
            seat_num = max(1, int(seat_raw))
        except ValueError:
            seat_num = 1
        pc_name = f"PC-{seat_num:02d}"
        server_url = "auto" if ip.lower() == "auto" else f"ws://{ip}:8080/ws/agent"
        cfg = {
            "server_url": server_url,
            "lab_token": tok,
            "hostname": pc_name,
            "seat_number": seat_num,
            "room_code": room_code,
            "telemetry_interval_sec": 2.0,
            "reconnect_interval_sec": 5.0,
        }
        save_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
        try:
            (save_dir / "config.json").write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
        result.update(cfg)
        root.destroy()

    tk.Button(
        root,
        text="Kaydet ve Bağlan",
        command=on_save,
        bg="#22c55e",
        fg="#052e16",
        font=("Segoe UI", 10, "bold"),
        relief="flat",
        pady=6,
    ).pack(fill="x", padx=18, pady=(6, 12))

    root.mainloop()
    return result or None


def main() -> None:
    config = load_agent_config()
    if not config.get("lab_token"):
        prompted = _prompt_first_run_config()
        if prompted:
            config = prompted
        else:
            print("[Student Agent] HATA: lab_token bulunamadı! Önce öğretmen sunucusunu başlatın veya config.json oluşturun.")
            sys.exit(1)
    agent = StudentAgent(config)
    try:
        asyncio.run(agent.run_forever())
    except KeyboardInterrupt:
        print("[Student Agent] Kapatıldı.")


if __name__ == "__main__":
    main()
