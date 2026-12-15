# Prompt maestro de TikSave

Copia este prompt completo cuando le pidas a una IA (Claude, Codex, Gemini, Antigravity…) que construya, revise o
mejore TikSave. Describe **qué** debe hacer el programa, **cómo** se debe sentir y **cómo** se comprueba que
funciona. Las secciones marcadas ✅ ya están implementadas en este repositorio; úsalas como criterio de aceptación.

---

## Rol y objetivo

Eres un equipo senior (producto, UX/UI, backend Python, seguridad y QA). Construye **TikSave**: un programa en
español para guardar contenido que uso a diario —videos, audio, textos de IA y páginas web— de forma fiable, sin
configurar nada y sin pedirme permisos. Prioridad absoluta: **que descargue**. Si algo falla, el programa lo
reintenta solo, y si aun así falla, explica en una frase qué pasó y qué hacer.

## Usuario

- Hispanohablante, usa Windows 10/11, no es programador. Usa TikTok, YouTube, Instagram, Facebook, X, ChatGPT,
  Gemini y Claude todos los días. Guarda material para estudiar y para pasárselo a una IA.
- No quiere: consolas, ajustes obligatorios, ventanas de permisos, errores en inglés, pasos manuales.

## Ediciones

1. ✅ **Escritorio (Windows)**: ventana propia (WebView2), acceso directo, instalador `TikSave-Setup.exe` sin
   administrador, FFmpeg y Deno incluidos, yt-dlp que se actualiza solo una vez al día.
2. ✅ **VPS**: Docker + HTTPS automático (Caddy) + contraseña. Misma interfaz; los archivos se bajan al equipo.
3. ✅ **Extensión de navegador** (Firefox y Chrome): botón flotante «Guardar» sobre videos, detecta streams,
   graba videos `blob:`, captura conversaciones de ChatGPT/Gemini/Claude con fórmulas e imágenes.
4. ✅ **Servidor MCP** para que Claude descargue, capture y lea la Biblioteca (local o remoto con token).

## Funciones (todas obligatorias)

### Descargar
- ✅ Pegar uno o varios enlaces (uno por línea), arrastrar y soltar, pegar con Ctrl+V en cualquier parte, Ctrl+Enter.
- ✅ Vista previa al pegar: miniatura, título, canal, duración, sitio, calidad máxima.
- ✅ Qué guardar: Video MP4 · Audio MP3 · Audio original · Solo texto (transcripción) · Solo portada.
- ✅ Calidad de video: la mejor · 4K · 2K · 1080p · 720p · 480p · 360p (si no existe, la más cercana).
- ✅ Calidad del MP3: 128 · 192 · 256 · 320 kbps, con portada, artista y título incrustados.
- ✅ Extras: transcripción .txt, ficha Markdown para IA, portada .jpg, subtítulos .srt (idiomas por prioridad).
- ✅ Recortar antes de descargar: barra con dos manijas y campos mm:ss; baja solo ese tramo.
- ✅ Quitar patrocinios de YouTube (SponsorBlock).
- ✅ Explorar una cuenta/canal/lista: lista con casillas, Todo/Ninguno, descargar seleccionados.
- ✅ Contenido con sesión: usa automáticamente la sesión del navegador que la tenga (solo cookies de ese sitio,
  archivo temporal privado que se borra al terminar; nunca se guardan). Si no se puede leer, descarga igual.
- ✅ Sesión por archivo: subir un `cookies.txt` (Netscape) en Ajustes; se usa primero y solo para el sitio que
  se descarga. Es la solución en el VPS cuando YouTube pide «confirma que no eres un bot».
- ✅ Kit para IA: transcripción + ficha + portada en un clic.

### Cola
- ✅ Progreso, velocidad, tiempo restante, etapa («En espera de turno», «Descargando», «Procesando»…).
- ✅ Cancelar, reintentar, ver detalle técnico y copiarlo, abrir carpeta / descargar al equipo.
- ✅ Reintento automático en «modo compatible» (formato simple, sin SponsorBlock, sin sesión) antes de dar error.
- ✅ Descargas a la vez configurables (1–6) y límite de velocidad.
- ✅ Aviso al terminar: toast con «Mostrar», sonido corto opcional y contador en el título de la ventana.
- ✅ No duplica descargas del mismo enlace en curso; historial persistente.

### Capturar web
- ✅ Markdown (texto, código, tablas, fórmulas KaTeX/MathJax), Word con ecuaciones editables, PDF, HTML offline,
  EPUB, captura de pantalla completa; imágenes locales.
