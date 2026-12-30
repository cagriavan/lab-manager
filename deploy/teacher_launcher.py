"""Entry point for LabManager-Ogretmen.exe — runs in Windows System Tray with no console window."""

from __future__ import annotations

import os
import socket
import sys
import threading
import time
import webbrowser

# PyInstaller --noconsole sets sys.stdout / sys.stderr to None; uvicorn logging expects streams.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

import uvicorn
from PIL import Image, ImageDraw

from teacher_server.main import CONFIG, app


def _lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


def _create_tray_icon_image() -> Image.Image:
    img = Image.new("RGBA", (64, 64), (15, 23, 42, 255))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((6, 10, 58, 46), radius=6, fill=(56, 189, 248, 255))
    draw.rectangle((12, 16, 52, 40), fill=(15, 23, 42, 255))
    draw.rectangle((26, 46, 38, 52), fill=(56, 189, 248, 255))
    draw.rectangle((18, 52, 46, 56), fill=(56, 189, 248, 255))
    draw.ellipse((27, 23, 37, 33), fill=(34, 197, 94, 255))
    return img


def _show_info_dialog(lan_ip: str, port: int) -> None:
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        msg = (
            f"DrAvanLabManager Öğretmen Sunucusu arka planda çalışıyor.\n\n"
            f"Bu Bilgisayardan : http://127.0.0.1:{port}\n"
            f"Ağ / Tabletten   : http://{lan_ip}:{port}\n"
            f"Öğretmen Şifresi : {CONFIG.get('teacher_password', '')}\n"
            f"LAB_TOKEN        : {CONFIG.get('lab_token', '')}\n\n"
            f"Sunucuyu kapatmak için sağ alttaki (saat yanındaki) DrAvanLabManager simgesine sağ tıklayın."
        )
        messagebox.showinfo("DrAvanLabManager — Bağlantı Bilgileri", msg, parent=root)
        root.destroy()
    except Exception:
        pass


def main() -> None:
    host = CONFIG.get("host", "0.0.0.0")
    port = int(CONFIG.get("port", 8080))
    lan_ip = _lan_ip()
    local_url = f"http://127.0.0.1:{port}"

    uv_config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_config=None,
        access_log=False,
        ws_ping_interval=30,
        ws_ping_timeout=45,
    )
    server = uvicorn.Server(uv_config)

    server_thread = threading.Thread(target=server.run, daemon=True, name="TeacherServer")
    server_thread.start()

    def _open_browser_later() -> None:
        time.sleep(1.2)
        try:
            webbrowser.open(local_url)
        except Exception:
            pass

    threading.Thread(target=_open_browser_later, daemon=True).start()

    try:
        import pystray

        def on_open(_icon=None, _item=None) -> None:
            webbrowser.open(local_url)

        def on_info(_icon=None, _item=None) -> None:
            threading.Thread(target=_show_info_dialog, args=(lan_ip, port), daemon=True).start()

        def on_quit(icon, _item=None) -> None:
            server.should_exit = True
            icon.stop()
            os._exit(0)

        icon = pystray.Icon(
            "DrAvanLabManagerTeacher",
            _create_tray_icon_image(),
            f"DrAvanLabManager Öğretmen ({lan_ip}:{port})",
            menu=pystray.Menu(
                pystray.MenuItem("Paneli Aç (Tarayıcı)", on_open, default=True),
                pystray.MenuItem("Bağlantı Bilgileri & LAB_TOKEN", on_info),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Sunucuyu Kapat", on_quit),
            ),
        )
        icon.run()
    except Exception:
        # Fallback if tray is unavailable
        server_thread.join()


if __name__ == "__main__":
    main()
