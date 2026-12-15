# TikSave

Herramienta local para **guardar contenido de internet** sin anuncios ni servidores de terceros:

- **Descargar** videos de TikTok, YouTube, Instagram, X, Facebook, Reddit, Vimeo, Twitch, Pinterest y cualquier otro sitio público que yt-dlp entienda, como MP4, MP3 o audio original.
- **Texto para IA**: transcripción + una *ficha Markdown* (autor, fecha, estadísticas, descripción, transcripción) lista para pegar en Claude o ChatGPT gastando muy pocos tokens.
- **Capturar webs**: cualquier página pública a Markdown limpio, HTML offline (un solo archivo con imágenes y CSS), captura de pantalla completa (PNG) o PDF; opcionalmente sigue los enlaces del mismo sitio.
- **Lotes y perfiles**: pega muchos enlaces a la vez o carga los últimos N videos de un perfil.
- **Biblioteca** integrada con visor (video, audio, texto, imágenes), búsqueda y borrado.
- **Cola con progreso**, cancelar, reintentar e historial que sobrevive al cerrar la app.
- **Extensión para Firefox/Chrome:** botón flotante *Guardar* sobre cualquier video que estés viendo, detector de videos/streams de la pestaña, y captura de páginas y chats con tu sesión.
- **Recorte** de videos (slider) al descargar o sobre lo ya guardado; metadatos y portada incrustados en el MP3.
- **Opciones de descarga:** calidad (hasta 4K o 360p para ahorrar), MP3 de 128 a 320 kbps, quitar patrocinios de YouTube
  (SponsorBlock), cuántas descargas a la vez, límite de velocidad y cómo se nombran los archivos.
- **Diagnóstico** (Ajustes): revisa Internet, yt-dlp, FFmpeg, Deno, tu sesión y la carpeta, prueba YouTube de verdad y
  te dice cómo arreglar lo que falle; «Copiar informe» para pedir ayuda. yt-dlp se actualiza solo una vez al día.

Todo corre en `127.0.0.1`. Los archivos se guardan en `Descargas/TikSave` (descargas) y `Descargas/TikSave/Sitios` (capturas).

## Instalador para Windows (recomendado)

