"""FastAPI Teacher Server entry point (HTTP API + WebSockets + Static Web UI)."""

from __future__ import annotations

import csv
import io
import os
import re
import secrets
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from shared.config import load_or_create_server_config
from shared.discovery import TeacherDiscoveryBeacon, token_fingerprint
from shared.protocol import MessageType, make_message
from teacher_server.db import LabDatabase
from teacher_server.manager import ConnectionManager

if getattr(sys, "frozen", False):
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    DATA_DIR = Path(sys.executable).resolve().parent / "lab_data"
    STATIC_DIR = BUNDLE_DIR / "teacher_server" / "static"
else:
    DATA_DIR = Path(__file__).resolve().parent
    STATIC_DIR = DATA_DIR / "static"

PACKAGES_DIR = DATA_DIR / "packages"
SUBMISSIONS_DIR = DATA_DIR / "submissions"
STUDENT_FILES_DIR = DATA_DIR / "student_files"
SCREENSHOTS_DIR = DATA_DIR / "screenshots"
SHARED_FOLDER_DIR = DATA_DIR / "shared_folder"
PACKAGES_DIR.mkdir(parents=True, exist_ok=True)
SUBMISSIONS_DIR.mkdir(parents=True, exist_ok=True)
STUDENT_FILES_DIR.mkdir(parents=True, exist_ok=True)
SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
SHARED_FOLDER_DIR.mkdir(parents=True, exist_ok=True)

CONFIG_PATH = DATA_DIR / "server_config.json"
CONFIG = load_or_create_server_config(CONFIG_PATH)
DB = LabDatabase(DATA_DIR / "lab_manager.db")
MANAGER = ConnectionManager(DB)
ACTIVE_SESSIONS: set[str] = set()
SESSION_COOKIE_NAME = "lab_teacher_session"

app = FastAPI(title="DrAvanLabManager — Öğretmen Sunucusu", version="3.0.0")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

DISCOVERY_BEACON = TeacherDiscoveryBeacon(
    http_port=int(CONFIG.get("port", 8080)),
    lab_token=str(CONFIG.get("lab_token") or ""),
)
DISCOVERY_BEACON.start()


def _auth_enabled() -> bool:
    if os.environ.get("LAB_DISABLE_AUTH", "0") == "1":
        return False
    return bool(CONFIG.get("teacher_password"))


def _is_authenticated_cookie(cookie_val: str | None) -> bool:
    if not _auth_enabled():
        return True
    return bool(cookie_val and cookie_val in ACTIVE_SESSIONS)


@app.middleware("http")
async def teacher_auth_middleware(request: Request, call_next: Any) -> Response:
    path = request.url.path
    if not _auth_enabled():
        return await call_next(request)

    public_prefixes = (
        "/",
        "/static/",
        "/api/health",
        "/api/auth/",
        "/api/packages/download/",
        "/api/submissions/upload",
        "/api/student-files/upload",
        "/api/screenshots/upload",
        "/api/shared-folder",
    )
    if path == "/" or any(path.startswith(p) for p in public_prefixes if p != "/"):
        return await call_next(request)

    if path.startswith("/api/"):
        cookie = request.cookies.get(SESSION_COOKIE_NAME)
        if not _is_authenticated_cookie(cookie):
            return JSONResponse({"detail": "Öğretmen girişi gerekli"}, status_code=401)
    return await call_next(request)


def _safe_filename(name: str) -> str:
    clean = Path(name).name
    clean = re.sub(r"[^A-Za-z0-9._\-\u00C0-\u024F\u011E\u011F\u0130\u0131\u015E\u015F ]+", "_", clean).strip()
    if not clean or clean in (".", ".."):
        raise HTTPException(status_code=400, detail="Geçersiz dosya adı")
    return clean


class SeatUpdateRequest(BaseModel):
    seat_row: int
    seat_col: int


class StudentNameRequest(BaseModel):
    student_name: str


class InstallPackageRequest(BaseModel):
    client_ids: list[str] | None = None
    mode: str  # "winget" | "file"
    winget_id: str = ""
    filename: str = ""
    silent_args: str = ""


class DistributeFileRequest(BaseModel):
    client_ids: list[str] | None = None
    filename: str
    target_subfolder: str = "Ders_Dosyalari"


class CollectFilesRequest(BaseModel):
    client_ids: list[str] | None = None
    source_subfolder: str = "Odev"


class OpenUrlRequest(BaseModel):
    client_ids: list[str] | None = None
    url: str


class LockScreenRequest(BaseModel):
    client_ids: list[str] | None = None
    locked: bool
    message: str = "Öğretmen ekranı kilitledi. Lütfen tahtaya bakın."


class SendMessageRequest(BaseModel):
    client_ids: list[str] | None = None
    text: str


class ClearHandRequest(BaseModel):
    client_id: str


class KillProcessRequest(BaseModel):
    client_id: str
    pid: int | None = None
    process_name: str = ""


class WifiConnectRequest(BaseModel):
    client_ids: list[str] | None = None
    ssid: str
    password: str = ""


class ToggleControlRequest(BaseModel):
    client_ids: list[str] | None = None
    enabled: bool


class PowerActionRequest(BaseModel):
    client_ids: list[str] | None = None
    action: str  # "wol" | "shutdown" | "restart"


class CleanupRequest(BaseModel):
    client_ids: list[str] | None = None
    mode: str = "archive"  # "archive" | "lesson_only" | "full_wipe"


class AttendanceRequest(BaseModel):
    client_ids: list[str] | None = None
    session_name: str = ""


class ExamConfigRequest(BaseModel):
    exam_mode: bool = False
    auto_kill: bool = False
    banned_processes: list[str] = []


class DemoStartRequest(BaseModel):
    client_ids: list[str] | None = None
    source_client_id: str | None = None


class QuizStartRequest(BaseModel):
    client_ids: list[str] | None = None
    quiz_type: str = "choice"  # "choice" | "open"
    question: str
    options: list[str] = []
    image_b64: str = ""


class ScreenshotRequest(BaseModel):
    client_ids: list[str] | None = None


class GroupUpdateRequest(BaseModel):
    group_name: str


class ToggleBoolRequest(BaseModel):
    enabled: bool


class ClassChatSendRequest(BaseModel):
    text: str


class TimerStartRequest(BaseModel):
    client_ids: list[str] | None = None
    minutes: float = 10.0
    label: str = "Süre"
    auto_lock: bool = False


