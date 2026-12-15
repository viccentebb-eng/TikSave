"""Descargas con yt-dlp: video, audio, transcripcion, portada y ficha Markdown."""
from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import yt_dlp
from yt_dlp.postprocessor import PostProcessor
from yt_dlp.utils import download_range_func

from app.config import SettingsStore
from app.cookies import save_jar, session_jar, write_cookie_file
from app.jobs import JobCancelled, JobStore
from app.security import SUPPORTED_SITES, site_for_url, validate_media_url
from urllib.parse import urlparse
from app.textutils import build_notes, subtitles_to_text
from app.convert import CHAT_HOSTS

SUPPORTED_SITE_NAMES = set(SUPPORTED_SITES)
MODES = {"video", "mp3", "audio", "transcript", "cover"}
ANSI_RE = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")
SUB_EXTS = (".srt", ".vtt", ".ass", ".json3", ".ttml")
# TikTok publica los idiomas con codigo ISO 639-2 (spa-ES); aceptamos ambos.
LANG_ALIASES = {"es": "spa", "en": "eng", "pt": "por", "fr": "fra", "de": "deu", "it": "ita", "ca": "cat", "zh": "zho"}
OUTPUT_TEMPLATE = "%(uploader,creator,channel&{} - |)s%(title).80s [%(id)s].%(ext)s"
# Plantillas de nombre de archivo que se pueden elegir en Ajustes (todas llevan el id para no pisar archivos).
FILENAME_TEMPLATES = {
    "canal_titulo": OUTPUT_TEMPLATE,
    "titulo": "%(title).80s [%(id)s].%(ext)s",
    "fecha_titulo": "%(upload_date>%Y-%m-%d,release_date>%Y-%m-%d|)s %(title).80s [%(id)s].%(ext)s",
}
QUALITIES = ("best", "2160", "1440", "1080", "720", "480", "360")
SPONSOR_CATEGORIES = {"sponsor", "selfpromo", "interaction"}
# Errores en los que reintentar no sirve: se informan de inmediato.
NO_RETRY_MARKERS = ("unsupported url", "429", "too many requests", "has been removed", "no longer available",
                    "deleted", "private video", "http error 404", "is not a valid url", "copyright")


def clean_error(value: Exception | str) -> str:
    text = ANSI_RE.sub("", str(value))
    return re.sub(r"\s+", " ", text).strip()


def has_curl_cffi() -> bool:
    return importlib.util.find_spec("curl_cffi") is not None


def has_whisper() -> bool:
    return importlib.util.find_spec("faster_whisper") is not None


def deno_path() -> str | None:
    """Deno instalado con pip (paquete `deno`) o en el PATH. YouTube lo necesita para leer sus formatos."""
    try:
        from deno import find_deno_bin  # paquete de PyPI: trae el ejecutable, sin instaladores aparte

        found = find_deno_bin()
        if found and Path(found).exists():
            return str(found)
    except Exception:  # noqa: BLE001 - no instalado o plataforma sin binario
        pass
    return shutil.which("deno")


def js_runtime_options() -> dict[str, dict]:
    path = deno_path()
    if path:
        return {"deno": {"path": path}, "node": {}}
    return {"deno": {}, "node": {}}


def js_runtime_name() -> str | None:
    if deno_path():
        return "deno"
    return "node" if shutil.which("node") else None


def should_retry(error: Exception | str) -> bool:
    low = clean_error(error).lower()
    return not any(m in low for m in NO_RETRY_MARKERS)


