import os as _os
from pathlib import Path as _Path

__version__ = "0.8.0"

# Versión instalable: FFmpeg viaja en <carpeta de TikSave>\bin. Se antepone al PATH para que yt-dlp y la app lo usen.
_BIN = _Path(__file__).resolve().parents[1] / "bin"
if _BIN.is_dir() and str(_BIN) not in _os.environ.get("PATH", "").split(_os.pathsep):
    _os.environ["PATH"] = str(_BIN) + _os.pathsep + _os.environ.get("PATH", "")
