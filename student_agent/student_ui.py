"""Student-side lightweight tkinter UI: Lock Screen Overlay + Raise Hand & Teacher Chat."""

from __future__ import annotations

import base64
import io
import os
import queue
import threading
from typing import Callable


class StudentUI:
    def __init__(
        self,
        on_send_message: Callable[[str], None],
        on_raise_hand: Callable[[], None],
        on_attendance_reply: Callable[[str, str, str], None] | None = None,
        on_send_file: Callable[[str], None] | None = None,
        on_quiz_answer: Callable[[str, int, str], None] | None = None,
        on_toggle_done: Callable[[bool], None] | None = None,
        on_send_class_chat: Callable[[str], None] | None = None,
        on_list_shared: Callable[[], dict] | None = None,
        on_upload_shared: Callable[[str], str] | None = None,
        on_download_shared: Callable[[str], str] | None = None,
    ) -> None:
        self.on_send_message = on_send_message
        self.on_raise_hand = on_raise_hand
        self.on_attendance_reply = on_attendance_reply
        self.on_send_file = on_send_file
        self.on_quiz_answer = on_quiz_answer
        self.on_toggle_done = on_toggle_done
        self.on_send_class_chat = on_send_class_chat
        self.on_list_shared = on_list_shared
        self.on_upload_shared = on_upload_shared
        self.on_download_shared = on_download_shared
        self.headless = os.environ.get("LAB_HEADLESS", "0") == "1"
        self._cmd_queue: queue.Queue[tuple[str, dict]] = queue.Queue()
        self._thread: threading.Thread | None = None
        self.is_locked = False
        self.demo_active = False
        self.is_done = False
        self.class_chat_enabled = False
        self.shared_folder_enabled = False
        self.unlock_password = "ogretmen123"

    def start(self) -> None:
        if self.headless or self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run_tk, daemon=True, name="StudentUI")
        self._thread.start()

    def set_lock(self, locked: bool, message: str = "Öğretmen ekranı kilitledi. Lütfen tahtaya bakın.") -> None:
        self.is_locked = locked
        if not self.headless:
            self._cmd_queue.put(("lock", {"locked": locked, "message": message}))

    def show_teacher_message(self, text: str) -> None:
        if not self.headless:
            self._cmd_queue.put(("teacher_message", {"text": text}))

    def request_attendance(self, session_name: str) -> None:
        if not self.headless:
            self._cmd_queue.put(("attendance", {"session_name": session_name}))

    def show_demo_frame(self, image_b64: str) -> None:
        self.demo_active = True
        if not self.headless:
            self._cmd_queue.put(("demo_frame", {"image_b64": image_b64}))

    def stop_demo(self) -> None:
        self.demo_active = False
        if not self.headless:
            self._cmd_queue.put(("demo_stop", {}))

    def show_quiz(
        self,
        quiz_id: str,
        question: str,
        options: list[str],
        quiz_type: str = "choice",
        image_b64: str = "",
    ) -> None:
        if not self.headless:
            self._cmd_queue.put(
                (
                    "quiz_start",
                    {
                        "quiz_id": quiz_id,
                        "question": question,
                        "options": options,
                        "quiz_type": quiz_type,
                        "image_b64": image_b64,
                    },
                )
            )

    def stop_quiz(self) -> None:
        if not self.headless:
            self._cmd_queue.put(("quiz_stop", {}))

    def set_done_state(self, done: bool) -> None:
        self.is_done = done
        if not self.headless:
            self._cmd_queue.put(("done_state", {"done": done}))

    def set_shared_folder_enabled(self, enabled: bool) -> None:
        self.shared_folder_enabled = enabled

    def set_class_chat_state(self, enabled: bool, messages: list[dict] | None = None) -> None:
        self.class_chat_enabled = enabled
        if not self.headless:
            self._cmd_queue.put(("class_chat_state", {"enabled": enabled, "messages": messages or []}))

    def add_class_chat_message(self, msg: dict) -> None:
        if not self.headless:
            self._cmd_queue.put(("class_chat_msg", {"msg": msg}))

    def start_timer(self, seconds: int, label: str, auto_lock: bool = False) -> None:
        if not self.headless:
            self._cmd_queue.put(("timer_start", {"seconds": seconds, "label": label, "auto_lock": auto_lock}))

    def stop_timer(self) -> None:
        if not self.headless:
            self._cmd_queue.put(("timer_stop", {}))

    def show_snippet(self, title: str, content: str) -> None:
        if not self.headless:
            self._cmd_queue.put(("snippet", {"title": title, "content": content}))

    def _run_tk(self) -> None:
        try:
            import tkinter as tk
            from tkinter import scrolledtext
        except Exception:
            return

        root = tk.Tk()
        root.title("DrAvanLabManager Öğrenci")
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.configure(bg="#0f172a")

        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
        pill_w, pill_h = 285, 36
        root.geometry(f"{pill_w}x{pill_h}+{sw - pill_w - 16}+{sh - pill_h - 60}")

        chat_win: tk.Toplevel | None = None
        chat_log: scrolledtext.ScrolledText | None = None
        lock_win: tk.Toplevel | None = None
        att_win: tk.Toplevel | None = None
        demo_win: tk.Toplevel | None = None
        demo_label: tk.Label | None = None
        quiz_win: tk.Toplevel | None = None
        class_chat_win: tk.Toplevel | None = None
        class_chat_log: scrolledtext.ScrolledText | None = None
        timer_win: tk.Toplevel | None = None
        timer_lbl: tk.Label | None = None
        timer_state = {"remaining": 0, "label": "", "auto_lock": False, "active": False}
        demo_photo_ref = {"img": None}
        messages_history: list[str] = []
        class_chat_history: list[str] = []

        def open_chat() -> None:
            nonlocal chat_win, chat_log
            if chat_win is not None and chat_win.winfo_exists():
                chat_win.deiconify()
                chat_win.lift()
                return

            chat_win = tk.Toplevel(root)
            chat_win.title("Öğretmen ile Mesajlaş")
            chat_win.geometry("360x340")
            chat_win.configure(bg="#0f172a")
            chat_win.attributes("-topmost", True)

            chat_log = scrolledtext.ScrolledText(
                chat_win,
                state="disabled",
                bg="#1e293b",
                fg="#f1f5f9",
                font=("Segoe UI", 10),
                wrap="word",
                height=12,
            )
            chat_log.pack(fill="both", expand=True, padx=10, pady=(10, 6))

            def _refresh_log() -> None:
                if chat_log is None or not chat_log.winfo_exists():
                    return
                chat_log.configure(state="normal")
                chat_log.delete("1.0", "end")
                for line in messages_history:
                    chat_log.insert("end", line + "\n")
                chat_log.see("end")
                chat_log.configure(state="disabled")

            _refresh_log()

            entry_frame = tk.Frame(chat_win, bg="#0f172a")
            entry_frame.pack(fill="x", padx=10, pady=(0, 8))

            entry = tk.Entry(
                entry_frame, bg="#1e293b", fg="#f1f5f9", insertbackground="#f1f5f9", font=("Segoe UI", 10)
            )
            entry.pack(side="left", fill="x", expand=True, padx=(0, 6))

            def send_now(_event=None) -> None:
                txt = entry.get().strip()
                if not txt:
                    return
                entry.delete(0, "end")
                messages_history.append(f"Ben: {txt}")
                _refresh_log()
                self.on_send_message(txt)

            entry.bind("<Return>", send_now)

            tk.Button(
                entry_frame,
                text="Gönder",
                command=send_now,
                bg="#38bdf8",
                fg="#0f172a",
                font=("Segoe UI", 9, "bold"),
                relief="flat",
                padx=10,
            ).pack(side="right")

            btn_row = tk.Frame(chat_win, bg="#0f172a")
            btn_row.pack(fill="x", padx=10, pady=(0, 10))

            def raise_hand_now() -> None:
                messages_history.append("✋ Öğretmene el kaldırma bildirimi gönderildi.")
                _refresh_log()
                self.on_raise_hand()

            def pick_and_send_file() -> None:
                from tkinter import filedialog

                fpath = filedialog.askopenfilename(
                    parent=chat_win,
                    title="Öğretmene Gönderilecek Dosyayı Seçin",
                )
                if not fpath:
                    return
                fname = os.path.basename(fpath)
                messages_history.append(f"📎 Dosya gönderiliyor: {fname}...")
                _refresh_log()
                if self.on_send_file:
                    self.on_send_file(fpath)

            tk.Button(
                btn_row,
                text="✋ El Kaldır",
                command=raise_hand_now,
                bg="#f59e0b",
                fg="#0f172a",
                font=("Segoe UI", 9, "bold"),
                relief="flat",
                pady=5,
            ).pack(side="left", fill="x", expand=True, padx=(0, 4))

            tk.Button(
                btn_row,
                text="📎 Dosya Gönder",
                command=pick_and_send_file,
                bg="#22c55e",
                fg="#052e16",
                font=("Segoe UI", 9, "bold"),
                relief="flat",
                pady=5,
            ).pack(side="right", fill="x", expand=True, padx=(4, 0))

            v3_row = tk.Frame(chat_win, bg="#0f172a")
            v3_row.pack(fill="x", padx=10, pady=(0, 10))

            tk.Button(
                v3_row,
                text="📂 Ortak Klasör",
                command=open_shared_folder_win,
                bg="#1e293b",
                fg="#38bdf8",
                font=("Segoe UI", 9, "bold"),
                relief="solid",
                bd=1,
                pady=4,
            ).pack(side="left", fill="x", expand=True, padx=(0, 4))

            tk.Button(
                v3_row,
                text="💬 Sınıf Sohbeti",
                command=open_class_chat_win,
                bg="#1e293b",
                fg="#a78bfa",
                font=("Segoe UI", 9, "bold"),
                relief="solid",
                bd=1,
                pady=4,
            ).pack(side="right", fill="x", expand=True, padx=(4, 0))

        def apply_lock(locked: bool, message: str) -> None:
            nonlocal lock_win
            if locked:
                if lock_win is None or not lock_win.winfo_exists():
                    lock_win = tk.Toplevel(root)
                    lock_win.attributes("-fullscreen", True)
                    lock_win.attributes("-topmost", True)
                    lock_win.configure(bg="#020617")
                    lock_win.protocol("WM_DELETE_WINDOW", lambda: None)

                    def _emergency_unlock(_event=None) -> None:
                        from tkinter import simpledialog

                        pw = simpledialog.askstring(
                            "DrAvanLabManager — Acil Kilit Açma",
                            "Öğretmen şifresini girin:",
                            show="*",
                            parent=lock_win,
                        )
                        if pw is not None and pw.strip() == self.unlock_password:
                            self.is_locked = False
                            apply_lock(False, "")

                    lock_win.bind("<Control-Alt-Shift-U>", _emergency_unlock)
                    lock_win.bind("<Control-Alt-Shift-u>", _emergency_unlock)

                    lbl = tk.Label(
                        lock_win,
                        text=f"🔒\n\n{message}",
                        fg="#f8fafc",
                        bg="#020617",
                        font=("Segoe UI", 28, "bold"),
                        justify="center",
                        wraplength=max(600, sw - 160),
                    )
                    lbl.pack(expand=True)
                    tk.Label(
                        lock_win,
                        text="DrAvanLabManager • Acil öğretmen çıkışı: Ctrl+Alt+Shift+U",
                        fg="#475569",
                        bg="#020617",
                        font=("Segoe UI", 9),
                    ).pack(side="bottom", pady=14)
                else:
                    for w in lock_win.winfo_children():
                        if isinstance(w, tk.Label) and "🔒" in str(w.cget("text")):
                            w.config(text=f"🔒\n\n{message}")
                lock_win.lift()
                lock_win.focus_force()
            else:
                if lock_win is not None and lock_win.winfo_exists():
                    lock_win.destroy()
                    lock_win = None

        def open_shared_folder_win() -> None:
            from tkinter import filedialog, messagebox

            swin = tk.Toplevel(root)
            swin.title("DrAvanLabManager — Ortak Sınıf Klasörü")
            swin.geometry("440x360")
            swin.configure(bg="#0f172a")
            swin.attributes("-topmost", True)

            status_lbl = tk.Label(swin, text="Yükleniyor...", fg="#94a3b8", bg="#0f172a", font=("Segoe UI", 9))
            status_lbl.pack(pady=(8, 4))

            lb = tk.Listbox(swin, bg="#1e293b", fg="#f1f5f9", font=("Segoe UI", 10), selectbackground="#38bdf8", selectforeground="#0f172a")
            lb.pack(fill="both", expand=True, padx=12, pady=6)

            def _refresh() -> None:
                lb.delete(0, "end")
                if not self.on_list_shared:
                    return
                try:
                    data = self.on_list_shared()
                    if not data.get("enabled"):
                        status_lbl.config(text="Ortak Klasör şu an öğretmen tarafından KAPALI.", fg="#fca5a5")
                        return
                    files = data.get("files") or []
                    status_lbl.config(text=f"Ortak Klasör AÇIK ({len(files)} dosya)", fg="#4ade80")
                    for f in files:
                        lb.insert("end", f["filename"])
                except Exception as exc:
                    status_lbl.config(text=f"Hata: {exc}", fg="#fca5a5")

            def _upload() -> None:
                if not self.on_upload_shared:
                    return
                fpath = filedialog.askopenfilename(parent=swin, title="Ortak Klasöre Yüklenecek Dosya")
                if not fpath:
                    return
                try:
                    self.on_upload_shared(fpath)
                    _refresh()
                except Exception as exc:
                    messagebox.showerror("Yükleme Hatası", str(exc), parent=swin)

            def _download() -> None:
                if not self.on_download_shared:
                    return
                sel = lb.curselection()
                if not sel:
                    return
                fname = lb.get(sel[0])
                try:
                    dest = self.on_download_shared(fname)
                    messagebox.showinfo("İndirildi", f"Kaydedildi:\n{dest}", parent=swin)
                except Exception as exc:
                    messagebox.showerror("İndirme Hatası", str(exc), parent=swin)

            brow = tk.Frame(swin, bg="#0f172a")
            brow.pack(fill="x", padx=12, pady=(4, 12))
            tk.Button(brow, text="📤 Dosya Yükle", command=_upload, bg="#22c55e", fg="#052e16", font=("Segoe UI", 9, "bold"), relief="flat", pady=5).pack(side="left", fill="x", expand=True, padx=(0, 4))
            tk.Button(brow, text="📥 Seçileni İndir", command=_download, bg="#38bdf8", fg="#0f172a", font=("Segoe UI", 9, "bold"), relief="flat", pady=5).pack(side="left", fill="x", expand=True, padx=4)
            tk.Button(brow, text="↻ Yenile", command=_refresh, bg="#334155", fg="#f1f5f9", font=("Segoe UI", 9), relief="flat", pady=5).pack(side="right", padx=(4, 0))
            _refresh()

        def _refresh_class_chat_log() -> None:
            if class_chat_log is None or not class_chat_log.winfo_exists():
                return
            class_chat_log.configure(state="normal")
            class_chat_log.delete("1.0", "end")
            for line in class_chat_history:
                class_chat_log.insert("end", line + "\n")
            class_chat_log.see("end")
            class_chat_log.configure(state="disabled")

        def open_class_chat_win() -> None:
            nonlocal class_chat_win, class_chat_log
            from tkinter import messagebox

            if not self.class_chat_enabled:
                messagebox.showinfo("Sınıf Sohbeti Kapalı", "Sınıf sohbeti şu an öğretmen tarafından kapalı.", parent=root)
                return
            if class_chat_win is not None and class_chat_win.winfo_exists():
                class_chat_win.deiconify()
                class_chat_win.lift()
                return
            class_chat_win = tk.Toplevel(root)
            class_chat_win.title("DrAvanLabManager — Sınıf Sohbeti")
            class_chat_win.geometry("400x340")
            class_chat_win.configure(bg="#0f172a")
            class_chat_win.attributes("-topmost", True)

            class_chat_log = scrolledtext.ScrolledText(
                class_chat_win, state="disabled", bg="#1e293b", fg="#f1f5f9", font=("Segoe UI", 10), wrap="word"
            )
            class_chat_log.pack(fill="both", expand=True, padx=10, pady=(10, 6))
            _refresh_class_chat_log()

            ef = tk.Frame(class_chat_win, bg="#0f172a")
            ef.pack(fill="x", padx=10, pady=(0, 10))
            ent = tk.Entry(ef, bg="#1e293b", fg="#f1f5f9", insertbackground="#f1f5f9", font=("Segoe UI", 10))
            ent.pack(side="left", fill="x", expand=True, padx=(0, 6))

            def _send_cc(_e=None) -> None:
                if not self.class_chat_enabled:
                    return
                txt = ent.get().strip()
                if not txt:
                    return
                ent.delete(0, "end")
                if self.on_send_class_chat:
                    self.on_send_class_chat(txt)

            ent.bind("<Return>", _send_cc)
            tk.Button(ef, text="Gönder", command=_send_cc, bg="#a78bfa", fg="#0f172a", font=("Segoe UI", 9, "bold"), relief="flat", padx=10).pack(side="right")

        def show_snippet_win(title: str, content: str) -> None:
            s_win = tk.Toplevel(root)
            s_win.title(f"DrAvanLabManager — {title or 'Kod / Metin Paylaşımı'}")
            s_win.geometry("540x380")
            s_win.configure(bg="#0f172a")
            s_win.attributes("-topmost", True)

            tk.Label(s_win, text=title or "Öğretmen Kod / Metin Gönderdi", fg="#38bdf8", bg="#0f172a", font=("Segoe UI", 11, "bold")).pack(pady=(10, 6))
            box = scrolledtext.ScrolledText(s_win, bg="#1e293b", fg="#f1f5f9", font=("Consolas", 10), wrap="word")
            box.pack(fill="both", expand=True, padx=12, pady=6)
            box.insert("1.0", content)

            def _copy() -> None:
                root.clipboard_clear()
                root.clipboard_append(content)
                copy_btn.config(text="✅ Panoya Kopyalandı!")

            copy_btn = tk.Button(s_win, text="📋 Panoya Kopyala", command=_copy, bg="#22c55e", fg="#052e16", font=("Segoe UI", 10, "bold"), relief="flat", pady=7)
            copy_btn.pack(fill="x", padx=12, pady=(4, 12))

        def start_timer_ui(seconds: int, label: str, auto_lock: bool) -> None:
            nonlocal timer_win, timer_lbl
            timer_state.update({"remaining": max(1, seconds), "label": label or "Süre", "auto_lock": auto_lock, "active": True})
            if timer_win is None or not timer_win.winfo_exists():
                timer_win = tk.Toplevel(root)
                timer_win.overrideredirect(True)
                timer_win.attributes("-topmost", True)
                timer_win.configure(bg="#0f172a")
                timer_win.geometry(f"190x44+{sw - 210}+14")
                timer_lbl = tk.Label(timer_win, text="", fg="#fde68a", bg="#1e293b", font=("Segoe UI", 12, "bold"), relief="solid", bd=1)
                timer_lbl.pack(fill="both", expand=True)

        def stop_timer_ui() -> None:
            nonlocal timer_win, timer_lbl
            timer_state["active"] = False
            if timer_win is not None and timer_win.winfo_exists():
                timer_win.destroy()
            timer_win = None
            timer_lbl = None

        def tick_timer() -> None:
            if timer_state["active"] and timer_lbl is not None and timer_lbl.winfo_exists():
                rem = timer_state["remaining"]
                mins, secs = divmod(max(0, rem), 60)
                timer_lbl.config(text=f"⏳ {timer_state['label']}: {mins:02d}:{secs:02d}")
                if rem <= 0:
                    auto_l = timer_state["auto_lock"]
                    stop_timer_ui()
                    if auto_l:
                        apply_lock(True, "Süre doldu! Ekran otomatik kilitlendi.")
                else:
                    timer_state["remaining"] = rem - 1
            root.after(1000, tick_timer)

        pill_frame = tk.Frame(root, bg="#0f172a")
        pill_frame.pack(fill="both", expand=True)

        pill_btn = tk.Button(
            pill_frame,
            text="✋ Yardım / Sohbet",
            command=open_chat,
            bg="#1e293b",
            fg="#38bdf8",
            activebackground="#334155",
            activeforeground="#f8fafc",
            font=("Segoe UI", 9, "bold"),
            relief="solid",
            bd=1,
            cursor="hand2",
        )
        pill_btn.pack(side="left", fill="both", expand=True)

        def _toggle_done() -> None:
            self.is_done = not self.is_done
            done_btn.config(
                text="✅ Bitirdim" if self.is_done else "☐ Bitirdim",
                bg="#22c55e" if self.is_done else "#1e293b",
                fg="#052e16" if self.is_done else "#94a3b8",
            )
            if self.on_toggle_done:
                self.on_toggle_done(self.is_done)

        done_btn = tk.Button(
            pill_frame,
            text="☐ Bitirdim",
            command=_toggle_done,
            bg="#1e293b",
            fg="#94a3b8",
            font=("Segoe UI", 9, "bold"),
            relief="solid",
            bd=1,
            padx=8,
            cursor="hand2",
        )
        done_btn.pack(side="right", fill="y")

        root.after(1000, tick_timer)

        def open_attendance(session_name: str) -> None:
            nonlocal att_win
            if att_win is not None and att_win.winfo_exists():
                att_win.destroy()
            att_win = tk.Toplevel(root)
            att_win.title("Ders Başı Yoklama")
            att_win.geometry("360x210")
            att_win.configure(bg="#0f172a")
            att_win.attributes("-topmost", True)

            tk.Label(
                att_win,
                text=f"Yoklama: {session_name}",
                fg="#38bdf8",
                bg="#0f172a",
                font=("Segoe UI", 11, "bold"),
            ).pack(pady=(12, 8))

            tk.Label(att_win, text="Ad Soyad:", fg="#cbd5e1", bg="#0f172a", font=("Segoe UI", 9)).pack(anchor="w", padx=16)
            name_entry = tk.Entry(att_win, bg="#1e293b", fg="#f1f5f9", insertbackground="#f1f5f9", font=("Segoe UI", 10))
            name_entry.pack(fill="x", padx=16, pady=(2, 8))

            tk.Label(att_win, text="Sınıf / Şube:", fg="#cbd5e1", bg="#0f172a", font=("Segoe UI", 9)).pack(anchor="w", padx=16)
            cls_entry = tk.Entry(att_win, bg="#1e293b", fg="#f1f5f9", insertbackground="#f1f5f9", font=("Segoe UI", 10))
            cls_entry.pack(fill="x", padx=16, pady=(2, 12))

            def submit_att(_e=None) -> None:
                sname = name_entry.get().strip()
                cname = cls_entry.get().strip()
                if not sname:
                    return
                if self.on_attendance_reply:
                    self.on_attendance_reply(session_name, sname, cname)
                if att_win is not None and att_win.winfo_exists():
                    att_win.destroy()

            name_entry.bind("<Return>", submit_att)
            cls_entry.bind("<Return>", submit_att)
            tk.Button(
                att_win,
                text="Yoklamayı Gönder",
                command=submit_att,
                bg="#22c55e",
                fg="#052e16",
                font=("Segoe UI", 10, "bold"),
                relief="flat",
                pady=6,
            ).pack(fill="x", padx=16)
            name_entry.focus_force()

        def apply_demo_frame(image_b64: str) -> None:
            nonlocal demo_win, demo_label
            try:
                from PIL import Image, ImageTk

                raw = base64.b64decode(image_b64)
                img = Image.open(io.BytesIO(raw))
                img.thumbnail((sw, sh - 36), Image.Resampling.LANCZOS)
                photo = ImageTk.PhotoImage(img)
            except Exception:
                return

            if demo_win is None or not demo_win.winfo_exists():
                demo_win = tk.Toplevel(root)
                demo_win.attributes("-fullscreen", True)
                demo_win.attributes("-topmost", True)
                demo_win.configure(bg="#020617")
                demo_win.protocol("WM_DELETE_WINDOW", lambda: None)
                tk.Label(
                    demo_win,
                    text="📺 Öğretmen Ekranı Canlı Yansıtılıyor",
                    fg="#38bdf8",
                    bg="#0f172a",
                    font=("Segoe UI", 10, "bold"),
                    pady=4,
                ).pack(fill="x")
                demo_label = tk.Label(demo_win, bg="#020617")
                demo_label.pack(expand=True, fill="both")

            demo_photo_ref["img"] = photo
            if demo_label is not None:
                demo_label.configure(image=photo)

        def close_demo() -> None:
            nonlocal demo_win, demo_label
            if demo_win is not None and demo_win.winfo_exists():
                demo_win.destroy()
            demo_win = None
            demo_label = None
            demo_photo_ref["img"] = None

        quiz_photo_ref = {"img": None}

        def open_quiz(
            quiz_id: str,
            question: str,
            options: list[str],
            quiz_type: str = "choice",
            image_b64: str = "",
        ) -> None:
            nonlocal quiz_win
            if quiz_win is not None and quiz_win.winfo_exists():
                quiz_win.destroy()
            quiz_win = tk.Toplevel(root)
            quiz_win.title("Hızlı Quiz / Sınav Sorusu")
            win_h = 520 if image_b64 else 360
            quiz_win.geometry(f"520x{win_h}")
            quiz_win.configure(bg="#0f172a")
            quiz_win.attributes("-topmost", True)

            if image_b64:
                try:
                    from PIL import Image, ImageTk

                    raw = base64.b64decode(image_b64)
                    qimg = Image.open(io.BytesIO(raw))
                    qimg.thumbnail((480, 220), Image.Resampling.LANCZOS)
                    qphoto = ImageTk.PhotoImage(qimg)
                    quiz_photo_ref["img"] = qphoto
                    tk.Label(quiz_win, image=qphoto, bg="#0f172a").pack(pady=(12, 6))
                except Exception:
                    pass

            tk.Label(
                quiz_win,
                text=question,
                fg="#f8fafc",
                bg="#0f172a",
                font=("Segoe UI", 12, "bold"),
                wraplength=470,
                justify="center",
            ).pack(pady=(12, 12), padx=16)

            if quiz_type == "open":
                txt_box = tk.Text(
                    quiz_win,
                    height=5,
                    bg="#1e293b",
                    fg="#f1f5f9",
                    insertbackground="#f1f5f9",
                    font=("Segoe UI", 11),
                    wrap="word",
                )
                txt_box.pack(fill="both", expand=True, padx=20, pady=(0, 10))

                def _submit_open() -> None:
                    ans = txt_box.get("1.0", "end").strip()
                    if not ans:
                        return
                    if self.on_quiz_answer:
                        self.on_quiz_answer(quiz_id, -1, ans)
                    if quiz_win is not None and quiz_win.winfo_exists():
                        quiz_win.destroy()

                tk.Button(
                    quiz_win,
                    text="Cevabı Gönder",
                    command=_submit_open,
                    bg="#22c55e",
                    fg="#052e16",
                    font=("Segoe UI", 10, "bold"),
                    relief="flat",
                    pady=8,
                    cursor="hand2",
                ).pack(fill="x", padx=20, pady=(0, 16))
                txt_box.focus_force()
            else:
                for idx, opt in enumerate(options):
                    def _make_cb(i: int, text: str):
                        def _cb() -> None:
                            if self.on_quiz_answer:
                                self.on_quiz_answer(quiz_id, i, text)
                            if quiz_win is not None and quiz_win.winfo_exists():
                                quiz_win.destroy()
                        return _cb

                    tk.Button(
                        quiz_win,
                        text=opt,
                        command=_make_cb(idx, opt),
                        bg="#1e293b",
                        fg="#38bdf8",
                        activebackground="#38bdf8",
                        activeforeground="#0f172a",
                        font=("Segoe UI", 10, "bold"),
                        relief="solid",
                        bd=1,
                        pady=7,
                        cursor="hand2",
                    ).pack(fill="x", padx=20, pady=4)

        def close_quiz_win() -> None:
            nonlocal quiz_win
            if quiz_win is not None and quiz_win.winfo_exists():
                quiz_win.destroy()
            quiz_win = None

        def poll_queue() -> None:
            while True:
                try:
                    cmd, data = self._cmd_queue.get_nowait()
                except queue.Empty:
                    break
                if cmd == "lock":
                    apply_lock(bool(data.get("locked")), str(data.get("message") or ""))
                elif cmd == "teacher_message":
                    txt = str(data.get("text") or "")
                    messages_history.append(f"Öğretmen: {txt}")
                    open_chat()
                    if chat_log is not None and chat_log.winfo_exists():
                        chat_log.configure(state="normal")
                        chat_log.delete("1.0", "end")
                        for line in messages_history:
                            chat_log.insert("end", line + "\n")
                        chat_log.see("end")
                        chat_log.configure(state="disabled")
                elif cmd == "attendance":
                    open_attendance(str(data.get("session_name") or "Ders Yoklaması"))
                elif cmd == "demo_frame":
                    apply_demo_frame(str(data.get("image_b64") or ""))
                elif cmd == "demo_stop":
                    close_demo()
                elif cmd == "quiz_start":
                    open_quiz(
                        str(data.get("quiz_id") or ""),
                        str(data.get("question") or ""),
                        list(data.get("options") or []),
                        str(data.get("quiz_type") or "choice"),
                        str(data.get("image_b64") or ""),
                    )
                elif cmd == "quiz_stop":
                    close_quiz_win()
                elif cmd == "done_state":
                    self.is_done = bool(data.get("done", False))
                    done_btn.config(
                        text="✅ Bitirdim" if self.is_done else "☐ Bitirdim",
                        bg="#22c55e" if self.is_done else "#1e293b",
                        fg="#052e16" if self.is_done else "#94a3b8",
                    )
                elif cmd == "class_chat_state":
                    self.class_chat_enabled = bool(data.get("enabled", False))
                    msgs = data.get("messages") or []
                    if msgs:
                        class_chat_history.clear()
                        for m in msgs:
                            class_chat_history.append(f"{m.get('sender_name', '')}: {m.get('text', '')}")
                        _refresh_class_chat_log()
                    if not self.class_chat_enabled and class_chat_win is not None and class_chat_win.winfo_exists():
                        class_chat_win.destroy()
                elif cmd == "class_chat_msg":
                    m = data.get("msg") or {}
                    class_chat_history.append(f"{m.get('sender_name', '')}: {m.get('text', '')}")
                    _refresh_class_chat_log()
                elif cmd == "timer_start":
                    start_timer_ui(
                        int(data.get("seconds", 60)),
                        str(data.get("label") or "Süre"),
                        bool(data.get("auto_lock", False)),
                    )
                elif cmd == "timer_stop":
                    stop_timer_ui()
                elif cmd == "snippet":
                    show_snippet_win(str(data.get("title") or ""), str(data.get("content") or ""))
            root.after(120, poll_queue)

        root.after(150, poll_queue)
        root.mainloop()