Baja `TikSave-Setup-X.Y.Z.exe` de la página de [Releases](https://github.com/viccentebb-eng/TikSave/releases),
ábrelo y pulsa **Siguiente**: no pide permisos de administrador, no necesita Python y ya trae FFmpeg y Deno. Crea el
acceso directo **TikSave** en el menú Inicio (y, si quieres, en el escritorio). Para actualizar, instala el Setup
nuevo encima. Guía paso a paso, desinstalación y cómo se construye el instalador (`installer/build-windows.ps1` +
Inno Setup, o el flujo *Instalador Windows* de GitHub Actions): [docs/INSTALAR-WINDOWS.md](docs/INSTALAR-WINDOWS.md).

## Edición VPS (tu propio servidor)

TikSave también corre en un VPS con Docker, HTTPS automático (Caddy) y contraseña: lo abres desde cualquier navegador,
también el del celular, y bajas los archivos a tu equipo con «Descargar». Instalación en 10 minutos:
[docs/VPS.md](docs/VPS.md).

```bash
git clone https://github.com/viccentebb-eng/TikSave.git && cd TikSave/deploy/vps
cp .env.example .env && nano .env      # DOMINIO y TIKSAVE_PASSWORD
sudo docker compose up -d --build
```

## Instalar y usar desde el código (Windows)

```powershell
git clone https://github.com/viccentebb-eng/TikSave.git
cd TikSave
.\install-windows.bat    # una sola vez: instala todo y crea los accesos directos
```

Abre **TikSave** desde el acceso directo del Escritorio o del menú Inicio (o con `TikSave.bat`): se abre en su propia
ventana, sin navegador y sin consola. Al cerrar la ventana se cierra TikSave. Si tu Windows no tiene el componente de
ventana (Edge WebView2, viene con Windows 10/11), TikSave abre el navegador como antes.

`run-windows.bat` sigue disponible: arranca TikSave con la consola visible, útil para ver errores.

Si una descarga falla, en la cola pulsa **Ver detalle técnico → Copiar detalle**: es el mensaje completo para pedir
ayuda. Los errores también quedan en `%USERPROFILE%\.tiksave\logs\tiksave.log`.

La instalación incluye `curl_cffi`, **imprescindible para TikTok** (sin él TikTok bloquea al extractor con
"Unexpected response from webpage request"). Si algún día deja de funcionar, abre **Ajustes → Actualizar yt-dlp**.

Requisitos opcionales:

| Función | Necesita |
|---|---|
| MP3, subtítulos SRT, portadas JPG | FFmpeg (el instalador intenta ponerlo con `winget`) |
| Captura de pantalla, PDF, páginas hechas con JavaScript | Microsoft Edge o Google Chrome (ya instalados en Windows) |
| Transcribir videos **sin subtítulos** | `pip install faster-whisper` (modelo local, sin nube; `TIKSAVE_WHISPER_MODEL=small` para más precisión) |

## Usar TikSave desde Claude (MCP)

TikSave incluye un servidor MCP para que Claude descargue, capture y lea tu Biblioteca por ti:

- **Claude Desktop:** ejecuta `install-mcp.bat` y reinicia Claude Desktop (ciérralo también desde la bandeja).
  Agrega `tiksave` a `%APPDATA%\Claude\claude_desktop_config.json` y guarda una copia del archivo anterior.
- **Claude Code:** `claude mcp add tiksave -e PYTHONPATH=<carpeta de TikSave> -- <carpeta>\.venv\Scripts\python.exe -m app.mcp_server`

Herramientas: `tiksave_download`, `tiksave_wait`, `tiksave_explore`, `tiksave_capture`, `tiksave_library`,
`tiksave_read_text` (lee fichas, transcripciones y capturas), `tiksave_convert`, `tiksave_trim`, `tiksave_jobs`,
`tiksave_status`. Si TikSave no está abierto, el servidor MCP lo arranca en segundo plano. Ejemplo: *"Baja este TikTok
con su transcripción y resúmemelo"*.

## Extensión (Firefox o Chrome)

1. Inicia TikSave.
2. Firefox: `about:debugging` → *Este Firefox* → *Cargar complemento temporal* → `extension/manifest.json`.
   Chrome/Edge: `chrome://extensions` → *Modo desarrollador* → *Cargar descomprimida* → carpeta `extension`.
3. Abre el icono de TikSave y pulsa **Activar en todos los sitios** (permiso opcional que el navegador te pide una vez).
   Recarga la pestaña del video.

Qué hace:

- **Botón flotante:** al pasar el mouse sobre un video aparece *Guardar* con un menú: Video MP4, *Desde aquí hasta el final*
  (usa el minuto en el que estás), Solo audio MP3 y Kit para IA. Muestra el progreso en el mismo botón.
  En feeds (TikTok, Instagram, X…) detecta el enlace del video concreto sobre el que estás.
- **Detector de streams:** en sitios que no son de la lista, el icono muestra un contador con los videos y streams
  (`.m3u8`, `.mpd`, `.mp4`) que cargó la página; desde el popup los guardas con MP4/MP3. TikSave envía el `Referer` de la
  página, que muchos CDN exigen.
- **Capturar esta página:** guarda lo que ves ahora (con tu sesión) como Markdown, Word, PDF o HTML; sirve para ChatGPT
  y Gemini, con fórmulas, código e imágenes.

- **Tu sesión:** al descargar, la extensión adjunta las cookies del sitio (interruptor *Usar mi sesión* en el popup), así que
  funcionan videos de cuentas, miembros o contenido con login.
- **Grabar mientras se reproduce:** para videos `blob:` que no se pueden bajar de otra forma, el menú del botón flotante tiene
  *Grabar mientras se reproduce* / *Grabar desde el inicio*. Graba en tiempo real (dura lo que dura el video, hay que dejarlo
  reproducir), envía el video a TikSave en trozos y lo guarda como MP4. Sale en la cola como *Grabación*.

Límites: no descarga ni graba contenido con DRM (Netflix, Disney+…: la grabación sale en negro); en Chrome/Edge para Windows la
lectura directa de cookies del navegador puede fallar por el cifrado, por eso la extensión las envía ella misma.

## Variables de entorno

`TIKSAVE_PORT` (8173) · `TIKSAVE_DOWNLOAD_DIR` · `TIKSAVE_HOME` (ajustes e historial, por defecto `~/.tiksave`) ·
`TIKSAVE_BROWSER` (ruta a un navegador Chromium para las capturas) · `TIKSAVE_ALLOW_PRIVATE=1` (permitir capturar direcciones locales).
Edición VPS: `TIKSAVE_MODE=server` · `TIKSAVE_PASSWORD` · `TIKSAVE_TOKEN` · `TIKSAVE_HOSTS` (ver [docs/VPS.md](docs/VPS.md)).
MCP contra un VPS: `TIKSAVE_URL` y `TIKSAVE_TOKEN`.

## Desarrollo

```bash
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m app.main
pytest
```

## Seguridad y alcance

- El servidor solo acepta peticiones de la propia interfaz y de la extensión (comprueba `Host` y `Origin`), así que otra web abierta en tu navegador no puede ordenarle nada.
- El capturador bloquea direcciones locales/privadas (SSRF), valida cada redirección, limita tamaños y respeta `robots.txt` al seguir enlaces.
- **Tu sesión (cookies):** para videos y páginas que exigen login, TikSave puede usar tus cookies de dos maneras: leyéndolas de
  tu navegador (Ajustes → *Usar mis cookies*, ideal con Firefox) o recibiéndolas de la extensión por 127.0.0.1 solo para ese
  trabajo. Viajan únicamente a tu propia computadora, se escriben en un archivo temporal privado que se borra al terminar y nunca
  van al historial ni a los ajustes. Se desactivan en el popup de la extensión o dejando el ajuste en *No usar cookies*.
- **Sesión por archivo (`cookies.txt`):** en Ajustes puedes subir un `cookies.txt` exportado de tu navegador. Se guarda
  solo en tu carpeta de datos (permisos privados), se usa únicamente para el sitio que descargas y lo quitas con un clic.
  Es la solución cuando YouTube pide «confirma que no eres un bot» (pasa sobre todo en un VPS).
- En la edición VPS todo exige contraseña o token, y las páginas HTML guardadas se abren aisladas (sin scripts).
- Úsalo únicamente con contenido que tengas derecho a guardar.

## Licencia

MIT.
