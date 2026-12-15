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


def jar_for_setting(setting: str, url: str | None = None) -> YoutubeDLCookieJar | None:
    """Cookies segun el ajuste. 'auto' nunca falla: si no hay sesion disponible devuelve None."""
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


def session_jar(setting: str, *urls: str | None) -> tuple[YoutubeDLCookieJar | None, str | None, str | None]:
    """Cookies del navegador para estas URLs -> (jar, navegador, aviso). Nunca lanza error.

    "auto": revisa todos los navegadores y usa el que tenga mas cookies de ese sitio (sin cookies -> se baja sin
    sesion). Navegador concreto: si no se puede leer, se baja sin sesion y se devuelve un aviso."""
    setting = (setting or "").strip().lower()
    if not setting:
        return None, None, None
    domains = domains_for(*urls)
    names = AUTO_ORDER if setting == "auto" else (setting,)
    best: tuple[YoutubeDLCookieJar | None, str | None] = (None, None)
    best_count, warning = 0, None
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