class SnippetPushRequest(BaseModel):
    client_ids: list[str] | None = None
    title: str = "Kod / Metin"
    content: str


class SettingsUpdateRequest(BaseModel):
    teacher_password: str | None = None
    network_alert_mbps: float | None = None
    start_locked: bool | None = None
    lock_message: str | None = None


class WebFilterRequest(BaseModel):
    client_ids: list[str] | None = None
    domains: list[str] = []


class RoomUpdateRequest(BaseModel):
    room_code: str


class ProtectedUpdateRequest(BaseModel):
    is_protected: bool


class AudioControlRequest(BaseModel):
    client_ids: list[str] | None = None
    muted: bool = True


class LoginRequest(BaseModel):
    password: str


class SelfUpdateRequest(BaseModel):
    client_ids: list[str] | None = None
    filename: str


class AgentControlRequest(BaseModel):
    client_ids: list[str] | None = None
    action: str  # "stop" | "uninstall"


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/auth/status")
async def auth_status(request: Request) -> dict[str, Any]:
    cookie = request.cookies.get(SESSION_COOKIE_NAME)
    return {
        "auth_required": _auth_enabled(),
        "authenticated": _is_authenticated_cookie(cookie),
    }


@app.post("/api/auth/login")
async def auth_login(body: LoginRequest, response: Response) -> dict[str, Any]:
    expected = str(CONFIG.get("teacher_password") or "")
    if not expected or secrets.compare_digest(body.password, expected):
        token = secrets.token_hex(24)
        ACTIVE_SESSIONS.add(token)
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=token,
            httponly=True,
            samesite="lax",
            max_age=60 * 60 * 12,
        )
        return {"ok": True}
    raise HTTPException(status_code=401, detail="Hatalı öğretmen şifresi")


@app.post("/api/auth/logout")
async def auth_logout(request: Request, response: Response) -> dict[str, Any]:
    cookie = request.cookies.get(SESSION_COOKIE_NAME)
    if cookie:
        ACTIVE_SESSIONS.discard(cookie)
    response.delete_cookie(SESSION_COOKIE_NAME)
    return {"ok": True}


@app.get("/api/health")
async def health() -> dict[str, Any]:
    online_count = sum(1 for c in MANAGER.clients.values() if c.online)
    return {
        "status": "ok",
        "service": "lab-manager-teacher",
        "fp": token_fingerprint(str(CONFIG.get("lab_token") or "")),
        "total_clients": len(MANAGER.clients),
        "online_clients": online_count,
        "network_alert_mbps": CONFIG.get("network_alert_mbps", 5.0),
    }


@app.get("/api/clients")
async def get_clients() -> dict[str, Any]:
    return {
        "clients": MANAGER.snapshot(),
        "network_alert_mbps": CONFIG.get("network_alert_mbps", 5.0),
    }


@app.get("/api/server-info")
async def get_server_info() -> dict[str, Any]:
    import socket

    lan_ip = "127.0.0.1"
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            lan_ip = s.getsockname()[0]
    except Exception:
        pass
    return {
        "lan_ip": lan_ip,
        "port": int(CONFIG.get("port", 8080)),
        "lab_token": CONFIG.get("lab_token", ""),
    }


@app.get("/api/tasks")
async def get_tasks(limit: int = 40) -> dict[str, Any]:
    return {"tasks": DB.list_recent_tasks(limit)}


@app.put("/api/clients/{client_id}/seat")
async def put_seat(client_id: str, body: SeatUpdateRequest) -> dict[str, Any]:
    ok = await MANAGER.update_seat(client_id, body.seat_row, body.seat_col)
    if not ok:
        raise HTTPException(status_code=404, detail="Bilgisayar bulunamadı")
    return {"ok": True}


@app.put("/api/clients/{client_id}/student-name")
async def put_student_name(client_id: str, body: StudentNameRequest) -> dict[str, Any]:
    ok = await MANAGER.update_student_name(client_id, body.student_name)
    if not ok:
        raise HTTPException(status_code=404, detail="Bilgisayar bulunamadı")
    return {"ok": True}


@app.delete("/api/clients/{client_id}")
async def delete_client_api(client_id: str) -> dict[str, Any]:
    ok = await MANAGER.delete_client(client_id)
    return {"ok": ok}


@app.put("/api/clients/{client_id}/group")
async def put_client_group(client_id: str, body: GroupUpdateRequest) -> dict[str, Any]:
    ok = await MANAGER.update_group_name(client_id, body.group_name)
    if not ok:
        raise HTTPException(status_code=404, detail="Bilgisayar bulunamadı")
    return {"ok": True}


@app.put("/api/clients/{client_id}/room")
async def put_client_room(client_id: str, body: RoomUpdateRequest) -> dict[str, Any]:
    ok = await MANAGER.update_room_code(client_id, body.room_code)
    if not ok:
        raise HTTPException(status_code=404, detail="Bilgisayar bulunamadı")
    return {"ok": True}


@app.put("/api/clients/{client_id}/protected")
async def put_client_protected(client_id: str, body: ProtectedUpdateRequest) -> dict[str, Any]:
    ok = await MANAGER.update_protected(client_id, body.is_protected)
    if not ok:
        raise HTTPException(status_code=404, detail="Bilgisayar bulunamadı")
    return {"ok": True}


# --- v3: Ortak Sınıf Klasörü (Öğretmen Kontrollü + Öğrenciler Arası Paylaşım) ---

def _check_teacher_or_token(request: Request, token: str) -> None:
    if token and token == CONFIG["lab_token"]:
        return
    cookie = request.cookies.get(SESSION_COOKIE_NAME)
    if _is_authenticated_cookie(cookie):
        return
    raise HTTPException(status_code=401, detail="Yetkisiz erişim")


