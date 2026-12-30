"""Windows System Tray launcher for the Jarvis Main App and Floating Mini-Bar."""

from __future__ import annotations

import logging
import shutil
import socket
import subprocess
import threading
import webbrowser

from jarvis.ui.server import JarvisUIHub, create_app

logger = logging.getLogger("jarvis.ui.desktop_app")


def _find_free_port(host: str, preferred_port: int, attempts: int = 20) -> int:
    """Return preferred_port if available, otherwise the next free port."""
    for candidate in range(preferred_port, preferred_port + attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            if sock.connect_ex((host, candidate)) != 0:
                return candidate
    return preferred_port


def _create_tray_icon_image():  # type: ignore[no-untyped-def]
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((4, 4, 60, 60), fill=(11, 15, 23, 255), outline=(56, 189, 248, 255), width=4)
    draw.ellipse((18, 18, 46, 46), fill=(56, 189, 248, 220))
    draw.ellipse((26, 26, 38, 38), fill=(224, 242, 254, 255))
    return img


def _open_app_window(url: str, width: int = 1100, height: int = 760) -> None:
    """Open URL in a sleek frameless Chrome/Edge --app window if available, else default browser."""
    for browser in ("chrome.exe", "msedge.exe", "chrome", "msedge"):
        exe = shutil.which(browser)
        if exe:
            try:
                subprocess.Popen(
                    [exe, f"--app={url}", f"--window-size={width},{height}"],
                    shell=False,
                )
                return
            except OSError:
                continue
    webbrowser.open(url)


def launch_desktop_ui(
    hub: JarvisUIHub,
    host: str = "127.0.0.1",
    port: int = 8765,
    open_main_on_start: bool = True,
) -> None:
    """Start the local FastAPI UI server and Windows System Tray icon."""
    import uvicorn

    chosen_port = _find_free_port(host, port)
    if chosen_port != port:
        logger.info("Port %d already in use; using port %d instead.", port, chosen_port)

    app = create_app(hub)
    config = uvicorn.Config(app, host=host, port=chosen_port, log_level="warning")
    server = uvicorn.Server(config)

    server_thread = threading.Thread(target=server.run, name="jarvis-ui-server", daemon=True)
    server_thread.start()

    base_url = f"http://{host}:{chosen_port}"
    logger.info("Jarvis UI running at %s (Mini-Bar: %s/mini)", base_url, base_url)
    print(f"Jarvis Main App: {base_url}", flush=True)
    print(f"Jarvis Mini-Bar: {base_url}/mini", flush=True)

    if open_main_on_start:
        _open_app_window(base_url, width=1100, height=760)

    try:
        import pystray
        from pystray import MenuItem as Item

        def on_open_main(icon, item) -> None:  # type: ignore[no-untyped-def]
            _open_app_window(base_url, width=1100, height=760)

        def on_open_mini(icon, item) -> None:  # type: ignore[no-untyped-def]
            _open_app_window(f"{base_url}/mini", width=540, height=190)

        def on_toggle_mic(icon, item) -> None:  # type: ignore[no-untyped-def]
            hub.set_mic(not hub.mic_enabled)

        def on_quit(icon, item) -> None:  # type: ignore[no-untyped-def]
            hub.set_mic(False)
            hub.cancel()
            server.should_exit = True
            icon.stop()

        icon = pystray.Icon(
            "Jarvis",
            _create_tray_icon_image(),
            "Jarvis Local Assistant",
            menu=pystray.Menu(
                Item("Open Jarvis App", on_open_main, default=True),
                Item("Open Mini-Bar", on_open_mini),
                Item("Toggle Voice Mic", on_toggle_mic),
                Item("Quit", on_quit),
            ),
        )
        icon.run()
    except ImportError:
        logger.warning("pystray not installed; running UI server without system tray.")
        server_thread.join()
    except Exception as exc:
        logger.warning("System tray unavailable (%s); running UI server in foreground.", exc)
        server_thread.join()
