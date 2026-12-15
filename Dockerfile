# TikSave - edicion VPS (servidor privado con contraseña). Ver docs/VPS.md
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TIKSAVE_MODE=server TIKSAVE_HOME=/data/home TIKSAVE_DOWNLOAD_DIR=/data/downloads \
    TIKSAVE_PORT=8173 PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers PATH=/opt/venv/bin:$PATH

# FFmpeg: MP3, unir audio+video, recortes y conversiones. tini: apaga limpio el proceso.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg ca-certificates tini \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 1000 tiksave \
 && mkdir -p /app /data/home /data/downloads /opt/venv /opt/pw-browsers \
 && chown -R tiksave:tiksave /app /data /opt/venv /opt/pw-browsers

COPY deploy/vps/entrypoint.sh /entrypoint.sh
RUN chmod 755 /entrypoint.sh

# El entorno de Python es del usuario de la app: asi TikSave puede actualizar yt-dlp sin ser root.
USER tiksave
WORKDIR /app
RUN python -m venv /opt/venv
COPY --chown=tiksave:tiksave requirements.txt .
RUN pip install -r requirements.txt

# Chromium para capturas de pantalla, PDF y paginas con JavaScript (quitalo con --build-arg WITH_BROWSER=0).
ARG WITH_BROWSER=1
USER root
RUN if [ "$WITH_BROWSER" = "1" ]; then /opt/venv/bin/python -m playwright install-deps chromium && rm -rf /var/lib/apt/lists/*; fi
USER tiksave
RUN if [ "$WITH_BROWSER" = "1" ]; then python -m playwright install chromium; fi

COPY --chown=tiksave:tiksave app ./app

VOLUME ["/data"]
EXPOSE 8173
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8173/healthz', timeout=4).status == 200 else 1)"
ENTRYPOINT ["/usr/bin/tini", "--", "/entrypoint.sh"]