@app.get("/api/shared-folder")
async def get_shared_folder(request: Request, token: str = Query(default="")) -> dict[str, Any]:
    _check_teacher_or_token(request, token)
    files = []
    for p in sorted(SHARED_FOLDER_DIR.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        if p.is_file():
            files.append({"filename": p.name, "size_bytes": p.stat().st_size})
    return {"enabled": MANAGER.shared_folder_enabled, "files": files}


@app.post("/api/shared-folder/toggle")
async def toggle_shared_folder(request: Request, body: ToggleBoolRequest) -> dict[str, Any]:
    if not _is_authenticated_cookie(request.cookies.get(SESSION_COOKIE_NAME)):
        raise HTTPException(status_code=401, detail="Öğretmen girişi gerekli")
    await MANAGER.set_shared_folder_enabled(body.enabled)
    return {"ok": True, "enabled": MANAGER.shared_folder_enabled}


@app.post("/api/shared-folder/upload")
async def upload_shared_folder(
    request: Request,
    file: UploadFile = File(...),
    token: str = Query(default=""),
    client_id: str = Query(default="teacher"),
) -> dict[str, Any]:
    _check_teacher_or_token(request, token)
    is_teacher = _is_authenticated_cookie(request.cookies.get(SESSION_COOKIE_NAME)) and not token
    if not is_teacher and not MANAGER.shared_folder_enabled:
        raise HTTPException(status_code=403, detail="Ortak klasör öğretmen tarafından kapatılmış")
    safe = _safe_filename(file.filename or "dosya.bin").replace(" ", "_")
    dest = SHARED_FOLDER_DIR / safe
    with dest.open("wb") as out:
        shutil.copyfileobj(file.file, out)
    return {"ok": True, "filename": safe, "size_bytes": dest.stat().st_size}


@app.get("/api/shared-folder/download/{filename}")
async def download_shared_folder(request: Request, filename: str, token: str = Query(default="")) -> FileResponse:
    _check_teacher_or_token(request, token)
    safe = _safe_filename(filename)
    target = SHARED_FOLDER_DIR / safe
    if not target.exists():
        raise HTTPException(status_code=404, detail="Dosya bulunamadı")
    return FileResponse(target, filename=safe)


@app.delete("/api/shared-folder/{filename}")
async def delete_shared_folder_file(request: Request, filename: str) -> dict[str, Any]:
    if not _is_authenticated_cookie(request.cookies.get(SESSION_COOKIE_NAME)):
        raise HTTPException(status_code=401, detail="Öğretmen girişi gerekli")
    safe = _safe_filename(filename)
    target = SHARED_FOLDER_DIR / safe
    if target.exists():
        target.unlink()
    return {"ok": True}


# --- v3: Öğretmen Kontrollü Sınıf Sohbeti, Sayaç, Bitirdim, Kod Panosu & Ayarlar ---

@app.get("/api/class-chat")
async def get_class_chat() -> dict[str, Any]:
    return {"enabled": MANAGER.class_chat_enabled, "messages": DB.list_class_chat(80)}


@app.post("/api/class-chat/toggle")
async def toggle_class_chat(body: ToggleBoolRequest) -> dict[str, Any]:
    await MANAGER.set_class_chat_enabled(body.enabled)
    return {"ok": True, "enabled": MANAGER.class_chat_enabled}


@app.post("/api/class-chat/send")
async def send_class_chat(body: ClassChatSendRequest) -> dict[str, Any]:
    row = await MANAGER.handle_class_chat_send("TEACHER", body.text, is_teacher=True)
    return {"ok": True, "message": row}


@app.delete("/api/class-chat/{msg_id}")
async def delete_class_chat_msg(msg_id: int) -> dict[str, Any]:
    ok = DB.delete_class_chat(msg_id)
    await MANAGER.broadcast_dashboard(
        make_message(MessageType.CLASS_CHAT_UPDATED, {"enabled": MANAGER.class_chat_enabled, "messages": DB.list_class_chat(80)})
    )
    return {"ok": ok}


@app.delete("/api/class-chat")
async def clear_class_chat_all() -> dict[str, Any]:
    DB.clear_class_chat()
    await MANAGER.broadcast_dashboard(
        make_message(MessageType.CLASS_CHAT_UPDATED, {"enabled": MANAGER.class_chat_enabled, "messages": []})
    )
    return {"ok": True}


@app.post("/api/actions/timer-start")
async def api_timer_start(body: TimerStartRequest) -> dict[str, Any]:
    secs = max(5, int(round(body.minutes * 60)))
    count = await MANAGER.start_timer(body.client_ids, secs, body.label, body.auto_lock)
    return {"ok": True, "count": count, "seconds": secs}


@app.post("/api/actions/timer-stop")
async def api_timer_stop(body: ScreenshotRequest) -> dict[str, Any]:
    count = await MANAGER.stop_timer(body.client_ids)
    return {"ok": True, "count": count}


@app.post("/api/actions/reset-done")
async def api_reset_done() -> dict[str, Any]:
    await MANAGER.reset_all_done()
    return {"ok": True}


@app.post("/api/actions/push-snippet")
async def api_push_snippet(body: SnippetPushRequest) -> dict[str, Any]:
    if not body.content.strip():
        raise HTTPException(status_code=400, detail="Gönderilecek metin/kod boş olamaz")
    count = await MANAGER.push_snippet(body.client_ids, body.title, body.content)
    return {"ok": True, "count": count}


@app.get("/api/settings")
async def get_settings() -> dict[str, Any]:
    return {
        "network_alert_mbps": float(CONFIG.get("network_alert_mbps", 5.0)),
        "has_password": bool(CONFIG.get("teacher_password")),
        "start_locked": bool(CONFIG.get("start_locked", False)),
        "lock_message": str(CONFIG.get("lock_message") or "Öğretmen ekranı kilitledi. Lütfen tahtaya bakın."),
    }


@app.post("/api/settings")
async def update_settings(body: SettingsUpdateRequest) -> dict[str, Any]:
    import json

    if body.teacher_password is not None and body.teacher_password.strip():
        CONFIG["teacher_password"] = body.teacher_password.strip()
    if body.network_alert_mbps is not None and body.network_alert_mbps > 0:
        CONFIG["network_alert_mbps"] = float(body.network_alert_mbps)
    if body.start_locked is not None:
        CONFIG["start_locked"] = bool(body.start_locked)
    if body.lock_message is not None and body.lock_message.strip():
        CONFIG["lock_message"] = body.lock_message.strip()
    CONFIG_PATH.write_text(json.dumps(CONFIG, indent=2, ensure_ascii=False), encoding="utf-8")
    return {
        "ok": True,
        "network_alert_mbps": CONFIG["network_alert_mbps"],
        "start_locked": CONFIG["start_locked"],
        "lock_message": CONFIG["lock_message"],
    }


@app.post("/api/actions/audio-control")
async def action_audio_control(body: AudioControlRequest) -> dict[str, Any]:
    tasks = await MANAGER.dispatch_task(
        client_ids=body.client_ids,
        msg_type=MessageType.AUDIO_CONTROL,
        title="Sesi Kapat (Sessiz)" if body.muted else "Sesi Aç",
        payload={"muted": body.muted},
        skip_protected=body.muted,
    )
    return {"ok": True, "count": len(tasks), "tasks": tasks}


@app.post("/api/actions/end-lesson")
async def action_end_lesson(body: ScreenshotRequest) -> dict[str, Any]:
    """One-click End Lesson macro: archive Desktop, close browsers, reset Done, lock screens (skips Protected PCs)."""
    targets = MANAGER.resolve_target_clients(body.client_ids, skip_protected=True)
    target_ids = [t.client_id for t in targets]
    if not target_ids:
        return {"ok": True, "count": 0}

    lock_msg = str(CONFIG.get("lock_message") or "Ders sona erdi. Bir sonraki ders için bekleyin.")
    await MANAGER.dispatch_task(
        client_ids=target_ids,
        msg_type=MessageType.CLEANUP_CLASS,
        title="Dersi Bitir: Arşivle & Tarayıcıları Kapat",
        payload={"mode": "archive"},
        skip_protected=True,
    )
    for t in targets:
        t.is_done = False
        t.locked = True
        await MANAGER.send_to_agent(t.client_id, make_message(MessageType.STUDENT_DONE, {"done": False}))
        await MANAGER.broadcast_dashboard(make_message(MessageType.CLIENT_UPDATED, t.to_dict()))
    await MANAGER.dispatch_task(
        client_ids=target_ids,
        msg_type=MessageType.LOCK_SCREEN,
        title="Dersi Bitir: Ekranları Kilitle",
        payload={"locked": True, "message": lock_msg},
        skip_protected=True,
    )
    return {"ok": True, "count": len(target_ids)}


# --- Paket ve Ders Dosyası Deposu ---

@app.get("/api/packages")
async def list_packages() -> dict[str, Any]:
    items = []
    for p in sorted(PACKAGES_DIR.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        if p.is_file():
            st = p.stat()
            items.append(
                {
                    "filename": p.name,
                    "size_bytes": st.st_size,
                    "modified_ts": st.st_mtime,
                }
            )
    return {"packages": items}


@app.post("/api/packages/upload")
async def upload_package(file: UploadFile = File(...)) -> dict[str, Any]:
    filename = _safe_filename(file.filename or "dosya.bin")
    dest = PACKAGES_DIR / filename
    with dest.open("wb") as out:
        shutil.copyfileobj(file.file, out)
    return {"ok": True, "filename": filename, "size_bytes": dest.stat().st_size}


@app.delete("/api/packages/{filename}")
async def delete_package(filename: str) -> dict[str, Any]:
    safe = _safe_filename(filename)
    target = PACKAGES_DIR / safe
    if not target.exists():
        raise HTTPException(status_code=404, detail="Dosya bulunamadı")
    target.unlink()
    return {"ok": True}


@app.get("/api/packages/download/{filename}")
async def download_package(filename: str, token: str = Query(default="")) -> FileResponse:
    if token != CONFIG["lab_token"]:
        raise HTTPException(status_code=401, detail="Geçersiz token")
    safe = _safe_filename(filename)
    target = PACKAGES_DIR / safe
    if not target.exists():
        raise HTTPException(status_code=404, detail="Dosya bulunamadı")
    return FileResponse(target, filename=safe)


# --- Ödev / Dosya Toplama ---

@app.post("/api/submissions/upload")
async def upload_submission(
    file: UploadFile = File(...),
    token: str = Query(default=""),
    client_id: str = Query(default="unknown"),
    task_id: str = Query(default=""),
) -> dict[str, Any]:
    if token != CONFIG["lab_token"]:
        raise HTTPException(status_code=401, detail="Geçersiz token")

    client = MANAGER.clients.get(client_id)
    pc_label = client.hostname if client else client_id
    student_label = f"_{client.student_name}" if (client and client.student_name) else ""
    day_folder = datetime.now().strftime("%Y-%m-%d")
    ts = datetime.now().strftime("%H%M%S")
    safe_name = _safe_filename(f"{pc_label}{student_label}_{ts}.zip").replace(" ", "_")

    dest_dir = SUBMISSIONS_DIR / day_folder
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / safe_name
    with dest.open("wb") as out:
        shutil.copyfileobj(file.file, out)

    rel_path = f"{day_folder}/{safe_name}"
    if task_id:
        updated = DB.update_task(task_id, "success", f"Toplandı: {safe_name}")
        if updated:
            await MANAGER.broadcast_dashboard(make_message(MessageType.TASK_STATUS, updated))

    return {"ok": True, "path": rel_path, "size_bytes": dest.stat().st_size}


@app.get("/api/submissions")
async def list_submissions() -> dict[str, Any]:
    items = []
    for p in sorted(SUBMISSIONS_DIR.rglob("*.zip"), key=lambda x: x.stat().st_mtime, reverse=True):
        if p.is_file():
            rel = p.relative_to(SUBMISSIONS_DIR).as_posix()
            st = p.stat()
            items.append(
                {
                    "path": rel,
                    "filename": p.name,
                    "size_bytes": st.st_size,
                    "modified_ts": st.st_mtime,
                }
            )
    return {"submissions": items[:60]}


@app.get("/api/submissions/download/{sub_path:path}")
async def download_submission(sub_path: str) -> FileResponse:
    target = (SUBMISSIONS_DIR / sub_path).resolve()
    if not str(target).startswith(str(SUBMISSIONS_DIR.resolve())) or not target.exists():
        raise HTTPException(status_code=404, detail="Ödev dosyası bulunamadı")
    return FileResponse(target, filename=target.name)


# --- Toplu Öğretmen Aksiyonları ---

@app.post("/api/actions/install-package")
async def action_install_package(body: InstallPackageRequest) -> dict[str, Any]:
    if body.mode == "winget":
        wid = body.winget_id.strip()
        if not wid:
            raise HTTPException(status_code=400, detail="winget_id boş olamaz")
        tasks = await MANAGER.dispatch_task(
            client_ids=body.client_ids,
            msg_type=MessageType.INSTALL_PACKAGE,
            title=f"Kurulum (winget): {wid}",
            payload={"mode": "winget", "winget_id": wid},
        )
        return {"ok": True, "count": len(tasks), "tasks": tasks}

    if body.mode == "file":
        safe = _safe_filename(body.filename)
        if not (PACKAGES_DIR / safe).exists():
            raise HTTPException(status_code=404, detail="Paket dosyası bulunamadı")
        tasks = await MANAGER.dispatch_task(
            client_ids=body.client_ids,
            msg_type=MessageType.INSTALL_PACKAGE,
            title=f"Kurulum: {safe}",
            payload={
                "mode": "file",
                "filename": safe,
                "silent_args": body.silent_args.strip(),
            },
        )
        return {"ok": True, "count": len(tasks), "tasks": tasks}

    raise HTTPException(status_code=400, detail="Geçersiz kurulum modu")


@app.post("/api/actions/distribute-file")
async def action_distribute_file(body: DistributeFileRequest) -> dict[str, Any]:
    safe = _safe_filename(body.filename)
    if not (PACKAGES_DIR / safe).exists():
        raise HTTPException(status_code=404, detail="Gönderilecek dosya bulunamadı")
    subfolder = _safe_filename(body.target_subfolder or "Ders_Dosyalari")
    tasks = await MANAGER.dispatch_task(
        client_ids=body.client_ids,
        msg_type=MessageType.DISTRIBUTE_FILE,
        title=f"Dosya Gönder: {safe}",
        payload={"filename": safe, "target_subfolder": subfolder},
    )
    return {"ok": True, "count": len(tasks), "tasks": tasks}


@app.post("/api/actions/collect-files")
async def action_collect_files(body: CollectFilesRequest) -> dict[str, Any]:
    subfolder = _safe_filename(body.source_subfolder or "Odev")
    tasks = await MANAGER.dispatch_task(
        client_ids=body.client_ids,
        msg_type=MessageType.COLLECT_FILES,
        title=f"Ödev Topla: Masaüstü\\{subfolder}",
        payload={"source_subfolder": subfolder},
    )
    return {"ok": True, "count": len(tasks), "tasks": tasks}


@app.post("/api/actions/open-url")
async def action_open_url(body: OpenUrlRequest) -> dict[str, Any]:
    url = body.url.strip()
    if not url:
        raise HTTPException(status_code=400, detail="URL boş olamaz")
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    tasks = await MANAGER.dispatch_task(
        client_ids=body.client_ids,
        msg_type=MessageType.OPEN_URL,
        title=f"Link Aç: {url}",
        payload={"url": url},
    )
    return {"ok": True, "count": len(tasks), "tasks": tasks}


# --- Faz 4: Mesajlaşma, Sınıf Kontrolü, Wi-Fi/İnternet, USB, Güç & Temizlik ---

@app.get("/api/messages")
async def get_messages(limit: int = 50) -> dict[str, Any]:
    return {"messages": DB.list_recent_messages(limit)}


@app.delete("/api/messages/{message_id}")
async def delete_message(message_id: int) -> dict[str, Any]:
    ok = await MANAGER.delete_message(message_id)
    return {"ok": ok}


@app.delete("/api/messages")
async def clear_all_messages() -> dict[str, Any]:
    count = await MANAGER.clear_messages()
    return {"ok": True, "deleted": count}


# --- v2: Öğrenci -> Öğretmen Dosya Gönderme ---

@app.post("/api/student-files/upload")
async def upload_student_file_api(
    file: UploadFile = File(...),
    token: str = Query(default=""),
    client_id: str = Query(default="unknown"),
) -> dict[str, Any]:
    if token != CONFIG["lab_token"]:
        raise HTTPException(status_code=401, detail="Geçersiz token")

    client = MANAGER.clients.get(client_id)
    pc_label = client.hostname if client else client_id
    day_folder = datetime.now().strftime("%Y-%m-%d")
    ts = datetime.now().strftime("%H%M%S")
    orig_safe = _safe_filename(file.filename or "dosya.bin").replace(" ", "_")
    saved_name = _safe_filename(f"{pc_label}_{ts}_{orig_safe}").replace(" ", "_")

    dest_dir = STUDENT_FILES_DIR / day_folder
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / saved_name
    with dest.open("wb") as out:
        shutil.copyfileobj(file.file, out)

    rel_path = f"{day_folder}/{saved_name}"
    msg_text = f"📎 Dosya gönderdi: {orig_safe} ||/api/student-files/download/{rel_path}"
    await MANAGER.handle_student_message(client_id, msg_text)
    return {"ok": True, "path": rel_path, "filename": orig_safe}


@app.get("/api/student-files/download/{sub_path:path}")
async def download_student_file(sub_path: str) -> FileResponse:
    target = (STUDENT_FILES_DIR / sub_path).resolve()
    if not str(target).startswith(str(STUDENT_FILES_DIR.resolve())) or not target.exists():
        raise HTTPException(status_code=404, detail="Dosya bulunamadı")
    return FileResponse(target, filename=target.name)


# --- v2: Ekran Görüntüsü Arşivi, Hızlı Mini Quiz & Donanım Envanteri ---

@app.post("/api/screenshots/upload")
async def upload_hd_screenshot(
    file: UploadFile = File(...),
    token: str = Query(default=""),
    client_id: str = Query(default="unknown"),
    task_id: str = Query(default=""),
) -> dict[str, Any]:
    if token != CONFIG["lab_token"]:
        raise HTTPException(status_code=401, detail="Geçersiz token")

    client = MANAGER.clients.get(client_id)
    pc_label = client.hostname if client else client_id
    student_part = f"_{client.student_name}" if (client and client.student_name) else ""
    day_folder = datetime.now().strftime("%Y-%m-%d")
    ts = datetime.now().strftime("%H%M%S")
    fname = _safe_filename(f"{pc_label}{student_part}_{ts}_HD.png").replace(" ", "_")

    dest_dir = SCREENSHOTS_DIR / day_folder
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / fname
    with dest.open("wb") as out:
        shutil.copyfileobj(file.file, out)

    rel = f"{day_folder}/{fname}"
    if task_id:
        updated = DB.update_task(task_id, "success", f"HD Ekran Görüntüsü: {fname}")
        if updated:
            await MANAGER.broadcast_dashboard(make_message(MessageType.TASK_STATUS, updated))
    return {"ok": True, "filename": fname, "url": f"/api/screenshots/download/{rel}"}


@app.post("/api/actions/screenshot")
async def action_screenshot(body: ScreenshotRequest) -> dict[str, Any]:
    tasks = await MANAGER.dispatch_task(
        client_ids=body.client_ids,
        msg_type=MessageType.CAPTURE_HD_SCREENSHOT,
        title="HD Ekran Görüntüsü Al",
        payload={},
    )
    return {"ok": True, "count": len(tasks), "tasks": tasks}


@app.get("/api/screenshots")
async def list_screenshots() -> dict[str, Any]:
    items = []
    files = [
        p
        for p in SCREENSHOTS_DIR.rglob("*")
        if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg")
    ]
    for p in sorted(files, key=lambda x: x.stat().st_mtime, reverse=True):
        rel = p.relative_to(SCREENSHOTS_DIR).as_posix()
        items.append({"filename": p.name, "url": f"/api/screenshots/download/{rel}", "size_bytes": p.stat().st_size})
    return {"screenshots": items[:80]}


@app.get("/api/screenshots/download/{sub_path:path}")
async def download_screenshot(sub_path: str) -> FileResponse:
    target = (SCREENSHOTS_DIR / sub_path).resolve()
    if not str(target).startswith(str(SCREENSHOTS_DIR.resolve())) or not target.exists():
        raise HTTPException(status_code=404, detail="Ekran görüntüsü bulunamadı")
    return FileResponse(target, filename=target.name)


@app.post("/api/quiz/start")
async def api_quiz_start(body: QuizStartRequest) -> dict[str, Any]:
    if not body.question.strip():
        raise HTTPException(status_code=400, detail="Soru metni boş olamaz")
    if body.quiz_type == "choice" and len([o for o in body.options if o.strip()]) < 2:
        raise HTTPException(status_code=400, detail="Çoktan seçmeli soru için en az 2 seçenek gerekli")
    quiz = await MANAGER.start_quiz(
        body.client_ids,
        body.question,
        body.options,
        quiz_type=body.quiz_type,
        image_b64=body.image_b64,
    )
    return {"ok": True, "quiz": quiz}


@app.post("/api/quiz/stop")
async def api_quiz_stop() -> dict[str, Any]:
    await MANAGER.stop_quiz()
    return {"ok": True}


@app.get("/api/quiz/status")
async def api_quiz_status() -> dict[str, Any]:
    return {"quiz": MANAGER.active_quiz}


@app.get("/api/quiz/export.csv")
async def export_quiz_csv() -> Response:
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(["Soru", "Bilgisayar", "Öğrenci", "Cevap"])
    q = MANAGER.active_quiz
    if q:
        for ans in (q.get("answers") or {}).values():
            writer.writerow([q.get("question", ""), ans.get("hostname", ""), ans.get("student_name", ""), ans.get("option_text", "")])
    csv_bytes = ("\ufeff" + buf.getvalue()).encode("utf-8")
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="quiz_sonuclari.csv"'},
    )


@app.get("/api/inventory/export.csv")
async def export_inventory_csv() -> Response:
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(
        ["Bilgisayar", "Öğrenci", "Durum", "IP", "MAC", "İşletim Sistemi", "Ağ", "CPU %", "RAM %", "Disk C %", "Boş Disk (GB)", "Son Görülme"]
    )
    for c in MANAGER.snapshot():
        net_str = f"Wi-Fi: {c['wifi_ssid']}" if c.get("wifi_ssid") else c.get("network_type", "")
        writer.writerow(
            [
                c["hostname"],
                c["student_name"],
                "Çevrimiçi" if c["online"] else "Çevrimdışı",
                c["ip_address"],
                c["mac_address"],
                c["os_info"],
                net_str,
                c["cpu_percent"],
                c["ram_percent"],
                c.get("disk_percent", 0),
                c.get("disk_free_gb", 0),
                c["last_seen"],
            ]
        )
    csv_bytes = ("\ufeff" + buf.getvalue()).encode("utf-8")
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="laboratuvar_envanter.csv"'},
    )


