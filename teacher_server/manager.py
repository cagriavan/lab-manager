"""In-memory connection and state manager for Student Agents and Dashboard UIs."""

from __future__ import annotations

import asyncio
import socket
import uuid
from dataclasses import dataclass, field
from typing import Any

from fastapi import WebSocket

from shared.protocol import MessageType, make_message, utc_now_iso
from teacher_server.db import LabDatabase


@dataclass
class ClientRuntimeState:
    client_id: str
    hostname: str
    student_name: str = ""
    group_name: str = ""
    room_code: str = "LAB-1"
    is_protected: bool = False
    ip_address: str = ""
    mac_address: str = ""
    os_info: str = ""
    seat_row: int = 0
    seat_col: int = 0
    online: bool = False
    last_seen: str = field(default_factory=utc_now_iso)
    # Live telemetry fields
    active_window: str = ""
    active_process: str = ""
    cpu_percent: float = 0.0
    ram_percent: float = 0.0
    disk_percent: float = 0.0
    disk_free_gb: float = 0.0
    net_down_kbps: float = 0.0
    net_up_kbps: float = 0.0
    net_total_down_mb: float = 0.0
    net_total_up_mb: float = 0.0
    wifi_ssid: str = ""
    network_type: str = ""
    top_net_processes: list[dict[str, Any]] = field(default_factory=list)
    hand_raised: bool = False
    is_done: bool = False
    locked: bool = False
    internet_blocked: bool = False
    usb_blocked: bool = False
    web_filter_count: int = 0
    policy_alert: str = ""
    stream_mode: str = "off"
    last_frame_b64: str = ""
    screen_width: int = 0
    screen_height: int = 0

    def to_dict(self, include_frame: bool = False) -> dict[str, Any]:
        data = {
            "client_id": self.client_id,
            "hostname": self.hostname,
            "student_name": self.student_name,
            "group_name": self.group_name,
            "room_code": self.room_code,
            "is_protected": self.is_protected,
            "ip_address": self.ip_address,
            "mac_address": self.mac_address,
            "os_info": self.os_info,
            "seat_row": self.seat_row,
            "seat_col": self.seat_col,
            "online": self.online,
            "last_seen": self.last_seen,
            "active_window": self.active_window,
            "active_process": self.active_process,
            "cpu_percent": round(self.cpu_percent, 1),
            "ram_percent": round(self.ram_percent, 1),
            "disk_percent": round(self.disk_percent, 1),
            "disk_free_gb": round(self.disk_free_gb, 1),
            "net_down_kbps": round(self.net_down_kbps, 1),
            "net_up_kbps": round(self.net_up_kbps, 1),
            "net_total_down_mb": round(self.net_total_down_mb, 2),
            "net_total_up_mb": round(self.net_total_up_mb, 2),
            "wifi_ssid": self.wifi_ssid,
            "network_type": self.network_type,
            "top_net_processes": self.top_net_processes,
            "hand_raised": self.hand_raised,
            "is_done": self.is_done,
            "locked": self.locked,
            "internet_blocked": self.internet_blocked,
            "usb_blocked": self.usb_blocked,
            "web_filter_count": self.web_filter_count,
            "policy_alert": self.policy_alert,
            "stream_mode": self.stream_mode,
        }
        if include_frame and self.last_frame_b64:
            data["last_frame_b64"] = self.last_frame_b64
        return data


