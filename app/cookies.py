"""Cookies del usuario para descargar/capturar contenido que exige sesion.

Solo se usan en esta computadora: se leen del navegador (Firefox, Chrome...) o llegan desde la extension por
127.0.0.1, se escriben en un archivo temporal 0600 durante el trabajo y se borran al terminar. Nunca se guardan
en el historial ni en los ajustes."""
from __future__ import annotations

import http.cookiejar
import ipaddress
import os
import time
from pathlib import Path
from urllib.parse import urlparse

from yt_dlp.cookies import YoutubeDLCookieJar, extract_cookies_from_browser

BROWSERS = ("firefox", "chrome", "edge", "brave", "chromium", "opera", "vivaldi", "safari")
# Navegadores que se revisan en modo "auto". Gana el que tenga MAS cookies del sitio que se descarga (no el primero):
# en Windows, Chrome/Edge cifran sus cookies (App-Bound) y suelen no poder leerse; Firefox casi siempre se puede.
AUTO_ORDER = ("firefox", "chrome", "edge", "brave", "opera", "vivaldi")
# Dominios que comparten sesion: se buscan cookies de todos los del grupo.
DOMAIN_GROUPS = (
    {"youtube.com", "youtu.be"},
    {"x.com", "twitter.com"},
    {"facebook.com", "fb.watch", "fb.com"},
    {"instagram.com"},
    {"tiktok.com"},
)
_auto: dict[str, object] = {"at": 0.0, "name": None}
MAX_COOKIES = 600
_cache: dict[str, tuple[float, YoutubeDLCookieJar]] = {}


def jar_from_items(items: list[dict]) -> YoutubeDLCookieJar:
    """Lista [{name, value, domain, path, secure, expires, httpOnly}] (formato de cookies.getAll) -> jar."""
    jar = YoutubeDLCookieJar()
    for it in items[:MAX_COOKIES]:
        name, value, domain = str(it.get("name") or ""), str(it.get("value") or ""), str(it.get("domain") or "").strip()
        if not name or not domain:
            continue
        expires = it.get("expires")
        jar.set_cookie(http.cookiejar.Cookie(
            0, name, value, None, False, domain, True, domain.startswith("."), it.get("path") or "/", True,
            bool(it.get("secure")), int(expires) if expires else None, not expires, None, None,
            {"HttpOnly": None} if it.get("httpOnly") else {}))
    return jar


def write_cookie_file(items: list[dict], directory: Path, name: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.cookies.txt"
    jar_from_items(items).save(str(path), ignore_discard=True, ignore_expires=True)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def browser_jar(browser: str, ttl: float = 60.0) -> YoutubeDLCookieJar | None:
    """Cookies del perfil activo del navegador (con cache corto para no leer la base de datos en cada peticion)."""
    browser = (browser or "").strip().lower()
    if not browser:
        return None
    if browser not in BROWSERS:
        raise ValueError(f"Navegador no soportado: {browser}")
    cached = _cache.get(browser)
    if cached and time.time() - cached[0] < ttl:
        return cached[1]
    try:
        jar = extract_cookies_from_browser(browser)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"No pude leer las cookies de {browser}: {str(exc)[:160]}") from exc
    _cache[browser] = (time.time(), jar)
    return jar


def auto_browser(ttl: float = 300.0) -> str | None:
    """Primer navegador de AUTO_ORDER cuyas cookies se pueden leer; None si ninguno. Nunca lanza error."""
    if time.time() - float(_auto["at"]) < ttl:
        return _auto["name"]  # type: ignore[return-value]
    found = None
    for name in AUTO_ORDER:
        try:
            if browser_jar(name, ttl=ttl) is not None:
                found = name
                break
        except Exception:  # noqa: BLE001 - no instalado, bloqueado o sin perfil: se prueba el siguiente
            continue
    _auto.update(at=time.time(), name=found)
    return found


def jar_for_setting(setting: str, url: str | None = None, extra_file: Path | None = None) -> YoutubeDLCookieJar | None:
    """Cookies segun el ajuste. 'auto' nunca falla: si no hay sesion disponible devuelve None."""
    if url and extra_file is not None and file_jar(extra_file) is not None:
        jar = session_jar(setting if setting == "auto" else "", url, extra_file=extra_file)[0]
        if jar is not None:
            return jar
    if not setting:
        return None
    if setting == "auto":
        if url:
            return session_jar("auto", url)[0]
        name = auto_browser()
        return browser_jar(name) if name else None
    return browser_jar(setting)


def base_domain(host: str) -> str:
    """'www.m.youtube.com' -> 'youtube.com'; 'sitio.gob.mx' -> 'sitio.gob.mx'; IPs se quedan igual."""
    host = (host or "").strip(".").lower()
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        pass
    labels = host.split(".")
    if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in ("co", "com", "org", "gob", "gov", "edu", "net", "ac"):
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def domains_for(*urls: str | None) -> set[str]:
    found: set[str] = set()
    for url in urls:
        host = urlparse(url or "").hostname
        if host:
            found.add(base_domain(host))
    for group in DOMAIN_GROUPS:
        if found & group:
            found |= group
    return found