@app.post("/api/actions/send-message")
async def action_send_message(body: SendMessageRequest) -> dict[str, Any]:
    if not body.text.strip():
        raise HTTPException(status_code=400, detail="Mesaj boş olamaz")
    count = await MANAGER.send_teacher_message(body.client_ids, body.text)
    return {"ok": True, "count": count}


@app.post("/api/actions/clear-hand")
async def action_clear_hand(body: ClearHandRequest) -> dict[str, Any]:
    ok = await MANAGER.clear_hand(body.client_id)
    return {"ok": ok}


@app.post("/api/actions/lock-screen")
async def action_lock_screen(body: LockScreenRequest) -> dict[str, Any]:
    skip_prot = body.locked
    targets = MANAGER.resolve_target_clients(body.client_ids, skip_protected=skip_prot)
    msg_text = body.message.strip() or str(CONFIG.get("lock_message") or "Öğretmen ekranı kilitledi. Lütfen tahtaya bakın.")
    for t in targets:
        t.locked = body.locked
        await MANAGER.broadcast_dashboard(make_message(MessageType.CLIENT_UPDATED, t.to_dict()))
    tasks = await MANAGER.dispatch_task(
        client_ids=body.client_ids,
        msg_type=MessageType.LOCK_SCREEN,
        title="Ekranı Kilitle" if body.locked else "Ekran Kilidini Aç",
        payload={"locked": body.locked, "message": msg_text},
        skip_protected=skip_prot,
    )
    return {"ok": True, "count": len(tasks), "tasks": tasks}


