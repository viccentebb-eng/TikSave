"""Diagnóstico: revisa en segundos todo lo que hace falta para descargar y dice cómo arreglar lo que falle.

Cada revisión devuelve {id, label, status: ok|warn|bad, detail, fix}. Nunca incluye cookies ni datos personales:
del navegador solo informa cuántas cookies se pudieron leer.
"""
from __future__ import annotations

import platform
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Callable

import httpx

from app import __version__
from app.cookies import AUTO_ORDER, browser_jar, file_summary
from app.updater import installed_version, version_age_days

TEST_VIDEO = "https://www.youtube.com/watch?v=jNQXAC9IVRw"  # "Me at the zoo": 19 s, público desde 2005


def _check(cid: str, label: str, status: str, detail: str, fix: str = "") -> dict[str, str]:
    return {"id": cid, "label": label, "status": status, "detail": detail, "fix": fix}


def _tool_version(cmd: str) -> str | None:
    path = shutil.which(cmd)
    if not path:
        return None
    try:
        out = subprocess.run([path, "-version"], capture_output=True, text=True, timeout=10,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return (out.splitlines() or [""])[0][:80]
    except (OSError, subprocess.TimeoutExpired):
        return path


def check_internet() -> dict[str, str]:
    try:
        r = httpx.head("https://www.youtube.com", timeout=6, follow_redirects=True)
        return _check("internet", "Internet", "ok", f"YouTube responde (HTTP {r.status_code}).")
    except httpx.HTTPError as exc:
        return _check("internet", "Internet", "bad", f"Sin conexión: {str(exc)[:120]}",
                      "Revisa tu conexión, VPN o firewall.")


def check_ytdlp() -> dict[str, str]:
    version = installed_version() or "?"
    age = version_age_days(version)
    if age is None:
        return _check("ytdlp", "yt-dlp", "warn", f"Versión {version}.")
    if age > 45:
        return _check("ytdlp", "yt-dlp", "bad", f"Versión {version} ({age} días): muy vieja, los sitios ya cambiaron.",
                      "Pulsa «Actualizar yt-dlp» y vuelve a abrir TikSave.")
    if age > 14:
        return _check("ytdlp", "yt-dlp", "warn", f"Versión {version} ({age} días).",
                      "Conviene actualizar: Ajustes > Actualizar yt-dlp.")
    return _check("ytdlp", "yt-dlp", "ok", f"Versión {version} ({age} días).")


def check_ffmpeg() -> dict[str, str]:
    ff, probe = _tool_version("ffmpeg"), shutil.which("ffprobe")
    if ff and probe:
        return _check("ffmpeg", "FFmpeg", "ok", ff)
    return _check("ffmpeg", "FFmpeg", "bad", "No encontrado: sin él no hay MP3, recortes, ni video+audio en 1080p.",
                  "Ejecuta install-windows.bat (instala FFmpeg) o: winget install Gyan.FFmpeg, y reinicia TikSave.")


def check_js_runtime() -> dict[str, str]:
    from app.downloader import deno_path

    deno, node = deno_path(), shutil.which("node")
    if deno or node:
        return _check("js", "Deno / Node (YouTube)", "ok", f"Se usará {'Deno' if deno else 'Node.js'}.")
    return _check("js", "Deno / Node (YouTube)", "bad", "YouTube no entrega formatos sin un intérprete JavaScript.",
                  "Ejecuta install-windows.bat de nuevo (instala Deno) o: pip install deno.")


def check_curl_cffi() -> dict[str, str]:
    from app.downloader import has_curl_cffi

    if has_curl_cffi():
        return _check("curl_cffi", "curl_cffi (TikTok)", "ok", "Instalado.")
    return _check("curl_cffi", "curl_cffi (TikTok)", "bad", "Falta: TikTok rechazará las descargas.",
                  'Ejecuta: pip install -U "yt-dlp[default,curl-cffi]"')


def check_cookies(setting: str, cookie_file: Path | None = None) -> dict[str, str]:
    uploaded = file_summary(cookie_file) if cookie_file else {"present": False}
    if uploaded["present"]:
        sites = ", ".join(uploaded["domains"][:6]) + ("…" if len(uploaded["domains"]) > 6 else "")
        return _check("cookies", "Sesión (cookies.txt)", "ok", f"Archivo subido con {uploaded['count']} cookies ({sites}).")
    if not setting:
        return _check("cookies", "Sesión del navegador", "warn", "Sin sesión: lo privado o con edad no bajará.",
                      "Sube tu cookies.txt en Ajustes > Sesión por archivo.")
    names = AUTO_ORDER if setting == "auto" else (setting,)
    readable, failed = [], []
    for name in names:
        try:
            jar = browser_jar(name, ttl=300.0)
            if jar is not None and len(jar):
                readable.append(f"{name} ({len(jar)})")
        except (RuntimeError, ValueError):
            failed.append(name)
    if readable:
        return _check("cookies", "Sesión del navegador", "ok",
                      "Se pueden leer: " + ", ".join(readable) + ". Solo se usan las del sitio que descargas.")
    detail = ("Ningún navegador tiene una sesión legible." if setting == "auto"
              else f"No se pudieron leer las cookies de {setting}.")
    return _check("cookies", "Sesión del navegador", "warn", detail,
                  "Lo público baja igual. Para lo privado usa la extensión (envía tu sesión) o inicia sesión en Firefox.")


def check_folder(download_dir: Path) -> dict[str, str]:
    try:
        download_dir.mkdir(parents=True, exist_ok=True)
        probe = download_dir / f".tiksave-{uuid.uuid4().hex[:6]}.tmp"
        probe.write_bytes(b"ok")
        probe.unlink()
        free = shutil.disk_usage(download_dir).free / 1024 ** 3
        status = "ok" if free > 2 else "warn"
        return _check("folder", "Carpeta de descargas", status, f"{download_dir} — {free:.1f} GB libres.",
                      "" if status == "ok" else "Libera espacio en disco.")
    except OSError as exc:
        return _check("folder", "Carpeta de descargas", "bad", f"No se puede escribir: {exc}",
                      "Elige otra carpeta en Ajustes.")


def check_youtube(probe: Callable[[str], dict[str, Any]]) -> dict[str, str]:
    """Lee (sin descargar) un video público de YouTube: prueba yt-dlp + JS + red de punta a punta."""
    started = time.monotonic()
    try:
        info = probe(TEST_VIDEO)
        formats = [f for f in info.get("formats") or [] if f.get("vcodec") not in (None, "none")]
        took = time.monotonic() - started
        if formats:
            return _check("test", "Prueba con YouTube", "ok", f"{len(formats)} formatos de video en {took:.1f} s.")
        return _check("test", "Prueba con YouTube", "bad", "YouTube respondió sin formatos de video.",
                      "Actualiza yt-dlp e instala Deno (install-windows.bat).")
    except Exception as exc:  # noqa: BLE001
        from app.downloader import clean_error

        text = clean_error(exc)
        if "bot" in text.lower():
            return _check("test", "Prueba con YouTube", "warn", "YouTube pide confirmar que no eres un bot desde esta red.",
                          "Sube tu cookies.txt en Ajustes > Sesión por archivo (en un VPS es casi obligatorio).")
        return _check("test", "Prueba con YouTube", "bad", text[:240],
                      "Actualiza yt-dlp (Ajustes) y revisa Internet / Deno.")


def run(settings, probe: Callable[[str], dict[str, Any]] | None = None, full: bool = False,
        cookie_file: Path | None = None) -> dict[str, Any]:
    value = settings.value
    checks = [check_internet(), check_ytdlp(), check_ffmpeg(), check_js_runtime(), check_curl_cffi(),
              check_cookies(value.cookies_browser, cookie_file), check_folder(Path(value.download_dir))]
    if full and probe is not None:
        checks.append(check_youtube(probe))
    worst = "bad" if any(c["status"] == "bad" for c in checks) else (
        "warn" if any(c["status"] == "warn" for c in checks) else "ok")
    return {"status": worst, "checks": checks,
            "system": {"tiksave": __version__, "python": sys.version.split()[0],
                       "os": f"{platform.system()} {platform.release()}"}}


def report_text(result: dict[str, Any]) -> str:
    icon = {"ok": "OK ", "warn": "AVISO", "bad": "FALLA"}
    lines = [f"Diagnóstico de TikSave {result['system']['tiksave']} — Python {result['system']['python']} — "
             f"{result['system']['os']}"]
    for c in result["checks"]:
        lines.append(f"[{icon[c['status']]}] {c['label']}: {c['detail']}" + (f" → {c['fix']}" if c["fix"] else ""))
    return "\n".join(lines)