def friendly_error(value: Exception | str) -> str:
    text = clean_error(value)
    low = text.lower()
    if "impersonat" in low or "unexpected response from webpage" in low or "rehydration" in low:
        if not has_curl_cffi():
            return ("TikTok bloquea al extractor porque falta 'curl_cffi'. Ejecuta de nuevo "
                    "install-windows.bat (o: pip install -U \"yt-dlp[default,curl-cffi]\") y reinicia TikSave.")
        return ("TikTok rechazó la petición. Pulsa Ajustes > Actualizar yt-dlp y reintenta; "
                "si persiste, puede ser una restriccion temporal de tu conexión.")
    if "not a bot" in low or "confirm you" in low and "bot" in low:
        return ("YouTube pide confirmar que no eres un bot (pasa en servidores/VPS y redes compartidas). Sube tu "
                "cookies.txt en Ajustes > Sesión por archivo, o descarga desde la extensión de TikSave.")
    if "429" in low or "too many requests" in low:
        return ("El sitio limitó las peticiones por un momento (demasiadas en poco tiempo). Espera unos minutos y vuelve "
                "a intentar.")
    if "cookie" in low and any(m in low for m in ("could not", "failed", "decrypt", "database", "locked", "no pude leer")):
        return ("No pude leer las cookies de tu navegador (cierra el navegador o prueba con Firefox; en Chrome/Edge el "
                "cifrado de Windows puede impedirlo). También puedes descargar desde la extensión, que envia tu sesión.")
    if any(m in low for m in ("private", "log in", "login", "sign in", "cookies", "members-only", "authenticat",
                              "http error 403", "forbidden", "http error 401")):
        return ("Este contenido exige iniciar sesión. Descárgalo desde la extensión de TikSave (botón flotante o popup), "
                "que usa tu sesión del navegador.")
    if "requested format is not available" in low or "only images are available" in low or "n challenge" in low \
            or "signature solving failed" in low or "js runtime" in low or "javascript" in low:
        return ("YouTube no entregó formatos de video para este enlace. Actualiza yt-dlp (Ajustes > Actualizar yt-dlp). "
                "Si sigue igual, instala Node.js o Deno: yt-dlp lo necesita para leer YouTube. Detalle: " + text[:200])
    if "not available in your country" in low or "blocked in your country" in low or "geo" in low and "restrict" in low:
        return "El contenido está bloqueado en tu región."
    if any(m in low for m in ("removed", "unavailable", "404", "no longer", "deleted", "video is not available")):
        return ("El video no está disponible (borrado, privado o restringido). Detalle: " + text[:200])
    if "ffmpeg" in low or "ffprobe" in low:
        return "Falta FFmpeg (necesario para MP3 y subtítulos SRT). Instala FFmpeg y reinicia TikSave."
    if "unsupported url" in low and "/photo/" not in low:
        return ("TikSave no sabe extraer videos de esa página. Si la reproduces en el navegador, usa uno de los "
                "videos detectados en el popup de la extensión (botones MP4/MP3).")
    if "unsupported url" in low or "no video formats" in low or "/photo/" in low:
        return "No se encontró un video en ese enlace (las publicaciones de solo fotos no estan soportadas)."
    if any(m in low for m in ("timed out", "timeout", "connection", "getaddrinfo", "name resolution")):
        return "Error de red al conectar. Revisa tu conexión a internet y reintenta."
    return text[:600]


def pick_subtitle_langs(info: dict, wanted: list[str]) -> list[str]:
    """Elige las claves exactas de subtitulo (manual primero, luego automatico)."""
    chosen: list[str] = []
    for pool in (info.get("subtitles") or {}, info.get("automatic_captions") or {}):
        keys = [k for k, v in pool.items() if v and k != "live_chat"]
        for want in wanted:
            prefixes = {want.lower(), LANG_ALIASES.get(want.lower(), want.lower())}
            for key in keys:
                if key.lower().split("-")[0] in prefixes and key not in chosen:
                    chosen.append(key)
        if chosen:
            return chosen[:2]
    for pool in (info.get("subtitles") or {}, info.get("automatic_captions") or {}):
        keys = [k for k, v in pool.items() if v and k != "live_chat"]
        if keys:
            return keys[:1]
    return []


_NOISE = re.compile(r"\s*[\(\[](official|oficial|lyrics?|letra|audio|video|v[ií]deo|hd|4k|visuali[sz]er|music video)[^\)\]]*[\)\]]", re.I)


def split_artist_title(title: str) -> tuple[str | None, str]:
    """'Artista - Cancion (Official Video)' -> ('Artista', 'Cancion')."""
    clean = _NOISE.sub("", title or "").strip()
    match = re.match(r"^(.+?)\s[-\u2013\u2014]\s(.+)$", clean)
    return (match.group(1).strip(), match.group(2).strip()) if match else (None, clean)


class TagFixer(PostProcessor):
    """Completa artista/titulo/album antes de escribir los metadatos del audio."""

    def run(self, info):
        title = info.get("track") or info.get("title") or ""
        artist = info.get("artist") or info.get("creator")
        guessed_artist, guessed_title = split_artist_title(title)
        if not info.get("track") or not artist:
            info["track"] = guessed_title or title
            if not artist:
                uploader = re.sub(r"\s*-\s*Topic$", "", info.get("uploader") or info.get("channel") or "")
                artist = guessed_artist or uploader or None
        if artist:
            info["artist"] = artist
        if not info.get("album") and info.get("playlist_title") and info.get("playlist_title") != artist:
            info["album"] = info["playlist_title"]
        if info.get("release_year") and not info.get("upload_date"):
            info["upload_date"] = f"{info['release_year']}0101"
        return [], info


