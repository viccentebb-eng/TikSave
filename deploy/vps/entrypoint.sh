#!/bin/sh
# Antes de cargar el motor: actualiza yt-dlp si toca (una vez al dia). Sin internet arranca igual.
set -e
python -m app.updater || echo "No se pudo revisar yt-dlp; se usa la version instalada."
exec python -m app.main