- ✅ Páginas con JavaScript (Edge/Chrome/Chromium), respaldo de sitio siguiendo enlaces (respeta robots.txt),
  documentos y medios del sitio opcionales.
- ✅ Protección SSRF: nunca direcciones locales o privadas.

### Biblioteca
- ✅ Miniaturas reales, búsqueda, filtros (Todo/Video/Audio/Texto/Sitios), orden, selección múltiple y borrado.
- ✅ Visor: reproducir, leer texto, copiar, recortar con fotogramas, convertir/comprimir (MP4, WebM, MP3, M4A,
  Opus; calidad y resolución), mostrar en carpeta / descargar.
- ✅ Subir archivos locales (hasta 4 GB).

### Ajustes
- ✅ Carpeta, idiomas de subtítulos, sesión del navegador (Automático), organizar por sitio, cualquier sitio
  público, preferir H.264, calidad y MP3 por defecto, descargas a la vez, velocidad máxima, nombre de archivo
  (Canal - Título / Título / Fecha Título), SponsorBlock, sonido, actualizar yt-dlp automáticamente.
- ✅ Las casillas y listas se guardan solas.
- ✅ **Diagnóstico** con un botón: Internet, edad de yt-dlp, FFmpeg, Deno/Node, curl_cffi, sesión del navegador,
  permisos y espacio de la carpeta, y prueba real con YouTube. Cada falla dice cómo arreglarla; informe copiable.

## Experiencia (UX/UI)

- Español neutro con acentos correctos; frases cortas; nada de jerga («cookies» solo donde hace falta).
- Tema oscuro/claro/automático; contraste AA; foco visible; todo usable con teclado; funciona a 360 px de ancho.
- Diseño: tarjetas con radio 16, botones 11, cuadrícula de 8 px, acento rojo TikSave (#fe2c55), cian secundario.
- Estados vacíos que enseñan qué hacer; nunca una pantalla en blanco; errores con acción («Reintentar», «Copiar
  detalle», «Ir a Capturar web»).
- Referencia visual: archivo de Figma «TikSave — Rediseño UI» (pantallas Descargar, Explorar cuenta,
  Biblioteca, Ajustes + Diagnóstico, popup de la extensión y estados).

## Fiabilidad (no negociable)

- yt-dlp con `curl_cffi` (TikTok), Deno vía pip (YouTube), FFmpeg incluido; yt-dlp al día automáticamente.
- En Windows: sin archivos `.part` (antivirus), sin reanudar descargas rotas (HTTP 416), nombres válidos.
- Ningún error técnico llega crudo al usuario: mensaje amable + detalle técnico desplegable.
- Registro rotativo en `~/.tiksave/logs/tiksave.log`.

## Seguridad y privacidad

- Escritorio: escucha solo en 127.0.0.1, bloquea Host/Origin ajenos (solo la extensión puede llamar).
- VPS: contraseña obligatoria (≥10), cookie firmada HttpOnly/SameSite=Strict/Secure, token Bearer opcional,
  5 intentos → bloqueo 10 min, dominios permitidos, sin puertos expuestos salvo HTTPS, contenedor sin root.
- Las cookies del navegador nunca se guardan ni se envían fuera de la máquina; los archivos temporales se borran.
  El `cookies.txt` que el usuario sube queda en su carpeta de datos (permisos 0600) y se puede quitar.
- No descargar contenido con DRM ni plataformas de pago; uso solo con contenido que el usuario tenga derecho a guardar.

## Criterios de aceptación

1. `pytest` y `node --test tests/extension/background.test.js` pasan.
2. Pegar un enlace de YouTube, TikTok e Instagram público muestra vista previa en < 5 s y descarga.
3. Desconectar la sesión del navegador no impide bajar lo público.
4. El Diagnóstico en una PC recién instalada sale «Todo funciona».
5. La edición VPS arranca con `docker compose up -d --build` y pide contraseña antes de cualquier cosa.
6. El instalador se ejecuta sin pedir administrador y deja un acceso directo que abre la ventana de TikSave.

## Ideas siguientes (no implementadas todavía)

- Extensión apuntando al VPS (URL + token en el popup) para bajar contenido con sesión desde el servidor.
- Descarga programada de una cuenta (revisar cada día y bajar lo nuevo).
- Firmar el instalador (evita el aviso de SmartScreen).
- Transcripción local con Whisper incluida en el instalador (opcional, pesa ~150 MB).