@app.post("/api/actions/kill-process")
async def action_kill_process(body: KillProcessRequest) -> dict[str, Any]:
    label = body.process_name or str(body.pid or "")
    tasks = await MANAGER.dispatch_task(
        client_ids=[body.client_id],
        msg_type=MessageType.KILL_PROCESS,
        title=f"Uygulamayı Kapat: {label}",
        payload={"pid": body.pid, "process_name": body.process_name},
    )
    return {"ok": True, "count": len(tasks), "tasks": tasks}


@app.post("/api/actions/wifi-connect")
async def action_wifi_connect(body: WifiConnectRequest) -> dict[str, Any]:
    if not body.ssid.strip():
        raise HTTPException(status_code=400, detail="SSID boş olamaz")
    tasks = await MANAGER.dispatch_task(
        client_ids=body.client_ids,
        msg_type=MessageType.WIFI_CONNECT,
        title=f"Wi-Fi Bağla: {body.ssid.strip()}",
        payload={"ssid": body.ssid.strip(), "password": body.password},
    )
    return {"ok": True, "count": len(tasks), "tasks": tasks}


@app.post("/api/actions/internet-control")
async def action_internet_control(body: ToggleControlRequest) -> dict[str, Any]:
    skip_prot = not body.enabled
    targets = MANAGER.resolve_target_clients(body.client_ids, skip_protected=skip_prot)
    for t in targets:
        t.internet_blocked = not body.enabled
        await MANAGER.broadcast_dashboard(make_message(MessageType.CLIENT_UPDATED, t.to_dict()))
    tasks = await MANAGER.dispatch_task(
        client_ids=body.client_ids,
        msg_type=MessageType.INTERNET_CONTROL,
        title="İnterneti Aç" if body.enabled else "Dış İnterneti Kes",
        payload={"enabled": body.enabled},
        skip_protected=skip_prot,
    )
    return {"ok": True, "count": len(tasks), "tasks": tasks}