def jar_subset(jar: http.cookiejar.CookieJar, domains: set[str]) -> YoutubeDLCookieJar:
    """Solo las cookies de esos dominios: nunca se pasa la sesion completa del navegador."""
    out = YoutubeDLCookieJar()
    for c in jar:
        if base_domain(c.domain) in domains:
            out.set_cookie(c)
    return out


_file_cache: dict[str, tuple[float, YoutubeDLCookieJar]] = {}


def file_jar(path: Path | None) -> YoutubeDLCookieJar | None:
    """cookies.txt (formato Netscape) que el usuario subio en Ajustes. None si no hay o no se puede leer."""
    if not path or not path.is_file():
        return None
    mtime = path.stat().st_mtime
    cached = _file_cache.get(str(path))
    if cached and cached[0] == mtime:
        return cached[1]
    jar = YoutubeDLCookieJar(str(path))
    try:
        jar.load(ignore_discard=True, ignore_expires=True)
    except (OSError, http.cookiejar.LoadError):
        return None
    _file_cache[str(path)] = (mtime, jar)
    return jar


def file_summary(path: Path) -> dict:
    jar = file_jar(path)
    if jar is None:
        return {"present": False, "count": 0, "domains": []}
    domains = sorted({base_domain(c.domain) for c in jar})
    return {"present": True, "count": len(jar), "domains": domains[:30], "updated": path.stat().st_mtime}


def save_cookie_upload(data: bytes, path: Path) -> dict:
    """Valida y guarda un cookies.txt subido (0600). Lanza ValueError si no es un archivo de cookies."""
    if len(data) > 3_000_000:
        raise ValueError("El archivo es demasiado grande para ser un cookies.txt.")
    text = data.decode("utf-8", errors="replace")
    rows = [ln for ln in text.splitlines() if ln.strip() and (not ln.startswith("#") or ln.startswith("#HttpOnly_"))]
    if not rows or not all(len(ln.split("\t")) == 7 for ln in rows[:50]):
        raise ValueError("No parece un cookies.txt (formato Netscape). Expórtalo con una extensión como "
                         "«Get cookies.txt LOCALLY» y súbelo tal cual.")
    if not text.startswith("# "):
        text = "# Netscape HTTP Cookie File\n" + text
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(path)
    _file_cache.pop(str(path), None)
    summary = file_summary(path)
    if not summary["count"]:
        path.unlink(missing_ok=True)
        raise ValueError("El archivo no tiene cookies válidas.")
    return summary


def session_jar(setting: str, *urls: str | None,
                extra_file: Path | None = None) -> tuple[YoutubeDLCookieJar | None, str | None, str | None]:
    """Cookies para estas URLs -> (jar, origen, aviso). Nunca lanza error.

    Fuentes: el cookies.txt subido en Ajustes (si hay) y los navegadores. "auto" revisa todos los navegadores y usa
    la fuente con mas cookies de ese sitio (sin cookies -> se baja sin sesion). Navegador concreto: si no se puede
    leer, se baja sin sesion y se devuelve un aviso."""
    setting = (setting or "").strip().lower()
    domains = domains_for(*urls)
    best: tuple[YoutubeDLCookieJar | None, str | None] = (None, None)
    best_count, warning = 0, None
    uploaded = file_jar(extra_file)
    if uploaded is not None:
        sub = jar_subset(uploaded, domains)
        if len(sub):
            best, best_count = (sub, "archivo"), len(sub)
    if not setting:
        return best[0], best[1], None
    names = AUTO_ORDER if setting == "auto" else (setting,)
    for name in names:
        try:
            jar = browser_jar(name, ttl=300.0)
        except (RuntimeError, ValueError) as exc:
            if setting != "auto":
                warning = f"{exc}. Se descargó sin tu sesión."
            continue
        sub = jar_subset(jar, domains) if jar is not None else None
        count = len(sub) if sub is not None else 0
        if count > best_count:
            best, best_count = (sub, name), count
    return best[0], best[1], warning


def save_jar(jar: YoutubeDLCookieJar, directory: Path, name: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.cookies.txt"
    jar.save(str(path), ignore_discard=True, ignore_expires=True)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def clear_cache() -> None:
    _cache.clear()
    _auto.update(at=0.0, name=None)


def cookies_for_url(jar: http.cookiejar.CookieJar | None, url: str) -> list[dict]:
    """Cookies del jar que corresponden al host de `url`, en el formato de Playwright."""
    host = (urlparse(url).hostname or "").lower()
    out = []
    for c in jar or []:
        domain = c.domain.lstrip(".").lower()
        if host == domain or host.endswith("." + domain):
            out.append({"name": c.name, "value": c.value or "", "domain": c.domain, "path": c.path or "/",
                        "secure": bool(c.secure), "expires": float(c.expires) if c.expires else -1})
    return out
