"""Shared WebSocket JSON protocol for Teacher Server and Student Agent."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any


class MessageType(str, Enum):
    # Agent -> Server
    HELLO = "hello"
    TELEMETRY = "telemetry"
    SCREEN_FRAME = "screen_frame"          # Faz 2
    TASK_STATUS = "task_status"            # Faz 3
    STUDENT_MESSAGE = "student_message"    # Faz 4
    RAISE_HAND = "raise_hand"              # Faz 4
    ATTENDANCE_REPLY = "attendance_reply"  # Faz 5
    QUIZ_ANSWER = "quiz_answer"            # v2
    CLASS_CHAT_SEND = "class_chat_send"    # v3 student -> class chat
    STUDENT_DONE = "student_done"          # v3 student "Bitirdim" toggle
    PONG = "pong"

    # Server -> Agent
    WELCOME = "welcome"
    PING = "ping"
    SET_STREAM_MODE = "set_stream_mode"    # Faz 2 (grid | focus | off)
    REMOTE_INPUT = "remote_input"          # Faz 2
    INSTALL_PACKAGE = "install_package"    # Faz 3
    DISTRIBUTE_FILE = "distribute_file"    # Faz 3
    OPEN_URL = "open_url"                  # Faz 3
    COLLECT_FILES = "collect_files"        # Faz 3
    LOCK_SCREEN = "lock_screen"            # Faz 4
    TEACHER_MESSAGE = "teacher_message"    # Faz 4
    KILL_PROCESS = "kill_process"          # Faz 4
    WIFI_CONNECT = "wifi_connect"          # Faz 4
    INTERNET_CONTROL = "internet_control"  # Faz 4
    USB_CONTROL = "usb_control"            # Faz 4
    POWER_ACTION = "power_action"          # Faz 4
    CLEANUP_CLASS = "cleanup_class"        # Faz 4
    REQUEST_ATTENDANCE = "request_attendance"  # Faz 5
    EXAM_ENFORCE = "exam_enforce"              # Faz 5
    DEMO_FRAME = "demo_frame"                  # Faz 5
    DEMO_STOP = "demo_stop"                    # Faz 5
    SELF_UPDATE = "self_update"                # Faz 6
    AGENT_CONTROL = "agent_control"            # stop | uninstall
    QUIZ_START = "quiz_start"                  # v2
    QUIZ_STOP = "quiz_stop"                    # v2
    CAPTURE_HD_SCREENSHOT = "capture_hd_screenshot"  # v2.1 Full HD screenshot
    SHARED_FOLDER_STATE = "shared_folder_state"  # v3
    CLASS_CHAT_STATE = "class_chat_state"        # v3
    CLASS_CHAT_MESSAGE = "class_chat_message"    # v3
    TIMER_START = "timer_start"                  # v3
    TIMER_STOP = "timer_stop"                    # v3
    PUSH_SNIPPET = "push_snippet"                # v3
    WEB_FILTER = "web_filter"                    # v3.1 website blocklist control
    AUDIO_CONTROL = "audio_control"              # v3.1 mute / unmute

    # Server -> Dashboard UI
    STATE_SNAPSHOT = "state_snapshot"
    CLIENT_UPDATED = "client_updated"
    CLIENT_OFFLINE = "client_offline"
    MESSAGES_UPDATED = "messages_updated"      # v2
    QUIZ_UPDATED = "quiz_updated"              # v2
    CLASS_CHAT_UPDATED = "class_chat_updated"  # v3
    ERROR = "error"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def make_message(msg_type: MessageType | str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    t = msg_type.value if isinstance(msg_type, MessageType) else str(msg_type)
    return {
        "type": t,
        "ts": utc_now_iso(),
        "payload": payload or {},
    }