@app.post("/api/actions/web-filter")
async def action_web_filter(body: WebFilterRequest) -> dict[str, Any]:
    clean = [d.strip() for d in body.domains if d.strip()]
    skip_prot = len(clean) > 0
    targets = MANAGER.resolve_target_clients(body.client_ids, skip_protected=skip_prot)
    for t in targets:
        t.web_filter_count = len(clean)
        await MANAGER.broadcast_dashboard(make_message(MessageType.CLIENT_UPDATED, t.to_dict()))
    title = f"Web Sitesi Engelle ({len(clean)} site)" if clean else "Web Sitesi Engellerini Kaldır"
    tasks = await MANAGER.dispatch_task(
        client_ids=body.client_ids,
        msg_type=MessageType.WEB_FILTER,
        title=title,
        payload={"domains": clean},
        skip_protected=skip_prot,
    )
    return {"ok": True, "count": len(tasks), "tasks": tasks}


@app.post("/api/actions/usb-control")
async def action_usb_control(body: ToggleControlRequest) -> dict[str, Any]:
    skip_prot = not body.enabled
    targets = MANAGER.resolve_target_clients(body.client_ids, skip_protected=skip_prot)
    for t in targets:
        t.usb_blocked = not body.enabled
        await MANAGER.broadcast_dashboard(make_message(MessageType.CLIENT_UPDATED, t.to_dict()))
    tasks = await MANAGER.dispatch_task(
        client_ids=body.client_ids,
        msg_type=MessageType.USB_CONTROL,
        title="USB Erişimini Aç" if body.enabled else "USB Bellekleri Kilitle",
        payload={"enabled": body.enabled},
        skip_protected=skip_prot,
    )
    return {"ok": True, "count": len(tasks), "tasks": tasks}


