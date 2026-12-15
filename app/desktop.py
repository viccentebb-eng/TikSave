"""TikSave como programa de escritorio: su propia ventana, sin navegador ni consola.

Arranca el servidor local en segundo plano y lo muestra en una ventana nativa (en Windows usa Edge WebView2,
que ya viene con Windows 10/11). Si la ventana nativa no está disponible, abre el navegador como antes.
Al abrirse, antes de cargar el motor de descargas, revisa (una vez al día) si hay una versión nueva de yt-dlp:
los sitios cambian seguido y una versión vieja es la causa nº 1 de "no descarga".
Uso: pythonw -m app.desktop   (el acceso directo "TikSave" hace exactamente esto)
"""
from __future__ import annotations

import os
import socket
import threading
import time
import webbrowser

import httpx

PORT = int(os.getenv("TIKSAVE_PORT", "8173"))
URL = f"http://127.0.0.1:{PORT}"
LOADING_HTML = """<!doctype html><html lang="es"><meta charset="utf-8"><body style="margin:0;height:100vh;display:grid;
place-items:center;background:#0c0d10;color:#f2f4f8;font:15px Segoe UI,system-ui,sans-serif"><div style="text-align:center">
<div style="width:56px;height:56px;margin:0 auto 18px;border-radius:16px;background:linear-gradient(135deg,#fe2c55,#ff6a3d)">
</div><div style="font-size:20px;font-weight:700">TikSave</div><div id="msg" style="color:#98a1b3;margin-top:8px">
Abriendo…</div></div></body></html>"""


def prepare(say=lambda text: None) -> None:
    """Actualiza yt-dlp si toca. Solo si somos la primera ventana (otra instancia ya lo tiene cargado)."""
    if _port_in_use():
        return
    try:
        from app.config import app_home
        from app.updater import auto_update_enabled, due, maybe_update

        home = app_home()
        if auto_update_enabled(home) and due(home):
            say("Buscando actualizaciones de yt-dlp (una vez al día)…")
            maybe_update(home)
    except Exception:  # noqa: BLE001 - sin internet o sin pip: se abre igual con la versión instalada
        pass


def _port_in_use() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def _wait_ready(timeout: float = 20.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            if httpx.get(f"{URL}/api/health", timeout=1).status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    return False


def start_server():
    """Servidor en un hilo. Devuelve el objeto uvicorn.Server (o None si ya había otra instancia)."""
    if _port_in_use():
        return None  # ya hay un TikSave abierto: la ventana se conecta a ese
    import uvicorn

    from app.main import app

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning"))
    threading.Thread(target=server.run, name="tiksave-server", daemon=True).start()
    return server


def _keep_alive(server) -> None:
    if server:  # sin ventana nativa: mantener el servidor vivo
        while not server.should_exit:
            time.sleep(1)


def main() -> None:
    try:
        import webview
    except ImportError:
        webview = None
    if webview is None:
        prepare()
        server = start_server()
        webbrowser.open(URL)
        _keep_alive(server)
        return

    state: dict = {"server": None, "booted": False}
    window = webview.create_window("TikSave", html=LOADING_HTML, width=1320, height=880, min_size=(900, 620),
                                   background_color="#0c0d10", text_select=True)

    def say(text: str) -> None:
        try:
            window.evaluate_js(f"document.getElementById('msg').textContent = {text!r}")
        except Exception:  # noqa: BLE001
            pass

    def boot() -> None:
        prepare(say)
        say("Iniciando…")
        state["server"] = start_server()
        state["booted"] = True
        if _wait_ready():
            window.load_url(URL)
        else:
            say("No se pudo iniciar TikSave. Ejecuta run-windows.bat para ver el error.")

    try:
        webview.start(boot, private_mode=False)  # private_mode=False: recuerda tema y preferencias entre sesiones
    except Exception:  # noqa: BLE001 - sin WebView2 / GTK: plan B, el navegador
        if not state["booted"]:
            prepare()
            state["server"] = start_server()
        if _wait_ready():
            webbrowser.open(URL)
        _keep_alive(state["server"])
        return
    if state["server"]:
        state["server"].should_exit = True  # al cerrar la ventana se cierra TikSave


if __name__ == "__main__":
    main()
