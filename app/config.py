"""Ajustes persistentes de TikSave (~/.tiksave/settings.json)."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from pydantic import BaseModel, Field, field_validator


def app_home() -> Path:
    configured = os.getenv("TIKSAVE_HOME")
    home = Path(configured).expanduser() if configured else Path.home() / ".tiksave"
    home.mkdir(parents=True, exist_ok=True)
    return home


def default_download_dir() -> Path:
    configured = os.getenv("TIKSAVE_DOWNLOAD_DIR")
    if configured:
        return Path(configured).expanduser().resolve()
    return (Path.home() / "Downloads" / "TikSave").resolve()


class Settings(BaseModel):
    download_dir: str = ""
    subtitle_langs: list[str] = Field(default_factory=lambda: ["es", "en"])
    organize_by_site: bool = True
    prefer_h264: bool = False
    cookies_browser: str = "auto"  # auto (por defecto) | "" = no usar | firefox, chrome, edge...
    allow_other_sites: bool = True  # descargar de cualquier sitio publico que yt-dlp entienda
    video_quality: str = "best"  # best | 2160 | 1440 | 1080 | 720 | 480 | 360 (altura maxima)
    audio_bitrate: int = 192  # kbps del MP3
    max_concurrent: int = Field(default=3, ge=1, le=6)  # descargas a la vez
    rate_limit_kb: int = Field(default=0, ge=0, le=1_000_000)  # KB/s por descarga; 0 = sin limite
    filename_template: str = "canal_titulo"  # canal_titulo | titulo | fecha_titulo
    sponsorblock: bool = False  # YouTube: quitar patrocinios/autopromocion
    notify_sound: bool = True  # sonido y aviso al terminar
    auto_update_ytdlp: bool = True  # buscar version nueva de yt-dlp al abrir (una vez al dia)

    @field_validator("video_quality")
    @classmethod
    def _quality(cls, value: str) -> str:
        value = str(value or "best").strip().lower().removesuffix("p")
        if value not in ("best", "2160", "1440", "1080", "720", "480", "360"):
            raise ValueError("Calidad inválida.")
        return value

    @field_validator("audio_bitrate")
    @classmethod
    def _bitrate(cls, value: int) -> int:
        if int(value) not in (128, 192, 256, 320):
            raise ValueError("Calidad de audio inválida (128, 192, 256 o 320 kbps).")
        return int(value)

    @field_validator("filename_template")
    @classmethod
    def _template(cls, value: str) -> str:
        if value not in ("canal_titulo", "titulo", "fecha_titulo"):
            raise ValueError("Formato de nombre inválido.")
        return value

    @field_validator("cookies_browser")
    @classmethod
    def _browser(cls, value: str) -> str:
        value = (value or "").strip().lower()
        if value and value not in ("auto", "firefox", "chrome", "edge", "brave", "chromium", "opera", "vivaldi", "safari"):
            raise ValueError("Navegador no soportado para leer cookies.")
        return value

    @field_validator("subtitle_langs")
    @classmethod
    def _langs(cls, value: list[str]) -> list[str]:
        cleaned = [v.strip() for v in value if v and v.strip()]
        return cleaned[:6] or ["es", "en"]


class SettingsStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or app_home() / "settings.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._settings = self._load()
        if not self._settings.download_dir:
            self._settings.download_dir = str(default_download_dir())
        elif os.getenv("TIKSAVE_DOWNLOAD_DIR"):
            self._settings.download_dir = str(default_download_dir())
        Path(self._settings.download_dir).mkdir(parents=True, exist_ok=True)

    def _load(self) -> Settings:
        try:
            return Settings(**json.loads(self.path.read_text(encoding="utf-8")))
        except Exception:
            return Settings()

    @property
    def value(self) -> Settings:
        with self._lock:
            return self._settings.model_copy(deep=True)

    @property
    def download_dir(self) -> Path:
        return Path(self.value.download_dir)

    def update(self, changes: dict) -> Settings:
        with self._lock:
            merged = {**self._settings.model_dump(), **{k: v for k, v in changes.items() if v is not None}}
            new = Settings(**merged)
            target = Path(new.download_dir).expanduser()
            target.mkdir(parents=True, exist_ok=True)
            new.download_dir = str(target.resolve())
            self._settings = new
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(new.model_dump_json(indent=2), encoding="utf-8")
            tmp.replace(self.path)
            return new.model_copy(deep=True)