@app.post("/api/actions/power")
async def action_power(body: PowerActionRequest) -> dict[str, Any]:
    if body.action == "wol":
        sent = MANAGER.send_wake_on_lan(body.client_ids)
        return {"ok": True, "count": sent, "action": "wol"}
    if body.action not in ("shutdown", "restart"):
        raise HTTPException(status_code=400, detail="Geçersiz güç komutu")
    title = "Bilgisayarı Kapat" if body.action == "shutdown" else "Yeniden Başlat"
    tasks = await MANAGER.dispatch_task(
        client_ids=body.client_ids,
        msg_type=MessageType.POWER_ACTION,
        title=title,
        payload={"action": body.action},
        skip_protected=True,
    )
    return {"ok": True, "count": len(tasks), "tasks": tasks}


@app.post("/api/actions/cleanup")
async def action_cleanup(body: CleanupRequest) -> dict[str, Any]:
    mode = body.mode if body.mode in ("archive", "lesson_only", "full_wipe") else "archive"
    label_map = {
        "archive": "Masaüstünü Arşivle/Klasörle",
        "lesson_only": "Ders Dosyalarını Temizle",
        "full_wipe": "Tam Temizlik (İndirilenler Dahil)",
    }
    tasks = await MANAGER.dispatch_task(
        client_ids=body.client_ids,
        msg_type=MessageType.CLEANUP_CLASS,
        title=label_map[mode],
        payload={"mode": mode},
        skip_protected=True,
    )
    return {"ok": True, "count": len(tasks), "tasks": tasks}


# --- Faz 5: Yoklama, Sınav Modu & Ekran Yansıtma (Demo) ---

@app.post("/api/actions/request-attendance")
async def action_request_attendance(body: AttendanceRequest) -> dict[str, Any]:
    session = body.session_name.strip() or datetime.now().strftime("%Y-%m-%d %H:%M Ders Yoklaması")
    targets = MANAGER.resolve_target_clients(body.client_ids)
    for t in targets:
        await MANAGER.send_to_agent(
            t.client_id, make_message(MessageType.REQUEST_ATTENDANCE, {"session_name": session})
        )
    return {"ok": True, "count": len(targets), "session_name": session}


@app.get("/api/attendance")
async def get_attendance(session_name: str | None = None) -> dict[str, Any]:
    return {"records": DB.list_attendance(session_name=session_name)}


@app.get("/api/attendance/export.csv")
async def export_attendance_csv(session_name: str | None = None) -> Response:
    records = DB.list_attendance(session_name=session_name, limit=1000)
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(["Oturum", "Bilgisayar", "Sınıf", "Öğrenci Adı", "Tarih/Saat"])
    for r in records:
        writer.writerow(
            [r["session_name"], r["hostname"], r["class_name"], r["student_name"], r["created_at"]]
        )
    # UTF-8 BOM so Turkish characters open cleanly in Microsoft Excel
    csv_bytes = ("\ufeff" + buf.getvalue()).encode("utf-8")
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="yoklama.csv"'},
    )


@app.get("/api/exam-config")
async def get_exam_config() -> dict[str, Any]:
    return MANAGER.exam_config


@app.post("/api/exam-config")
async def post_exam_config(body: ExamConfigRequest) -> dict[str, Any]:
    MANAGER.exam_config = {
        "exam_mode": body.exam_mode,
        "auto_kill": body.auto_kill,
        "banned_processes": [p.strip() for p in body.banned_processes if p.strip()],
    }
    return {"ok": True, **MANAGER.exam_config}


@app.post("/api/actions/exam-enforce")
async def action_exam_enforce(body: DemoStartRequest) -> dict[str, Any]:
    banned = MANAGER.exam_config.get("banned_processes", [])
    tasks = await MANAGER.dispatch_task(
        client_ids=body.client_ids,
        msg_type=MessageType.EXAM_ENFORCE,
        title="Yasaklı Uygulamaları Kapat",
        payload={"banned_processes": banned},
    )
    return {"ok": True, "count": len(tasks), "tasks": tasks}


@app.post("/api/actions/demo-start")
async def action_demo_start(body: DemoStartRequest) -> dict[str, Any]:
    count = await MANAGER.start_demo(body.client_ids, source_client_id=body.source_client_id)
    return {"ok": True, "active": True, "count": count}