def format_clip(seconds: float) -> str:
    seconds = int(seconds)
    m, s = divmod(seconds, 60)
    h, m = divmod(m, 60)
    return f"{h}h{m:02d}m{s:02d}s" if h else f"{m}m{s:02d}s"


class Downloader:
    MAX_PARALLEL = 6

    def __init__(self, settings: SettingsStore, jobs: JobStore, workers: int = 3) -> None:
        self.settings = settings
        self.jobs = jobs
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="tiksave")  # capturas, recortes...
        # Las descargas van en su propio grupo: el limite real lo pone Ajustes > Descargas simultaneas (1-6).
        self.dl_pool = ThreadPoolExecutor(max_workers=self.MAX_PARALLEL, thread_name_prefix="tiksave-dl")
        self._gate = threading.Condition()
        self._active = 0
        self._run_lock = threading.Lock()
        self._cookies: dict[str, list[dict]] = {}  # cookies de la extension por trabajo (solo en memoria)
        self._cookie_files: dict[str, Path] = {}
        self._no_browser_cookies: set[str] = set()  # trabajos que se reintentan sin la sesion del navegador
        self.cookie_file = settings.path.parent / "cookies.txt"  # sesion subida por el usuario (Ajustes)

    # ------------------------------------------------------------------ info
    @staticmethod
    def capabilities() -> dict[str, Any]:
        return {
            "ffmpeg": shutil.which("ffmpeg") is not None,
            "js_runtime": js_runtime_name() is not None,  # YouTube lo necesita
            "curl_cffi": has_curl_cffi(),
            "whisper": has_whisper(),
            "yt_dlp": yt_dlp.version.__version__,
        }

    @staticmethod
    def _base_options(referer: str | None = None) -> dict[str, Any]:
        headers = {"Accept-Language": "es-MX,es;q=0.9,en;q=0.7"}
        if referer and referer.startswith(("http://", "https://")):
            origin = "/".join(referer.split("/", 3)[:3])
            headers.update({"Referer": referer, "Origin": origin})
        return {
            "quiet": True,
            "noprogress": True,
            "no_warnings": True,
            "noplaylist": True,
            "retries": 3,
            "fragment_retries": 3,
            # YouTube necesita un interprete de JavaScript para descifrar sus formatos (Deno o Node). Se usa el que haya.
            "js_runtimes": js_runtime_options(),
            # En Windows el antivirus o el indexador suelen bloquear el .part al renombrarlo (WinError 32): se escribe directo.
            "nopart": os.name == "nt",
            # Un intento anterior puede dejar el archivo a medias: se vuelve a bajar entero en vez de "reanudar" (HTTP 416).
            "continuedl": False,
            "socket_timeout": 30,
            "http_headers": headers,
            "windowsfilenames": True,
        }

    def _check_url(self, url: str) -> tuple[str, str]:
        return validate_media_url(url, self.settings.value.allow_other_sites)

    def _auth_options(self, job_id: str, url: str | None = None, referer: str | None = None) -> dict[str, Any]:
        """Sesion del usuario: cookies que mando la extension para este trabajo, o las del navegador.

        Las del navegador se leen UNA vez, se filtran al sitio que se descarga y van en un archivo temporal 0600
        que se borra al terminar. Si no se pueden leer (Chrome cifrado, navegador abierto...) se descarga sin
        sesion en vez de fallar."""
        tmp_dir = self.settings.path.parent / "tmp"
        if self._cookies.get(job_id):
            if job_id not in self._cookie_files:
                self._cookie_files[job_id] = write_cookie_file(self._cookies[job_id], tmp_dir, job_id)
            return {"cookiefile": str(self._cookie_files[job_id])}
        if job_id in self._no_browser_cookies:
            return {}
        if job_id in self._cookie_files:
            return {"cookiefile": str(self._cookie_files[job_id])}
        jar, _source, warning = session_jar(self.settings.value.cookies_browser, url, referer,
                                            extra_file=self.cookie_file)
        if warning and self.jobs.get(job_id):
            self._warn(job_id, warning)
        if jar is None or not len(jar):
            return {}
        self._cookie_files[job_id] = save_jar(jar, tmp_dir, job_id)
        return {"cookiefile": str(self._cookie_files[job_id])}

    def _uses_browser_cookies(self, job_id: str) -> bool:
        return job_id in self._cookie_files and not self._cookies.get(job_id)

    def _warn(self, job_id: str, text: str) -> None:
        current = (self.jobs.get(job_id) or {}).get("warnings", [])
        if text not in current:
            self.jobs.update(job_id, warnings=[*current, text])

    def _forget_cookie_file(self, job_id: str) -> None:
        path = self._cookie_files.pop(job_id, None)
        if path:
            path.unlink(missing_ok=True)

    def _forget_cookies(self, job_id: str) -> None:
        self._forget_cookie_file(job_id)
        self._no_browser_cookies.discard(job_id)

    def _probe(self, url: str, extra: dict[str, Any]) -> dict[str, Any]:
        """extract_info sin descargar; si falla con la sesion del navegador, se reintenta una vez sin ella."""
        key = f"probe-{uuid.uuid4().hex[:10]}"
        try:
            auth = self._auth_options(key, url)
            try:
                with yt_dlp.YoutubeDL({**self._base_options(), **auth, **extra, "skip_download": True}) as ydl:
                    return ydl.extract_info(url, download=False)
            except Exception as exc:  # noqa: BLE001
                if not auth or not should_retry(exc):
                    raise
                with yt_dlp.YoutubeDL({**self._base_options(), **extra, "skip_download": True}) as ydl:
                    return ydl.extract_info(url, download=False)
        finally:
            self._forget_cookies(key)

    def inspect(self, url: str) -> dict[str, Any]:
        url, site = self._check_url(url)
        info = self._probe(url, {})
        subs = list((info.get("subtitles") or {}).keys())
        auto = list((info.get("automatic_captions") or {}).keys())
        heights = [f.get("height") for f in info.get("formats") or [] if f.get("height")]
        return {
            "id": info.get("id"),
            "site": site,
            "title": (info.get("title") or info.get("description") or site),
            "description": info.get("description"),
            "uploader": info.get("uploader") or info.get("creator") or info.get("channel"),
            "thumbnail": info.get("thumbnail"),
            "duration": info.get("duration"),
            "view_count": info.get("view_count"),
            "like_count": info.get("like_count"),
            "upload_date": info.get("upload_date"),
            "max_height": max(heights) if heights else None,
            "subtitle_langs": subs + [a for a in auto if a not in subs],
            "has_subtitles": bool(subs or auto),
            "webpage_url": info.get("webpage_url") or url,
        }

    def expand(self, url: str, limit: int = 20) -> dict[str, Any]:
        """Perfil / canal / lista -> contenido listado con miniatura y duracion (los ultimos `limit`)."""
        url, _ = self._check_url(url)
        info = self._probe(url, {"noplaylist": False, "extract_flat": "in_playlist",
                                 "playlistend": max(1, min(limit, 100))})
        entries = info.get("entries")
        meta = {"title": info.get("title"), "uploader": info.get("uploader") or info.get("channel")}
        if entries is None:
            return {**meta, "entries": [{"url": url, "title": info.get("title") or url,
                                        "thumbnail": info.get("thumbnail"), "duration": info.get("duration")}]}
        out = []
        for entry in entries:
            if not entry:
                continue
            link = entry.get("webpage_url") or entry.get("url")
            try:
                link, _ = self._check_url(link or "")
            except ValueError:
                continue
            thumb = entry.get("thumbnail") or next(iter(reversed(entry.get("thumbnails") or [])), {}).get("url")
            out.append({"url": link, "title": (entry.get("title") or entry.get("id") or link)[:200],
                        "thumbnail": thumb if thumb and str(thumb).startswith("https://") else None,
                        "duration": entry.get("duration")})
        return {**meta, "entries": out[:limit]}

    # --------------------------------------------------------------- enqueue
    def enqueue(self, url: str, mode: str = "video", transcript: bool = False,
                cover: bool = False, notes: bool = False, start: float | None = None,
                end: float | None = None, referer: str | None = None, title: str | None = None,
                cookies: list[dict] | None = None, subs: bool = False, quality: str | None = None,
                audio_bitrate: int | None = None, sponsorblock: bool | None = None) -> dict[str, Any]:
        url, site = self._check_url(url)
        if mode not in MODES:
            raise ValueError("Modo de descarga inválido.")
        host = (urlparse(url).hostname or "").lower()
        if any(host == h or host.endswith("." + h) for h in CHAT_HOSTS):
            raise ValueError("Esto es una conversación de ChatGPT/Gemini/Claude: no se descarga desde aquí. Abre la "
                             "conversación en tu navegador, pulsa el icono de TikSave y elige «Capturar esta página».")
        # Si ya se esta bajando lo mismo, no se crea otro trabajo: dos descargas al mismo archivo se pisan.
        for active in self.jobs.list(limit=200):
            if active["kind"] == "download" and active["url"] == url and active["mode"] == mode \
                    and active["status"] in ("queued", "starting", "downloading", "processing"):
                return active
        if site not in SUPPORTED_SITE_NAMES and referer:
            # Video suelto de un CDN: la carpeta debe llevar el nombre de la pagina, no el del servidor de video.
            host = (urlparse(referer).hostname or "").lower().removeprefix("www.")
            site = re.sub(r"[^\w.-]", "_", host) or site
        if start is not None or end is not None:
            start = max(0.0, float(start or 0))
            if end is not None and float(end) <= start:
                raise ValueError("El final del recorte debe ser mayor que el inicio.")
            if mode in {"transcript", "cover"}:
                start = end = None
        prefs = self.settings.value
        quality = str(quality or prefs.video_quality)
        if quality not in QUALITIES:
            raise ValueError("Calidad inválida.")
        bitrate = int(audio_bitrate or prefs.audio_bitrate)
        if bitrate not in (128, 192, 256, 320):
            raise ValueError("Calidad de audio inválida (128, 192, 256 o 320 kbps).")
        options = {"site": site, "transcript": transcript or mode == "transcript",
                   "cover": cover or mode in {"cover", "transcript"}, "notes": notes, "start": start,
                   "end": float(end) if end is not None else None,
                   "referer": referer or None, "title": (title or "").strip()[:200] or None,
                   "with_cookies": bool(cookies) or prefs.cookies_browser not in ("", None),
                   "subs": bool(subs), "quality": quality, "audio_bitrate": bitrate,
                   "sponsorblock": prefs.sponsorblock if sponsorblock is None else bool(sponsorblock)}
        job = self.jobs.create("download", url, mode, options)
        if cookies:
            self._cookies[job.id] = cookies
            while len(self._cookies) > 20:  # no acumular sesiones en memoria
                self._cookies.pop(next(iter(self._cookies)))
        self.dl_pool.submit(self._run, job.id)
        return self.jobs.get(job.id) or {}

    def retry(self, job_id: str) -> dict[str, Any] | None:
        old = self.jobs.get(job_id)
        if not old or old["kind"] != "download":
            return None
        o = old["options"]
        return self.enqueue(old["url"], old["mode"], o.get("transcript", False), o.get("cover", False),
                            o.get("notes", False), o.get("start"), o.get("end"), o.get("referer"), o.get("title"),
                            self._cookies.get(job_id), o.get("subs", False), o.get("quality"),
                            o.get("audio_bitrate"), o.get("sponsorblock"))

    # ------------------------------------------------------------------- run
    def _limit(self) -> int:
        return max(1, min(self.MAX_PARALLEL, int(self.settings.value.max_concurrent or 3)))

    def _acquire(self, job_id: str) -> None:
        """Espera turno segun Ajustes > Descargas simultaneas (el trabajo se ve 'En espera' en la cola)."""
        with self._gate:
            if self._active >= self._limit():
                self.jobs.update(job_id, stage="En espera de turno")
            while self._active >= self._limit():
                self.jobs.check_cancel(job_id)
                self._gate.wait(timeout=0.5)
            self._active += 1

    def _release(self) -> None:
        with self._gate:
            self._active = max(0, self._active - 1)
            self._gate.notify_all()

    def _run(self, job_id: str) -> None:
        acquired = False
        try:
            self.jobs.check_cancel(job_id)
            self._acquire(job_id)
            acquired = True
            self._download(job_id)
        except JobCancelled:
            self.jobs.update(job_id, status="cancelled", stage=None, speed=None, eta=None)
        except Exception as exc:  # noqa: BLE001 - se reporta al usuario
            self.jobs.update(job_id, status="error", stage=None, speed=None, eta=None,
                             error=friendly_error(exc), error_detail=clean_error(exc)[:4000])
        finally:
            if acquired:
                self._release()
            self._forget_cookies(job_id)

    def _target_dir(self, site: str) -> Path:
        base = self.settings.download_dir
        target = base / site if self.settings.value.organize_by_site else base
        target.mkdir(parents=True, exist_ok=True)
        return target

    def _format_options(self, mode: str, has_ffmpeg: bool, quality: str = "best",
                        bitrate: int = 192) -> dict[str, Any]:
        height = None if quality in ("", "best") else int(quality)
        if mode == "video":
            if not has_ffmpeg:  # sin FFmpeg no se pueden unir video y audio: un solo archivo ya mezclado
                if height:
                    return {"format": f"best[height<={height}][ext=mp4]/best[height<={height}]/best[ext=mp4]/best"}
                return {"format": "best[ext=mp4]/best"}
            opts: dict[str, Any] = {"format": "bv*+ba/b", "merge_output_format": "mp4"}
            sort: list[str] = []
            if self.settings.value.prefer_h264:
                sort.append("vcodec:h264")
            if height:  # la mejor calidad que no pase de esa altura (si no hay, la mas cercana)
                sort.append(f"res:{height}")
            if self.settings.value.prefer_h264:
                sort.append("acodec:aac")
            if sort:
                opts["format_sort"] = sort
            return opts
        if mode == "mp3":
            return {"format": "bestaudio/best", "postprocessors": [
                {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": str(bitrate)},
                {"key": "FFmpegMetadata", "add_metadata": True}]}
        if mode == "audio":
            if not has_ffmpeg:
                return {"format": "bestaudio/best"}
            return {"format": "bestaudio/best", "postprocessors": [
                {"key": "FFmpegExtractAudio", "preferredcodec": "best"},
                {"key": "FFmpegMetadata", "add_metadata": True}]}
        return {"format": "best/bestvideo*+bestaudio", "skip_download": True}

    @staticmethod
    def _sponsorblock_pps() -> list[dict[str, Any]]:
        return [{"key": "SponsorBlock", "categories": set(SPONSOR_CATEGORIES), "when": "after_filter"},
                {"key": "ModifyChapters", "remove_sponsor_segments": set(SPONSOR_CATEGORIES)}]

    def _safe_options(self, opts: dict[str, Any], mode: str, job_id: str, url: str, referer: str | None,
                      has_ffmpeg: bool) -> dict[str, Any]:
        """Segundo intento 'modo compatible': formato simple, sin SponsorBlock y sin la sesion del navegador."""
        safe = {k: v for k, v in opts.items() if k not in ("format_sort", "cookiefile")}
        if mode == "video":
            safe["format"] = "bv*+ba/b/best" if has_ffmpeg else "best"
        elif mode in ("mp3", "audio"):
            safe["format"] = "bestaudio/best"
        safe["postprocessors"] = [pp for pp in opts.get("postprocessors", [])
                                  if pp.get("key") not in ("SponsorBlock", "ModifyChapters")]
        if self._uses_browser_cookies(job_id):
            self._no_browser_cookies.add(job_id)
            path = self._cookie_files.pop(job_id, None)
            if path:
                path.unlink(missing_ok=True)
        safe.update(self._auth_options(job_id, url, referer))
        return safe

    def _fetch(self, opts: dict[str, Any], mode: str, url: str) -> tuple[dict, Path | None, Path]:
        with yt_dlp.YoutubeDL(opts) as ydl:
            if mode in {"mp3", "audio"}:
                ydl.add_post_processor(TagFixer(ydl), when="pre_process")
            info = ydl.extract_info(url, download=True)
            downloads = info.get("requested_downloads") or []
            media_path = Path(downloads[0]["filepath"]) if downloads and downloads[0].get("filepath") else None
            final = Path(ydl.prepare_filename(info))
            stem_path = final.with_name(final.name[: -len(final.suffix)] if final.suffix else final.name)
        return info, media_path, stem_path

    def _download(self, job_id: str) -> None:
        job = self.jobs.get(job_id)
        if not job:
            return
        mode, options, url = job["mode"], job["options"], job["url"]
        caps = self.capabilities()
        if mode == "mp3" and not caps["ffmpeg"]:
            raise RuntimeError("ffmpeg no encontrado")
        want_transcript, want_cover, want_notes = options["transcript"], options["cover"], options["notes"]
        out_dir = self._target_dir(options["site"])
        prefs = self.settings.value

        self.jobs.update(job_id, status="starting", stage="Analizando enlace", progress=0.0)
        referer = options.get("referer")
        try:
            with yt_dlp.YoutubeDL({**self._base_options(referer), **self._auth_options(job_id, url, referer),
                                   "skip_download": True}) as probe:
                probe_info = probe.extract_info(url, download=False)
        except JobCancelled:
            raise
        except Exception as exc:  # noqa: BLE001
            if not (self._uses_browser_cookies(job_id) and should_retry(exc)):
                raise
            self._no_browser_cookies.add(job_id)  # la sesion del navegador estorba: se sigue sin ella
            self._forget_cookie_file(job_id)
            with yt_dlp.YoutubeDL({**self._base_options(referer), "skip_download": True}) as probe:
                probe_info = probe.extract_info(url, download=False)
        self.jobs.update(job_id, title=(probe_info.get("title") or probe_info.get("description") or "")[:180] or None,
                         uploader=probe_info.get("uploader") or probe_info.get("creator"),
                         thumbnail=probe_info.get("thumbnail"))
        self.jobs.check_cancel(job_id)

        top = {"value": 0.0}

        def progress_hook(data: dict[str, Any]) -> None:
            self.jobs.check_cancel(job_id)
            if data.get("status") == "downloading":
                total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
                pct = (data.get("downloaded_bytes") or 0) / total * 100 if total else top["value"]
                top["value"] = max(top["value"], min(pct, 99.0))
                self.jobs.update(job_id, status="downloading", stage="Descargando", progress=round(top["value"], 1),
                                 speed=ANSI_RE.sub("", data.get("_speed_str") or "").strip() or None,
                                 eta=ANSI_RE.sub("", data.get("_eta_str") or "").strip() or None)
            elif data.get("status") == "finished":
                self.jobs.update(job_id, status="processing", stage="Procesando archivo", progress=99.0,
                                 speed=None, eta=None)

        def pp_hook(data: dict[str, Any]) -> None:
            self.jobs.check_cancel(job_id)
            if data.get("status") == "started":
                self.jobs.update(job_id, status="processing", stage="Procesando archivo", progress=99.0)

        start, end = options.get("start"), options.get("end")
        clipped = start is not None or end is not None
        template = FILENAME_TEMPLATES.get(prefs.filename_template, OUTPUT_TEMPLATE)
        if clipped:
            label = f"{format_clip(start or 0)}-{format_clip(end)}" if end else f"desde {format_clip(start or 0)}"
            template = template.replace(".%(ext)s", f" (recorte {label}).%(ext)s")
        if options.get("title") and site_for_url(url) is None:  # archivo suelto: usar el titulo de la pagina
            literal = re.sub(r"\s+", " ", re.sub(r"[\\/:*?\"<>|\r\n]+", " ", options["title"])).strip()[:80].replace("%", "%%")
            template = template.replace("%(title).80s", literal or "%(title).80s")
        opts: dict[str, Any] = {
            **self._base_options(referer),
            **self._auth_options(job_id, url, referer),
            **self._format_options(mode, caps["ffmpeg"], options.get("quality") or prefs.video_quality,
                                   int(options.get("audio_bitrate") or prefs.audio_bitrate)),
            "outtmpl": str(out_dir / template),
            "overwrites": True,
            "progress_hooks": [progress_hook],
            "postprocessor_hooks": [pp_hook],
        }
        if prefs.rate_limit_kb:
            opts["ratelimit"] = int(prefs.rate_limit_kb) * 1024
        sub_langs: list[str] = []
        want_subs = bool(options.get("subs"))
        if want_transcript or want_notes or want_subs:
            sub_langs = pick_subtitle_langs(probe_info, prefs.subtitle_langs)
            if sub_langs:
                opts.update({"writesubtitles": True, "writeautomaticsub": True,
                             "subtitleslangs": sub_langs, "subtitlesformat": "srt/vtt/best"})
                if caps["ffmpeg"]:
                    opts["postprocessors"] = [*opts.get("postprocessors", []),
                                              {"key": "FFmpegSubtitlesConvertor", "format": "srt", "when": "before_dl"}]
        if clipped:
            if not caps["ffmpeg"]:
                raise RuntimeError("ffmpeg no encontrado")
            opts["download_ranges"] = download_range_func(None, [(start or 0, end if end else float("inf"))])
            opts["force_keyframes_at_cuts"] = True
        if options.get("sponsorblock") and options["site"] == "youtube" and mode in {"video", "mp3", "audio"} \
                and caps["ffmpeg"] and not clipped:
            # ModifyChapters debe ir antes de escribir metadatos: se inserta al principio.
            opts["postprocessors"] = [*self._sponsorblock_pps(), *opts.get("postprocessors", [])]
        embed_cover = mode in {"mp3", "audio"} and caps["ffmpeg"]
        if embed_cover:  # la portada va DENTRO del archivo de audio
            opts["writethumbnail"] = True
            pps = opts.get("postprocessors", [])
            opts["postprocessors"] = [*pps, {"key": "FFmpegThumbnailsConvertor", "format": "jpg", "when": "before_dl"},
                                      {"key": "EmbedThumbnail", "already_have_thumbnail": bool(want_cover)}]
        if want_cover and not embed_cover:
            opts["writethumbnail"] = True
            if caps["ffmpeg"]:
                opts["postprocessors"] = [*opts.get("postprocessors", []),
                                          {"key": "FFmpegThumbnailsConvertor", "format": "jpg", "when": "before_dl"}]

        self.jobs.update(job_id, status="downloading", stage="Descargando")
        try:
            info, media_path, stem_path = self._fetch(opts, mode, url)
        except JobCancelled:
            raise
        except Exception as exc:  # noqa: BLE001 - segundo intento automatico antes de rendirse
            if not should_retry(exc):
                raise
            self.jobs.check_cancel(job_id)
            self._warn(job_id, "El primer intento falló; se reintentó en modo compatible (formato simple"
                               + (", sin tu sesión del navegador" if self._uses_browser_cookies(job_id) else "") + ").")
            self.jobs.update(job_id, status="downloading", stage="Reintentando en modo compatible", progress=0.0,
                             speed=None, eta=None)
            top["value"] = 0.0
            info, media_path, stem_path = self._fetch(
                self._safe_options(opts, mode, job_id, url, referer, caps["ffmpeg"]), mode, url)
        has_media = mode in {"video", "mp3", "audio"} and media_path is not None and media_path.exists()

        transcript_text, transcript_source = None, None
        if want_transcript or want_notes:
            self.jobs.update(job_id, status="processing", stage="Preparando transcripción", progress=99.0)
            transcript_text, transcript_source = self._collect_transcript(
                stem_path, sub_langs, media_path if has_media else None, url, out_dir, job_id)
            if want_transcript and transcript_text:
                stem_path.with_name(stem_path.name + ".txt").write_text(transcript_text, encoding="utf-8")
            elif want_transcript:
                self.jobs.update(job_id, warnings=[*(self.jobs.get(job_id) or {}).get("warnings", []),
                                                   "Este contenido no tiene subtítulos"
                                                   + ("" if has_whisper() else
                                                      " (instala faster-whisper para transcribir el audio)") + "."])
        if want_notes:
            self.jobs.update(job_id, stage="Generando ficha Markdown")
            md = build_notes(info, options["site"], transcript_text, transcript_source)
            stem_path.with_name(stem_path.name + ".md").write_text(md, encoding="utf-8")

        files = self._collect_files(stem_path)
        primary = str(media_path) if has_media else (files[0] if files else None)
        self.jobs.update(job_id, status="done", stage=None, progress=100.0, speed=None, eta=None,
                         files=files, filename=primary,
                         title=(info.get("title") or info.get("description") or "")[:180] or None)

    # --------------------------------------------------------------- helpers
    @staticmethod
    def _collect_files(stem_path: Path) -> list[str]:
        prefix = stem_path.name + "."
        found = [p for p in stem_path.parent.iterdir()
                 if p.is_file() and p.name.startswith(prefix) and not p.name.endswith((".part", ".ytdl", ".temp"))]
        return [str(p) for p in sorted(found)]

    def _collect_transcript(self, stem_path: Path, langs: list[str], media: Path | None,
                            url: str, out_dir: Path, job_id: str) -> tuple[str | None, str | None]:
        prefix = stem_path.name + "."
        subs = sorted(p for p in stem_path.parent.iterdir()
                      if p.name.startswith(prefix) and p.suffix.lower() in SUB_EXTS)
        subs.sort(key=lambda p: p.suffix.lower() != ".srt")  # prefiere SRT
        for sub in subs:
            text = subtitles_to_text(sub.read_text(encoding="utf-8", errors="ignore"))
            if text:
                lang = sub.name[len(prefix):].rsplit(".", 1)[0]
                return text, f"subtítulos de la plataforma ({lang})"
        if has_whisper():
            return self._whisper(media, url, out_dir, job_id), "transcripción automática local (Whisper)"
        return None, None

    def _whisper(self, media: Path | None, url: str, out_dir: Path, job_id: str) -> str | None:
        from faster_whisper import WhisperModel  # import perezoso: es opcional

        tmp_dir = None
        source = media
        if source is None:
            tmp_dir = out_dir / ".tmp" / job_id
            tmp_dir.mkdir(parents=True, exist_ok=True)
            with yt_dlp.YoutubeDL({**self._base_options(), **self._auth_options(job_id, url), "format": "bestaudio/best",
                                   "outtmpl": str(tmp_dir / "audio.%(ext)s")}) as ydl:
                info = ydl.extract_info(url, download=True)
                source = Path(info["requested_downloads"][0]["filepath"])
        try:
            self.jobs.update(job_id, stage="Transcribiendo con Whisper (puede tardar)")
            model = WhisperModel(os.getenv("TIKSAVE_WHISPER_MODEL", "base"), compute_type="int8")
            segments, _ = model.transcribe(str(source), vad_filter=True)
            text = " ".join(seg.text.strip() for seg in segments).strip()
            return text or None
        finally:
            if tmp_dir:
                shutil.rmtree(tmp_dir, ignore_errors=True)

    # ---------------------------------------------------------------- update
    @staticmethod
    def update_ytdlp() -> dict[str, Any]:
        from app.updater import update

        result = update()
        return {"ok": result["ok"], "output": result["output"], "version": result["after"],
                "restart_required": result["ok"] and result["changed"]}
