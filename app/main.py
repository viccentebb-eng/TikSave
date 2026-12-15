from __future__ import annotations

import os
import socket
import threading
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

import uvicorn
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from app import __version__, server_mode
from app.capture import CaptureOptions, CaptureService, browser_available
from app.convert import has_pandoc
from app.cookies import file_summary, save_cookie_upload
from app.config import SettingsStore, app_home
from app.downloader import Downloader, friendly_error
from app.jobs import JobStore
from app.library import delete_files, list_library, open_in_os, resolve_inside
from app.media_convert import MediaConverter
from app.recorder import Recorder
from app.trim import Trimmer
from app.page_preview import preview as page_preview
from app.thumbs import ensure_thumb
from app.uploads import save_upload
from app.models import (BatchRequest, TrimRequest, CaptureRequest, DownloadRequest, ExpandRequest, InspectRequest,
                        ConvertRequest, LoginRequest, PathRequest, PathsRequest, RecordingChunk, RecordingFinish, RecordingStart,
                        SettingsUpdate)
from app.security import SUPPORTED_SITES, validate_media_url

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
PORT = int(os.getenv("TIKSAVE_PORT", "8173"))
LOCAL_ORIGINS = {f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"}
LOCAL_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
EXTENSION_ORIGIN_PREFIXES = ("moz-extension://", "chrome-extension://")


ACTIVE_DOC_SUFFIXES = {".html", ".htm", ".xhtml", ".shtml", ".svg", ".svgz", ".xml", ".xsl", ".mht", ".mhtml"}
ISOLATED_DOC_CSP = "sandbox allow-popups allow-popups-to-escape-sandbox"


def create_app(home: Path | None = None, server: bool | None = None) -> FastAPI:
    home = home or app_home()
    server = server_mode.enabled() if server is None else server
    auth = server_mode.ServerAuth(home) if server else None  # edicion VPS: contraseña obligatoria
    settings = SettingsStore(home / "settings.json")
    if auth and settings.value.cookies_browser:
        settings.update({"cookies_browser": ""})  # en un servidor no hay navegador del que leer tu sesion
    jobs = JobStore(home / "history.json")
    downloader = Downloader(settings, jobs)
    capturer = CaptureService(settings, jobs, downloader.pool)
    trimmer = Trimmer(settings, jobs, downloader.pool)
    recorder = Recorder(settings, jobs, downloader.pool)
    converter = MediaConverter(settings, jobs, downloader.pool)

    api = FastAPI(title="TikSave", version=__version__)
    api.state.settings, api.state.jobs, api.state.downloader = settings, jobs, downloader

    @api.middleware("http")
    async def local_only(request: Request, call_next):
        """Bloquea DNS-rebinding (Host) y peticiones de otras webs (Origin) hacia esta app local."""
        if auth:
            return await server_guard(request, call_next)
        host = request.headers.get("host", "")
        if host not in LOCAL_HOSTS and not host.startswith("testserver"):
            return JSONResponse({"detail": "Host no permitido."}, status_code=403)
        origin = request.headers.get("origin")
        if origin and origin not in LOCAL_ORIGINS and not origin.startswith(EXTENSION_ORIGIN_PREFIXES) \
                and urlparse(origin).hostname != "testserver":
            return JSONResponse({"detail": "Origen no permitido."}, status_code=403)
        response = Response(status_code=204) if request.method == "OPTIONS" else await call_next(request)
        if origin:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Vary"] = "Origin"
        if request.method == "OPTIONS":
            response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE"
            response.headers["Access-Control-Allow-Headers"] = "Content-Type"
        return response

    async def server_guard(request: Request, call_next):
        """Edición VPS: todo exige sesión (cookie firmada) o token, y las escrituras deben venir de esta misma web."""
        host = request.headers.get("host", "")
        path = request.url.path
        if path == "/healthz":  # el HEALTHCHECK de Docker entra por 127.0.0.1; solo responde {"ok": true}
            return await call_next(request)
        if not auth.host_allowed(host):
            return JSONResponse({"detail": "Host no permitido."}, status_code=403)
        authed = auth.valid_session(request.cookies.get(server_mode.COOKIE)) \
            or auth.valid_bearer(request.headers.get("authorization"))
        if path not in server_mode.PUBLIC_PATHS and not authed:
            if request.method == "GET" and not path.startswith(("/api/", "/files/")):
                return RedirectResponse("/login", status_code=303)
            return JSONResponse({"detail": "Inicia sesión."}, status_code=401)
        origin = request.headers.get("origin")
        if origin and request.method not in ("GET", "HEAD", "OPTIONS") and urlparse(origin).netloc.lower() != host.lower():
            return JSONResponse({"detail": "Origen no permitido."}, status_code=403)
        response = await call_next(request)
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response

    if auth:
        @api.get("/login", response_model=None)
        def login_page(request: Request):
            if auth.valid_session(request.cookies.get(server_mode.COOKIE)):
                return RedirectResponse("/", status_code=303)
            return HTMLResponse(server_mode.LOGIN_HTML, headers={"Cache-Control": "no-store"})

        @api.post("/api/login")
        def login(payload: LoginRequest, request: Request, response: Response) -> dict:
            ip = request.client.host if request.client else "?"
            if auth.locked(ip):
                raise HTTPException(status_code=429, detail="Demasiados intentos. Espera 10 minutos.")
            if not auth.check_password(ip, payload.password):
                raise HTTPException(status_code=401, detail="Contraseña incorrecta.")
            response.set_cookie(server_mode.COOKIE, auth.new_session(), max_age=server_mode.SESSION_DAYS * 86400,
                                httponly=True, samesite="strict", secure=request.url.scheme == "https", path="/")
            return {"ok": True}

        @api.post("/api/logout")
        def logout(response: Response) -> dict:
            response.delete_cookie(server_mode.COOKIE, path="/")
            return {"ok": True}

        @api.post("/api/restart")
        def restart() -> dict:
            """Tras actualizar yt-dlp: el proceso sale y Docker lo vuelve a levantar con la versión nueva."""
            threading.Timer(1.5, lambda: os._exit(0)).start()
            return {"ok": True}

    @api.get("/healthz")
    def healthz() -> dict:
        return {"ok": True}

    api.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    def bad(exc: Exception, status: int = 400) -> HTTPException:
        return HTTPException(status_code=status, detail=str(exc))

    @api.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    @api.get("/api/health")
    def health() -> dict:
        return {"ok": True, "name": "TikSave", "version": __version__, "mode": "server" if auth else "desktop",
                "download_dir": str(settings.download_dir),
                "sites": {name: list(domains) for name, domains in SUPPORTED_SITES.items()},
                "allow_other_sites": settings.value.allow_other_sites,
                "capabilities": {**downloader.capabilities(), "browser": browser_available(), "pandoc": has_pandoc()}}

    @api.get("/api/settings")
    def get_settings() -> dict:
        return settings.value.model_dump()

    @api.put("/api/settings")
    def put_settings(payload: SettingsUpdate) -> dict:
        try:
            return settings.update(payload.model_dump(exclude_none=True)).model_dump()
        except (OSError, ValueError) as exc:
            raise bad(exc) from exc

    @api.post("/api/inspect")
    def inspect(payload: InspectRequest) -> dict:
        try:
            return downloader.inspect(payload.url)
        except ValueError as exc:
            raise bad(exc) from exc
        except Exception as exc:  # noqa: BLE001
            low = str(exc).lower()
            status = 422 if ("unsupported url" in low or "no video" in low) else 502
            raise HTTPException(status_code=status, detail=friendly_error(exc)) from exc

    @api.post("/api/expand")
    def expand(payload: ExpandRequest) -> dict:
        try:
            return downloader.expand(payload.url, payload.limit)
        except ValueError as exc:
            raise bad(exc) from exc
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=502, detail=friendly_error(exc)) from exc

    @api.post("/api/download", status_code=202)
    def download(payload: DownloadRequest) -> dict:
        try:
            return downloader.enqueue(
                payload.url, payload.mode, payload.transcript, payload.cover, payload.notes,
                start=payload.start, end=payload.end, referer=payload.referer, title=payload.title,
                cookies=[c.model_dump() for c in payload.cookies] if payload.cookies else None, subs=payload.subs,
                quality=payload.quality, audio_bitrate=payload.audio_bitrate, sponsorblock=payload.sponsorblock)
        except ValueError as exc:
            raise bad(exc) from exc

    @api.post("/api/download/batch", status_code=202)
    def download_batch(payload: BatchRequest) -> dict:
        created, rejected = [], []
        for url in dict.fromkeys(u.strip() for u in payload.urls if u.strip()):
            try:
                created.append(downloader.enqueue(url, payload.mode, payload.transcript, payload.cover, payload.notes,
                                                  subs=payload.subs, quality=payload.quality,
                                                  audio_bitrate=payload.audio_bitrate, sponsorblock=payload.sponsorblock))
            except ValueError as exc:
                rejected.append({"url": url, "error": str(exc)})
        if not created:
            raise HTTPException(status_code=400, detail=rejected[0]["error"] if rejected else "Sin enlaces.")
        return {"jobs": created, "rejected": rejected}

    @api.post("/api/capture", status_code=202)
    def capture(payload: CaptureRequest) -> dict:
        try:
            fields = payload.model_dump(exclude={"url", "html_source"})
            return capturer.enqueue(payload.url, CaptureOptions(**fields), payload.html_source)
        except ValueError as exc:
            raise bad(exc) from exc

    @api.post("/api/trim", status_code=202)
    def trim(payload: TrimRequest) -> dict:
        try:
            return trimmer.enqueue(payload.path, payload.start, payload.end, payload.precise)
        except ValueError as exc:
            raise bad(exc) from exc

    @api.post("/api/convert", status_code=202)
    def convert(payload: ConvertRequest) -> dict:
        try:
            return converter.enqueue(payload.path, payload.action, payload.quality, payload.height)
        except ValueError as exc:
            raise bad(exc) from exc

    @api.post("/api/recordings", status_code=201)
    def recording_start(payload: RecordingStart) -> dict:
        return recorder.start(payload.title, payload.page_url)

    @api.post("/api/recordings/{rec_id}/chunk")
    def recording_chunk(rec_id: str, payload: RecordingChunk) -> dict:
        try:
            return recorder.chunk(rec_id, payload.seq, payload.data)
        except ValueError as exc:
            raise bad(exc) from exc

    @api.post("/api/recordings/{rec_id}/finish")
    def recording_finish(rec_id: str, payload: RecordingFinish) -> dict:
        try:
            return recorder.finish(rec_id, payload.to_mp4)
        except ValueError as exc:
            raise bad(exc) from exc

    @api.post("/api/recordings/{rec_id}/abort")
    def recording_abort(rec_id: str) -> dict:
        recorder.abort(rec_id)
        return {"ok": True}

    @api.get("/api/jobs")
    def list_jobs() -> dict:
        return {"jobs": jobs.list()}

    @api.get("/api/jobs/{job_id}")
    def job_status(job_id: str) -> dict:
        job = jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Trabajo no encontrado")
        return job

    @api.post("/api/jobs/{job_id}/cancel")
    def cancel_job(job_id: str) -> dict:
        if not jobs.request_cancel(job_id):
            raise HTTPException(status_code=404, detail="No hay nada que cancelar.")
        return {"ok": True}

    @api.post("/api/jobs/{job_id}/retry", status_code=202)
    def retry_job(job_id: str) -> dict:
        try:
            new = downloader.retry(job_id) or capturer.retry(job_id) or trimmer.retry(job_id) or converter.retry(job_id)
        except ValueError as exc:
            raise bad(exc) from exc
        if not new:
            raise HTTPException(status_code=404, detail="Trabajo no encontrado")
        return new

    @api.delete("/api/jobs/{job_id}")
    def remove_job(job_id: str) -> dict:
        return {"ok": jobs.remove(job_id)}

    @api.delete("/api/jobs")
    def clear_jobs() -> dict:
        return {"removed": jobs.clear_finished()}

    @api.get("/api/library")
    def library() -> dict:
        return {"items": list_library(settings.download_dir)}

    @api.post("/api/library/delete")
    def library_delete(payload: PathsRequest) -> dict:
        try:
            return {"deleted": delete_files(settings.download_dir, payload.paths)}
        except ValueError as exc:
            raise bad(exc, 403) from exc

    @api.get("/api/thumb")
    def thumb(path: str) -> FileResponse:
        try:
            made = ensure_thumb(settings.download_dir, path)
        except ValueError as exc:
            raise bad(exc, 400) from exc
        if not made:
            raise HTTPException(status_code=404, detail="Sin miniatura")
        return FileResponse(made, headers={"Cache-Control": "max-age=86400"})

    @api.post("/api/page-preview")
    def page_preview_api(payload: InspectRequest) -> dict:
        try:
            return page_preview(payload.url)
        except ValueError as exc:
            raise bad(exc) from exc
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=502, detail=f"No se pudo ver la página: {str(exc)[:160]}") from exc

    @api.post("/api/upload", status_code=201)
    def upload(file: UploadFile = File(...)) -> dict:
        try:
            saved = save_upload(settings.download_dir, file.filename or "archivo", file.file)
        except ValueError as exc:
            raise bad(exc, 413 if "límite" in str(exc) else 400) from exc
        finally:
            file.file.close()
        return {"path": str(saved.relative_to(settings.download_dir)).replace("\\", "/"), "name": saved.name}

    @api.get("/files/{rel:path}")
    def files(rel: str, download: bool = False) -> FileResponse:
        try:
            target = resolve_inside(settings.download_dir, rel)
        except ValueError as exc:
            raise bad(exc, 403) from exc
        if not target.is_file():
            raise HTTPException(status_code=404, detail="Archivo no encontrado")
        if download:
            return FileResponse(target, filename=target.name)
        # Páginas guardadas o subidas: se abren aisladas (origen propio, sin scripts) para que no usen la sesión.
        headers = {"Content-Security-Policy": ISOLATED_DOC_CSP} if target.suffix.lower() in ACTIVE_DOC_SUFFIXES else None
        return FileResponse(target, headers=headers)

    @api.post("/api/open-folder")
    def open_folder(payload: PathRequest | None = None) -> dict:
        if auth:
            raise HTTPException(status_code=400, detail="En el servidor no hay carpeta que abrir: usa «Descargar».")
        base = settings.download_dir
        base.mkdir(parents=True, exist_ok=True)
        try:
            target = resolve_inside(base, payload.path) if payload and payload.path else base
            open_in_os(target, reveal=bool(payload and payload.path))
        except ValueError as exc:
            raise bad(exc, 403) from exc
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=500, detail=f"No se pudo abrir la carpeta: {exc}") from exc
        return {"ok": True, "path": str(target)}

    @api.get("/api/cookies-file")
    def cookies_file_info() -> dict:
        return file_summary(downloader.cookie_file)

    @api.post("/api/cookies-file")
    def cookies_file_upload(file: UploadFile = File(...)) -> dict:
        try:
            return save_cookie_upload(file.file.read(3_000_001), downloader.cookie_file)
        except ValueError as exc:
            raise bad(exc) from exc
        finally:
            file.file.close()

    @api.delete("/api/cookies-file")
    def cookies_file_delete() -> dict:
        downloader.cookie_file.unlink(missing_ok=True)
        return file_summary(downloader.cookie_file)

    @api.get("/api/diagnostics")
    def diagnostics(full: bool = False) -> dict:
        from app.diagnostics import report_text, run

        result = run(settings, probe=lambda url: downloader._probe(url, {}), full=full, cookie_file=downloader.cookie_file)
        return {**result, "report": report_text(result)}

    @api.post("/api/update-ytdlp")
    def update_ytdlp() -> dict:
        try:
            return downloader.update_ytdlp()
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=500, detail=f"No se pudo actualizar: {exc}") from exc

    return api


app = create_app()


def _port_free() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", PORT)) != 0


def main() -> None:
    import sys

    if server_mode.enabled():  # edición VPS: escucha en la red, detrás de Caddy (HTTPS)
        uvicorn.run(app, host=os.getenv("TIKSAVE_HOST", "0.0.0.0"), port=PORT, log_level="info",
                    proxy_headers=True, forwarded_allow_ips=os.getenv("TIKSAVE_TRUSTED_PROXIES", "127.0.0.1"))
        return
    open_browser = "--no-browser" not in sys.argv[1:]
    url = f"http://127.0.0.1:{PORT}"
    if not _port_free():
        print(f"TikSave ya está corriendo (o el puerto {PORT} está ocupado): {url}")
        if open_browser:
            webbrowser.open(url)
        return
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