@app.post("/api/actions/demo-stop")
async def action_demo_stop() -> dict[str, Any]:
    await MANAGER.stop_demo()
    return {"ok": True, "active": False}


@app.post("/api/actions/self-update")
async def action_self_update(body: SelfUpdateRequest) -> dict[str, Any]:
    safe = _safe_filename(body.filename)
    if not (PACKAGES_DIR / safe).exists():
        raise HTTPException(status_code=404, detail="Güncelleme dosyası bulunamadı")
    tasks = await MANAGER.dispatch_task(
        client_ids=body.client_ids,
        msg_type=MessageType.SELF_UPDATE,
        title=f"Ajan Güncelle: {safe}",
        payload={"filename": safe},
    )
    return {"ok": True, "count": len(tasks), "tasks": tasks}


@app.post("/api/actions/agent-control")
async def action_agent_control(body: AgentControlRequest) -> dict[str, Any]:
    if body.action not in ("stop", "uninstall"):
        raise HTTPException(status_code=400, detail="Geçersiz ajan komutu")
    title = "Öğrenci Ajanını Durdur" if body.action == "stop" else "Öğrenci Ajanını Kaldır (Uninstall)"
    tasks = await MANAGER.dispatch_task(
        client_ids=body.client_ids,
        msg_type=MessageType.AGENT_CONTROL,
        title=title,
        payload={"action": body.action},
    )
    return {"ok": True, "count": len(tasks), "tasks": tasks}


@app.post("/api/server/shutdown")
async def server_shutdown() -> dict[str, Any]:
    import threading
    import time as _time

    def _delayed_exit() -> None:
        _time.sleep(0.5)
        os._exit(0)

    threading.Thread(target=_delayed_exit, daemon=True).start()
    return {"ok": True, "message": "Öğretmen sunucusu kapatılıyor..."}


# --- WebSockets ---

@app.websocket("/ws/dashboard")
async def ws_dashboard(websocket: WebSocket) -> None:
    cookie = websocket.cookies.get(SESSION_COOKIE_NAME)
    if not _is_authenticated_cookie(cookie):
        await websocket.close(code=4401, reason="Öğretmen girişi gerekli")
        return
    await websocket.accept()
    await MANAGER.register_dashboard(websocket)
    try:
        while True:
            msg = await websocket.receive_json()
            msg_type = msg.get("type")
            payload = msg.get("payload") or {}

            if msg_type == "focus_client":
                target = payload.get("client_id")
                await MANAGER.set_dashboard_focus(websocket, str(target) if target else None)
            elif msg_type == "set_preview_paused":
                await MANAGER.set_dashboard_preview_paused(websocket, bool(payload.get("paused", False)))
            elif msg_type == MessageType.REMOTE_INPUT.value:
                target = str(payload.get("client_id") or "")
                if target:
                    await MANAGER.forward_remote_input(target, payload)
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        await MANAGER.unregister_dashboard(websocket)


@app.websocket("/ws/agent")
async def ws_agent(websocket: WebSocket) -> None:
    token = websocket.query_params.get("token", "")
    if token != CONFIG["lab_token"]:
        await websocket.close(code=4001, reason="Geçersiz LAB_TOKEN")
        return

    await websocket.accept()
    client_id: str | None = None
    peer_ip = websocket.client.host if websocket.client else ""

    try:
        hello_msg = await websocket.receive_json()
        if hello_msg.get("type") != MessageType.HELLO.value:
            await websocket.close(code=4002, reason="İlk mesaj HELLO olmalı")
            return

        state = await MANAGER.register_agent(
            websocket=websocket,
            hello_payload=hello_msg.get("payload", {}),
            peer_ip=peer_ip,
        )
        client_id = state.client_id
        auto_lock_this = bool(CONFIG.get("start_locked", False)) and not state.is_protected
        if auto_lock_this:
            state.locked = True
            await MANAGER.broadcast_dashboard(make_message(MessageType.CLIENT_UPDATED, state.to_dict()))
        await websocket.send_json(
            make_message(
                MessageType.WELCOME,
                {
                    "client_id": client_id,
                    "telemetry_interval_sec": 3.0,
                    "stream_mode": state.stream_mode,
                    "start_locked": auto_lock_this,
                    "lock_message": str(CONFIG.get("lock_message") or "Ders başlamak üzere, lütfen bekleyin."),
                    "unlock_password": str(CONFIG.get("teacher_password") or "ogretmen123"),
                },
            )
        )

        while True:
            msg = await websocket.receive_json()
            msg_type = msg.get("type")
            payload = msg.get("payload") or {}

            if msg_type == MessageType.TELEMETRY.value:
                await MANAGER.handle_telemetry(client_id, payload)
            elif msg_type == MessageType.SCREEN_FRAME.value:
                await MANAGER.handle_screen_frame(client_id, payload)
            elif msg_type == MessageType.TASK_STATUS.value:
                await MANAGER.handle_task_status(client_id, payload)
            elif msg_type == MessageType.STUDENT_MESSAGE.value:
                await MANAGER.handle_student_message(client_id, str(payload.get("text") or ""))
            elif msg_type == MessageType.RAISE_HAND.value:
                await MANAGER.handle_raise_hand(client_id)
            elif msg_type == MessageType.ATTENDANCE_REPLY.value:
                await MANAGER.handle_attendance_reply(client_id, payload)
            elif msg_type == MessageType.QUIZ_ANSWER.value:
                await MANAGER.handle_quiz_answer(client_id, payload)
            elif msg_type == MessageType.STUDENT_DONE.value:
                await MANAGER.handle_student_done(client_id, bool(payload.get("done", False)))
            elif msg_type == MessageType.CLASS_CHAT_SEND.value:
                await MANAGER.handle_class_chat_send(client_id, str(payload.get("text") or ""), is_teacher=False)
            elif msg_type == MessageType.PONG.value:
                pass
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        if client_id is not None:
            await MANAGER.disconnect_agent(client_id, websocket)


def main() -> None:
    host = CONFIG.get("host", "0.0.0.0")
    port = int(CONFIG.get("port", 8080))
    print(f"[Lab Manager] Öğretmen Sunucusu başlatılıyor: http://127.0.0.1:{port}")
    print(f"[Lab Manager] LAB_TOKEN: {CONFIG['lab_token']}")
    uvicorn.run(
        app,
        host=host,
        port=port,
        log_level="info",
        ws_ping_interval=30,
        ws_ping_timeout=45,
    )


if __name__ == "__main__":
    main()