class ConnectionManager:
    def __init__(self, db: LabDatabase) -> None:
        self.db = db
        self.clients: dict[str, ClientRuntimeState] = {}
        self.agent_sockets: dict[str, WebSocket] = {}
        self.dashboard_sockets: set[WebSocket] = set()
        self.dashboard_focus: dict[WebSocket, str | None] = {}
        self.dashboard_preview_paused: dict[WebSocket, bool] = {}
        self.exam_config: dict[str, Any] = {
            "exam_mode": False,
            "auto_kill": False,
            "banned_processes": [
                "robloxplayerbeta.exe",
                "steam.exe",
                "discord.exe",
                "valorant.exe",
                "minecraft.exe",
            ],
        }
        self._demo_task: asyncio.Task | None = None
        self._demo_targets: list[str] | None = None
        self.demo_active: bool = False
        self.demo_source_client_id: str | None = None
        self.active_quiz: dict[str, Any] | None = None
        self.shared_folder_enabled: bool = True
        self.class_chat_enabled: bool = False
        self._load_persisted_clients()

    def _desired_stream_mode(self, client_id: str) -> str:
        if not self.dashboard_sockets:
            return "off"
        if client_id in self.dashboard_focus.values():
            return "focus"
        if all(self.dashboard_preview_paused.get(ws, False) for ws in self.dashboard_sockets):
            return "off"
        return "grid"

    async def send_to_agent(self, client_id: str, message: dict[str, Any]) -> bool:
        ws = self.agent_sockets.get(client_id)
        if ws is None:
            return False
        try:
            await ws.send_json(message)
            return True
        except Exception:
            return False

    async def sync_stream_modes(self) -> None:
        for cid, state in self.clients.items():
            if not state.online:
                continue
            desired = self._desired_stream_mode(cid)
            if state.stream_mode != desired:
                state.stream_mode = desired
                await self.send_to_agent(
                    cid, make_message(MessageType.SET_STREAM_MODE, {"mode": desired})
                )

    def _load_persisted_clients(self) -> None:
        for row in self.db.list_clients():
            cid = row["client_id"]
            self.clients[cid] = ClientRuntimeState(
                client_id=cid,
                hostname=row["hostname"],
                student_name=row.get("student_name") or "",
                group_name=row.get("group_name") or "",
                room_code=row.get("room_code") or "LAB-1",
                is_protected=bool(row.get("is_protected", 0)),
                ip_address=row.get("ip_address") or "",
                mac_address=row.get("mac_address") or "",
                os_info=row.get("os_info") or "",
                seat_row=row.get("seat_row", 0),
                seat_col=row.get("seat_col", 0),
                online=False,
                last_seen=row.get("last_seen") or utc_now_iso(),
            )

    def snapshot(self, include_frames: bool = False) -> list[dict[str, Any]]:
        ordered = sorted(
            self.clients.values(),
            key=lambda c: (c.seat_row, c.seat_col, c.hostname.lower()),
        )
        return [c.to_dict(include_frame=include_frames) for c in ordered]

    async def register_agent(
        self,
        websocket: WebSocket,
        hello_payload: dict[str, Any],
        peer_ip: str,
    ) -> ClientRuntimeState:
        client_id = str(hello_payload.get("client_id") or hello_payload.get("hostname") or peer_ip)
        hostname = str(hello_payload.get("hostname") or client_id)
        ip_address = str(hello_payload.get("ip_address") or peer_ip)
        mac_address = str(hello_payload.get("mac_address") or "")
        os_info = str(hello_payload.get("os_info") or "")
        seat_num_raw = hello_payload.get("seat_number")
        preferred_seat = int(seat_num_raw) if isinstance(seat_num_raw, int) and seat_num_raw > 0 else None
        room_code = str(hello_payload.get("room_code") or "LAB-1").strip() or "LAB-1"

        row = self.db.upsert_client(
            client_id=client_id,
            hostname=hostname,
            ip_address=ip_address,
            mac_address=mac_address,
            os_info=os_info,
            preferred_seat_number=preferred_seat,
            room_code=room_code,
        )

        # Remove any stale in-memory duplicate with the same MAC address
        if mac_address and mac_address not in ("00:00:00:00:00:00", ""):
            stale_ids = [
                cid
                for cid, st in list(self.clients.items())
                if cid != client_id and st.mac_address == mac_address
            ]
            for sid in stale_ids:
                self.clients.pop(sid, None)
                self.agent_sockets.pop(sid, None)
            if stale_ids:
                await self.broadcast_dashboard(
                    make_message(
                        MessageType.STATE_SNAPSHOT,
                        {
                            "clients": self.snapshot(include_frames=True),
                            "tasks": self.db.list_recent_tasks(40),
                            "messages": self.db.list_recent_messages(50),
                        },
                    )
                )

        # Close stale socket if reconnecting
        old_ws = self.agent_sockets.get(client_id)
        if old_ws is not None and old_ws is not websocket:
            try:
                await old_ws.close(code=1000, reason="Replaced by new connection")
            except Exception:
                pass

        self.agent_sockets[client_id] = websocket
        existing = self.clients.get(client_id)
        state = ClientRuntimeState(
            client_id=client_id,
            hostname=row["hostname"],
            student_name=row.get("student_name") or (existing.student_name if existing else ""),
            group_name=row.get("group_name") or (existing.group_name if existing else ""),
            room_code=row.get("room_code") or (existing.room_code if existing else room_code),
            is_protected=bool(row.get("is_protected", existing.is_protected if existing else False)),
            ip_address=row["ip_address"],
            mac_address=row["mac_address"],
            os_info=row["os_info"],
            seat_row=row["seat_row"],
            seat_col=row["seat_col"],
            online=True,
            last_seen=utc_now_iso(),
            wifi_ssid=str(hello_payload.get("wifi_ssid") or ""),
            network_type=str(hello_payload.get("network_type") or ""),
        )
        self.clients[client_id] = state
        state.stream_mode = self._desired_stream_mode(client_id)
        await self.broadcast_dashboard(make_message(MessageType.CLIENT_UPDATED, state.to_dict()))
        return state

    async def handle_screen_frame(self, client_id: str, payload: dict[str, Any]) -> None:
        state = self.clients.get(client_id)
        if state is None:
            return
        image_b64 = str(payload.get("image_b64") or "")
        if not image_b64:
            return
        state.last_frame_b64 = image_b64
        state.screen_width = int(payload.get("width") or 0)
        state.screen_height = int(payload.get("height") or 0)
        # If broadcasting a specific student's screen to the rest of the class
        if self.demo_active and self.demo_source_client_id == client_id:
            targets = [c for c in self.resolve_target_clients(None) if c.client_id != client_id]
            demo_msg = make_message(MessageType.DEMO_FRAME, {"image_b64": image_b64})
            await asyncio.gather(*(self.send_to_agent(t.client_id, demo_msg) for t in targets))
        await self.broadcast_dashboard(
            make_message(
                MessageType.SCREEN_FRAME,
                {
                    "client_id": client_id,
                    "mode": str(payload.get("mode") or state.stream_mode),
                    "image_b64": image_b64,
                    "width": state.screen_width,
                    "height": state.screen_height,
                },
            )
        )

    async def set_dashboard_focus(self, websocket: WebSocket, client_id: str | None) -> None:
        self.dashboard_focus[websocket] = client_id
        await self.sync_stream_modes()

    async def set_dashboard_preview_paused(self, websocket: WebSocket, paused: bool) -> None:
        self.dashboard_preview_paused[websocket] = bool(paused)
        await self.sync_stream_modes()

    async def forward_remote_input(self, client_id: str, input_payload: dict[str, Any]) -> bool:
        return await self.send_to_agent(
            client_id, make_message(MessageType.REMOTE_INPUT, input_payload)
        )

    def resolve_target_clients(
        self, client_ids: list[str] | None, skip_protected: bool = False
    ) -> list[ClientRuntimeState]:
        is_single_explicit = bool(client_ids and len(client_ids) == 1)
        if not client_ids:
            targets = [c for c in self.clients.values() if c.online]
        else:
            targets = [
                self.clients[cid]
                for cid in client_ids
                if cid in self.clients and self.clients[cid].online
            ]
        if skip_protected and not is_single_explicit:
            targets = [c for c in targets if not c.is_protected]
        return targets

    async def dispatch_task(
        self,
        client_ids: list[str] | None,
        msg_type: MessageType,
        title: str,
        payload: dict[str, Any],
        skip_protected: bool = False,
    ) -> list[dict[str, Any]]:
        targets = self.resolve_target_clients(client_ids, skip_protected=skip_protected)
        created_tasks: list[dict[str, Any]] = []
        for target in targets:
            task_id = uuid.uuid4().hex[:12]
            task_row = self.db.create_task(
                task_id=task_id,
                client_id=target.client_id,
                hostname=target.hostname,
                task_type=msg_type.value,
                title=title,
                status="queued",
                message="Gönderildi",
            )
            created_tasks.append(task_row)
            await self.broadcast_dashboard(make_message(MessageType.TASK_STATUS, task_row))

            msg_payload = {"task_id": task_id, **payload}
            ok = await self.send_to_agent(target.client_id, make_message(msg_type, msg_payload))
            if not ok:
                failed = self.db.update_task(task_id, "error", "Bilgisayara ulaşılamadı")
                if failed:
                    await self.broadcast_dashboard(make_message(MessageType.TASK_STATUS, failed))
        return created_tasks

    async def handle_task_status(self, client_id: str, payload: dict[str, Any]) -> None:
        task_id = str(payload.get("task_id") or "")
        status = str(payload.get("status") or "running")
        message = str(payload.get("message") or "")
        if not task_id:
            return
        updated = self.db.update_task(task_id, status, message)
        if updated:
            await self.broadcast_dashboard(make_message(MessageType.TASK_STATUS, updated))

    async def handle_student_message(self, client_id: str, text: str) -> None:
        if not text.strip():
            return
        state = self.clients.get(client_id)
        hostname = state.hostname if state else client_id
        row = self.db.add_message(client_id, hostname, "student", text.strip())
        await self.broadcast_dashboard(make_message(MessageType.STUDENT_MESSAGE, row))

    async def handle_raise_hand(self, client_id: str) -> None:
        state = self.clients.get(client_id)
        if state is None:
            return
        state.hand_raised = True
        row = self.db.add_message(client_id, state.hostname, "student", "✋ El kaldırdı (Yardım istiyor)")
        await self.broadcast_dashboard(make_message(MessageType.CLIENT_UPDATED, state.to_dict()))
        await self.broadcast_dashboard(make_message(MessageType.STUDENT_MESSAGE, row))

    async def clear_hand(self, client_id: str) -> bool:
        state = self.clients.get(client_id)
        if state is None:
            return False
        state.hand_raised = False
        await self.broadcast_dashboard(make_message(MessageType.CLIENT_UPDATED, state.to_dict()))
        return True

    async def send_teacher_message(self, client_ids: list[str] | None, text: str) -> int:
        targets = self.resolve_target_clients(client_ids)
        clean = text.strip()
        if not clean:
            return 0
        for target in targets:
            await self.send_to_agent(
                target.client_id, make_message(MessageType.TEACHER_MESSAGE, {"text": clean})
            )
            if len(targets) == 1:
                target.hand_raised = False
                await self.broadcast_dashboard(make_message(MessageType.CLIENT_UPDATED, target.to_dict()))
        target_label = targets[0].hostname if len(targets) == 1 else f"Tüm Sınıf ({len(targets)} PC)"
        target_cid = targets[0].client_id if len(targets) == 1 else "ALL"
        row = self.db.add_message(target_cid, target_label, "teacher", clean)
        await self.broadcast_dashboard(make_message(MessageType.TEACHER_MESSAGE, row))
        return len(targets)

    def send_wake_on_lan(self, client_ids: list[str] | None) -> int:
        if client_ids:
            targets = [self.clients[cid] for cid in client_ids if cid in self.clients]
        else:
            targets = list(self.clients.values())

        sent = 0
        for target in targets:
            mac_clean = target.mac_address.replace(":", "").replace("-", "").strip()
            if len(mac_clean) != 12:
                continue
            try:
                magic = bytes.fromhex("FF" * 6 + mac_clean * 16)
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                    sock.sendto(magic, ("255.255.255.255", 9))
                sent += 1
            except Exception:
                continue
        return sent

    async def handle_attendance_reply(self, client_id: str, payload: dict[str, Any]) -> None:
        state = self.clients.get(client_id)
        if state is None:
            return
        session_name = str(payload.get("session_name") or "Ders Yoklaması")
        student_name = str(payload.get("student_name") or "").strip()
        class_name = str(payload.get("class_name") or "").strip()
        if not student_name:
            return
        row = self.db.add_attendance(session_name, client_id, state.hostname, student_name, class_name)
        display_name = f"{class_name} - {student_name}" if class_name else student_name
        await self.update_student_name(client_id, display_name)
        await self.broadcast_dashboard(make_message(MessageType.ATTENDANCE_REPLY, row))

    async def _demo_broadcast_loop(self) -> None:
        from student_agent.screen import capture_screen_frame

        try:
            while self.demo_active:
                frame = await asyncio.to_thread(capture_screen_frame, "demo")
                if frame and frame.get("image_b64"):
                    targets = self.resolve_target_clients(self._demo_targets)
                    msg = make_message(MessageType.DEMO_FRAME, {"image_b64": frame["image_b64"]})
                    await asyncio.gather(*(self.send_to_agent(t.client_id, msg) for t in targets))
                await asyncio.sleep(0.3)
        except asyncio.CancelledError:
            pass

    async def start_demo(self, client_ids: list[str] | None, source_client_id: str | None = None) -> int:
        await self.stop_demo()
        self._demo_targets = client_ids
        self.demo_active = True
        self.demo_source_client_id = source_client_id
        if source_client_id:
            # Switch source student PC to Full HD demo stream so class sees crisp screen
            await self.send_to_agent(
                source_client_id, make_message(MessageType.SET_STREAM_MODE, {"mode": "demo"})
            )
            return len([c for c in self.resolve_target_clients(None) if c.client_id != source_client_id])
        self._demo_task = asyncio.create_task(self._demo_broadcast_loop())
        return len(self.resolve_target_clients(client_ids))

    async def stop_demo(self) -> None:
        self.demo_active = False
        prev_source = self.demo_source_client_id
        self.demo_source_client_id = None
        if self._demo_task is not None:
            self._demo_task.cancel()
            try:
                await self._demo_task
            except Exception:
                pass
            self._demo_task = None
        targets = self.resolve_target_clients(self._demo_targets)
        msg = make_message(MessageType.DEMO_STOP, {})
        await asyncio.gather(*(self.send_to_agent(t.client_id, msg) for t in targets))
        self._demo_targets = None
        if prev_source:
            await self.sync_stream_modes()

    async def delete_message(self, message_id: int) -> bool:
        ok = self.db.delete_message(message_id)
        if ok:
            await self.broadcast_dashboard(
                make_message(MessageType.MESSAGES_UPDATED, {"messages": self.db.list_recent_messages(50)})
            )
        return ok

    async def clear_messages(self) -> int:
        count = self.db.clear_messages()
        await self.broadcast_dashboard(
            make_message(MessageType.MESSAGES_UPDATED, {"messages": []})
        )
        return count

    async def delete_client(self, client_id: str) -> bool:
        ws = self.agent_sockets.pop(client_id, None)
        if ws is not None:
            try:
                await ws.close(code=1000, reason="Removed by teacher")
            except Exception:
                pass
        self.clients.pop(client_id, None)
        ok = self.db.delete_client(client_id)
        await self.broadcast_dashboard(
            make_message(
                MessageType.STATE_SNAPSHOT,
                {
                    "clients": self.snapshot(include_frames=True),
                    "tasks": self.db.list_recent_tasks(40),
                    "messages": self.db.list_recent_messages(50),
                },
            )
        )
        return ok

    async def start_quiz(
        self,
        client_ids: list[str] | None,
        question: str,
        options: list[str],
        quiz_type: str = "choice",
        image_b64: str = "",
    ) -> dict[str, Any]:
        quiz_id = uuid.uuid4().hex[:10]
        clean_type = "open" if quiz_type == "open" else "choice"
        self.active_quiz = {
            "quiz_id": quiz_id,
            "quiz_type": clean_type,
            "question": question.strip(),
            "options": [o.strip() for o in options if o.strip()] if clean_type == "choice" else [],
            "has_image": bool(image_b64),
            "answers": {},
            "active": True,
        }
        targets = self.resolve_target_clients(client_ids)
        msg = make_message(
            MessageType.QUIZ_START,
            {
                "quiz_id": quiz_id,
                "quiz_type": clean_type,
                "question": self.active_quiz["question"],
                "options": self.active_quiz["options"],
                "image_b64": image_b64,
            },
        )
        await asyncio.gather(*(self.send_to_agent(t.client_id, msg) for t in targets))
        await self.broadcast_dashboard(make_message(MessageType.QUIZ_UPDATED, self.active_quiz))
        return self.active_quiz

    async def stop_quiz(self) -> None:
        if self.active_quiz:
            self.active_quiz["active"] = False
        targets = self.resolve_target_clients(None)
        msg = make_message(MessageType.QUIZ_STOP, {})
        await asyncio.gather(*(self.send_to_agent(t.client_id, msg) for t in targets))
        await self.broadcast_dashboard(
            make_message(MessageType.QUIZ_UPDATED, self.active_quiz or {"active": False})
        )

    async def handle_quiz_answer(self, client_id: str, payload: dict[str, Any]) -> None:
        if not self.active_quiz or not self.active_quiz.get("active"):
            return
        if payload.get("quiz_id") != self.active_quiz["quiz_id"]:
            return
        state = self.clients.get(client_id)
        self.active_quiz["answers"][client_id] = {
            "hostname": state.hostname if state else client_id,
            "student_name": state.student_name if state else "",
            "option_index": int(payload.get("option_index", 0)),
            "option_text": str(payload.get("option_text") or ""),
        }
        await self.broadcast_dashboard(make_message(MessageType.QUIZ_UPDATED, self.active_quiz))

    async def update_group_name(self, client_id: str, group_name: str) -> bool:
        ok = self.db.update_group_name(client_id, group_name)
        if ok and client_id in self.clients:
            self.clients[client_id].group_name = group_name.strip()
            await self.broadcast_dashboard(
                make_message(MessageType.CLIENT_UPDATED, self.clients[client_id].to_dict())
            )
        return ok

    async def update_room_code(self, client_id: str, room_code: str) -> bool:
        clean = room_code.strip() or "LAB-1"
        ok = self.db.update_room_code(client_id, clean)
        if ok and client_id in self.clients:
            self.clients[client_id].room_code = clean
            await self.broadcast_dashboard(
                make_message(MessageType.CLIENT_UPDATED, self.clients[client_id].to_dict())
            )
        return ok

    async def update_protected(self, client_id: str, is_protected: bool) -> bool:
        ok = self.db.update_protected(client_id, is_protected)
        if ok and client_id in self.clients:
            self.clients[client_id].is_protected = is_protected
            await self.broadcast_dashboard(
                make_message(MessageType.CLIENT_UPDATED, self.clients[client_id].to_dict())
            )
        return ok

    async def handle_student_done(self, client_id: str, done: bool) -> None:
        state = self.clients.get(client_id)
        if state is None:
            return
        state.is_done = done
        await self.broadcast_dashboard(make_message(MessageType.CLIENT_UPDATED, state.to_dict()))

    async def reset_all_done(self) -> None:
        for state in self.clients.values():
            state.is_done = False
            if state.online:
                await self.send_to_agent(
                    state.client_id, make_message(MessageType.STUDENT_DONE, {"done": False})
                )
        await self.broadcast_dashboard(
            make_message(
                MessageType.STATE_SNAPSHOT,
                {
                    "clients": self.snapshot(include_frames=True),
                    "tasks": self.db.list_recent_tasks(40),
                    "messages": self.db.list_recent_messages(50),
                },
            )
        )

    async def set_shared_folder_enabled(self, enabled: bool) -> None:
        self.shared_folder_enabled = enabled
        msg = make_message(MessageType.SHARED_FOLDER_STATE, {"enabled": enabled})
        await asyncio.gather(*(self.send_to_agent(c.client_id, msg) for c in self.resolve_target_clients(None)))

    async def set_class_chat_enabled(self, enabled: bool) -> None:
        self.class_chat_enabled = enabled
        msgs = self.db.list_class_chat(80)
        msg = make_message(MessageType.CLASS_CHAT_STATE, {"enabled": enabled, "messages": msgs})
        await asyncio.gather(*(self.send_to_agent(c.client_id, msg) for c in self.resolve_target_clients(None)))
        await self.broadcast_dashboard(
            make_message(MessageType.CLASS_CHAT_UPDATED, {"enabled": enabled, "messages": msgs})
        )

    async def handle_class_chat_send(self, client_id: str, text: str, is_teacher: bool = False) -> dict[str, Any] | None:
        if not text.strip():
            return None
        if not is_teacher and not self.class_chat_enabled:
            return None
        if is_teacher:
            sender_name = "Öğretmen"
        else:
            st = self.clients.get(client_id)
            sender_name = (
                f"{st.hostname} ({st.student_name})" if (st and st.student_name) else (st.hostname if st else client_id)
            )
        row = self.db.add_class_chat(client_id, sender_name, text)
        agent_msg = make_message(MessageType.CLASS_CHAT_MESSAGE, row)
        await asyncio.gather(*(self.send_to_agent(c.client_id, agent_msg) for c in self.resolve_target_clients(None)))
        await self.broadcast_dashboard(
            make_message(
                MessageType.CLASS_CHAT_UPDATED,
                {"enabled": self.class_chat_enabled, "messages": self.db.list_class_chat(80)},
            )
        )
        return row

    async def start_timer(
        self, client_ids: list[str] | None, seconds: int, label: str, auto_lock: bool
    ) -> int:
        targets = self.resolve_target_clients(client_ids)
        msg = make_message(
            MessageType.TIMER_START,
            {"seconds": max(5, seconds), "label": label or "Süre", "auto_lock": auto_lock},
        )
        await asyncio.gather(*(self.send_to_agent(t.client_id, msg) for t in targets))
        return len(targets)

    async def stop_timer(self, client_ids: list[str] | None) -> int:
        targets = self.resolve_target_clients(client_ids)
        msg = make_message(MessageType.TIMER_STOP, {})
        await asyncio.gather(*(self.send_to_agent(t.client_id, msg) for t in targets))
        return len(targets)

    async def push_snippet(self, client_ids: list[str] | None, title: str, content: str) -> int:
        targets = self.resolve_target_clients(client_ids)
        msg = make_message(MessageType.PUSH_SNIPPET, {"title": title or "Kod / Metin", "content": content})
        await asyncio.gather(*(self.send_to_agent(t.client_id, msg) for t in targets))
        return len(targets)

    async def handle_telemetry(self, client_id: str, payload: dict[str, Any]) -> None:
        state = self.clients.get(client_id)
        if state is None:
            return

        state.online = True
        state.last_seen = utc_now_iso()
        state.active_window = str(payload.get("active_window") or "")
        state.active_process = str(payload.get("active_process") or "")
        state.cpu_percent = float(payload.get("cpu_percent") or 0.0)
        state.ram_percent = float(payload.get("ram_percent") or 0.0)
        if "disk_percent" in payload:
            state.disk_percent = float(payload.get("disk_percent") or 0.0)
        if "disk_free_gb" in payload:
            state.disk_free_gb = float(payload.get("disk_free_gb") or 0.0)
        state.net_down_kbps = float(payload.get("net_down_kbps") or 0.0)
        state.net_up_kbps = float(payload.get("net_up_kbps") or 0.0)
        state.net_total_down_mb = float(payload.get("net_total_down_mb") or 0.0)
        state.net_total_up_mb = float(payload.get("net_total_up_mb") or 0.0)
        if "wifi_ssid" in payload:
            state.wifi_ssid = str(payload.get("wifi_ssid") or "")
        if "network_type" in payload:
            state.network_type = str(payload.get("network_type") or "")
        if isinstance(payload.get("top_net_processes"), list):
            state.top_net_processes = payload["top_net_processes"][:5]

        # Check banned applications policy
        banned_set = {b.strip().lower() for b in self.exam_config.get("banned_processes", []) if b.strip()}
        detected = ""
        if state.active_process and state.active_process.lower() in banned_set:
            detected = state.active_process
        else:
            for p in state.top_net_processes:
                pname = str(p.get("name") or "").lower()
                if pname in banned_set:
                    detected = str(p.get("name") or "")
                    break

        state.policy_alert = f"Yasaklı uygulama: {detected}" if detected else ""
        if detected and self.exam_config.get("exam_mode") and self.exam_config.get("auto_kill"):
            await self.send_to_agent(
                client_id,
                make_message(
                    MessageType.KILL_PROCESS,
                    {"task_id": "", "pid": None, "process_name": detected},
                ),
            )

        await self.broadcast_dashboard(make_message(MessageType.CLIENT_UPDATED, state.to_dict()))

    async def disconnect_agent(self, client_id: str, websocket: WebSocket) -> None:
        if self.agent_sockets.get(client_id) is websocket:
            self.agent_sockets.pop(client_id, None)
            state = self.clients.get(client_id)
            if state is not None:
                state.online = False
                state.net_down_kbps = 0.0
                state.net_up_kbps = 0.0
                state.last_seen = utc_now_iso()
                await self.broadcast_dashboard(
                    make_message(MessageType.CLIENT_OFFLINE, state.to_dict())
                )

    async def update_seat(self, client_id: str, seat_row: int, seat_col: int) -> bool:
        ok = self.db.update_seat(client_id, seat_row, seat_col)
        if ok and client_id in self.clients:
            self.clients[client_id].seat_row = seat_row
            self.clients[client_id].seat_col = seat_col
            await self.broadcast_dashboard(
                make_message(MessageType.CLIENT_UPDATED, self.clients[client_id].to_dict())
            )
        return ok

    async def update_student_name(self, client_id: str, student_name: str) -> bool:
        ok = self.db.update_student_name(client_id, student_name)
        if ok and client_id in self.clients:
            self.clients[client_id].student_name = student_name.strip()
            await self.broadcast_dashboard(
                make_message(MessageType.CLIENT_UPDATED, self.clients[client_id].to_dict())
            )
        return ok

    async def register_dashboard(self, websocket: WebSocket) -> None:
        self.dashboard_sockets.add(websocket)
        self.dashboard_focus[websocket] = None
        self.dashboard_preview_paused[websocket] = False
        await websocket.send_json(
            make_message(
                MessageType.STATE_SNAPSHOT,
                {
                    "clients": self.snapshot(include_frames=True),
                    "tasks": self.db.list_recent_tasks(40),
                    "messages": self.db.list_recent_messages(50),
                },
            )
        )
        await self.sync_stream_modes()

    async def unregister_dashboard(self, websocket: WebSocket) -> None:
        self.dashboard_sockets.discard(websocket)
        self.dashboard_focus.pop(websocket, None)
        self.dashboard_preview_paused.pop(websocket, None)
        await self.sync_stream_modes()

    async def broadcast_dashboard(self, message: dict[str, Any]) -> None:
        if not self.dashboard_sockets:
            return
        dead: list[WebSocket] = []

        async def _send(ws: WebSocket) -> None:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)

        await asyncio.gather(*(_send(ws) for ws in list(self.dashboard_sockets)))
        for ws in dead:
            self.dashboard_sockets.discard(ws)
