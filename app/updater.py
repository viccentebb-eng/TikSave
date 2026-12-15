"""Mantiene yt-dlp al día: los sitios (sobre todo YouTube y TikTok) cambian seguido y una versión vieja deja de
descargar. Se revisa como mucho una vez al día, ANTES de cargar yt-dlp, para que la versión nueva se use ya.

Uso manual: python -m app.updater   (lo llama también la ventana de TikSave al abrirse)
"""
from __future__ import annotations

import importlib
import json
import subprocess
import sys
import time
from datetime import date
from importlib import metadata
from pathlib import Path

CHECK_EVERY = 20 * 3600  # segundos entre revisiones
YTDLP = "yt-dlp[default,curl-cffi]"


def installed_version(package: str = "yt-dlp") -> str | None:
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return None


def version_age_days(version: str | None, today: date | None = None) -> int | None:
    """'2026.12.12' -> días desde esa fecha (las versiones de yt-dlp son fechas)."""
    try:
        y, m, d = (int(p) for p in (version or "").split(".")[:3])
        return ((today or date.today()) - date(y, m, d)).days
    except (TypeError, ValueError):
        return None


def _stamp(home: Path) -> Path:
    return home / "ytdlp-update.json"


def due(home: Path, now: float | None = None) -> bool:
    try:
        last = float(json.loads(_stamp(home).read_text(encoding="utf-8")).get("checked_at", 0))
    except (OSError, ValueError, AttributeError):
        last = 0.0
    return (now or time.time()) - last >= CHECK_EVERY


def _pip(args: list[str], timeout: int) -> tuple[bool, list[str]]:
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", *args]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return proc.returncode == 0, (proc.stdout + proc.stderr).strip().splitlines()[-3:]
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, [str(exc)[:200]]


def update(timeout: int = 240) -> dict:
    """pip install -U de yt-dlp. Solo cambia lo necesario; sin internet falla rápido y sin romper nada.

    También instala Deno (el intérprete que YouTube exige) si falta; no se actualiza a diario porque pesa."""
    before = installed_version()
    ok, tail = _pip(["-U", "--upgrade-strategy", "only-if-needed", YTDLP], timeout)
    if installed_version("deno") is None:
        _pip(["deno"], timeout)  # opcional: si falla, yt-dlp usa Node o Deno del sistema
    importlib.invalidate_caches()
    after = installed_version()
    text = "\n".join(tail)
    changed = bool(after and after != before) or ("Successfully installed" in text and "yt-dlp" in text)
    return {"ok": ok, "before": before, "after": after, "changed": changed, "output": text}


def maybe_update(home: Path, enabled: bool = True, force: bool = False) -> dict | None:
    """Actualiza si toca (una vez al día). Devuelve el resultado o None si no hizo falta revisar."""
    if not enabled and not force:
        return None
    if not force and not due(home):
        return None
    result = update()
    try:
        home.mkdir(parents=True, exist_ok=True)
        _stamp(home).write_text(json.dumps({"checked_at": time.time(), **result}, ensure_ascii=False),
                                encoding="utf-8")
    except OSError:
        pass
    return result


def auto_update_enabled(home: Path) -> bool:
    """Lee el ajuste sin cargar el resto de la app (que importaría yt-dlp antes de tiempo)."""
    try:
        return bool(json.loads((home / "settings.json").read_text(encoding="utf-8")).get("auto_update_ytdlp", True))
    except (OSError, ValueError, AttributeError):
        return True


def summary(result: dict | None, current: str | None = None) -> str:
    """Una línea en español para la consola (run-windows.ps1, Docker)."""
    if result is None:
        return f"yt-dlp {current or '?'}: revisado hace poco (se revisa una vez al día)."
    if not result.get("ok"):
        last = (result.get("output") or "").splitlines()[-1:] or [""]
        return (f"No se pudo actualizar yt-dlp (¿sin Internet?); se usa la versión {result.get('before') or '?'}. "
                f"{last[0][:160]}").strip()
    if result.get("changed"):
        return f"yt-dlp actualizado: {result.get('before') or '?'} -> {result.get('after') or '?'}."
    return f"yt-dlp {result.get('after') or '?'} ya está al día."


if __name__ == "__main__":
    from app.config import app_home

    home = app_home()
    force, enabled = "--force" in sys.argv, auto_update_enabled(home)
    if not enabled and not force:
        print(f"yt-dlp {installed_version() or '?'}: actualización automática desactivada en Ajustes.")
    else:
        print(summary(maybe_update(home, enabled=enabled, force=force), installed_version()))
