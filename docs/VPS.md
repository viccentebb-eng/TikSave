# TikSave en tu VPS (edición servidor)

TikSave corre en tu servidor como una página privada con contraseña y HTTPS. Lo abres desde cualquier
navegador (PC o celular), pegas enlaces y descargas los archivos a tu equipo cuando quieras.

## Qué necesitas

- Un VPS con Ubuntu 22.04/24.04 (o Debian 12), **2 GB de RAM** mínimo y el disco que vayas a llenar.
- Un dominio o subdominio (ej. `tiksave.midominio.com`) con un registro **A** apuntando a la IP del VPS.
- Puertos **80 y 443** abiertos en el firewall del proveedor.

## Instalación (10 minutos)

```bash
# 1. Docker (si no lo tienes)
curl -fsSL https://get.docker.com | sudo sh

# 2. Código
git clone https://github.com/viccentebb-eng/TikSave.git
cd TikSave/deploy/vps

# 3. Configuración
cp .env.example .env
nano .env        # DOMINIO, TIKSAVE_PASSWORD (mín. 10 caracteres) y, si usarás Claude, TIKSAVE_TOKEN

# 4. Arrancar (la primera vez tarda unos minutos en construir la imagen)
sudo docker compose up -d --build
```

Abre `https://tu-dominio`: Caddy pide el certificado HTTPS solo. Entra con tu contraseña.

Contraseña y token seguros: `openssl rand -base64 18` y `openssl rand -hex 24`.

## Cómo se usa

Es la misma interfaz que la versión de escritorio, con estas diferencias:

| Escritorio | VPS |
|---|---|
| «Abrir carpeta» / «Mostrar» | **«Descargar»**: baja el archivo a tu PC o celular |
| Lee la sesión de tu navegador (cookies) | No hay navegador tuyo en el servidor: sube tu **cookies.txt** (ver abajo) |
| Botón «Salir» | Cierra tu sesión (dura 30 días si no sales) |

Lo que sí funciona igual: cola de descargas, calidad, MP3, recortes, transcripciones, ficha para IA,
capturar páginas (con Chromium incluido), Biblioteca, convertir/comprimir, subir archivos, Diagnóstico.

## YouTube dice «confirma que no eres un bot»

YouTube y otras redes desconfían de las IP de centros de datos (VPS). Si ves ese aviso o el Diagnóstico
lo marca, dale tu sesión al servidor una sola vez:

1. En tu PC, con Firefox o Chrome donde ya iniciaste sesión, instala una extensión que exporte cookies en
   formato **Netscape / cookies.txt** (por ejemplo «cookies.txt» o «Get cookies.txt LOCALLY»).
2. Abre youtube.com (y las otras redes que uses) y exporta el archivo.
3. En TikSave → **Ajustes → Sesión por archivo (cookies.txt)** → «Subir cookies.txt».

TikSave usa solo las cookies del sitio que descargas, las guarda en el volumen privado del servidor y
puedes borrarlas con «Quitar». Si caducan, vuelve a exportarlas. Usa una cuenta secundaria si prefieres.

## Mantenimiento

- **yt-dlp se actualiza solo** cada vez que el contenedor arranca (una vez al día como máximo). También desde
  Ajustes → «Actualizar yt-dlp ahora»: el servidor se reinicia solo en unos segundos.
- Actualizar TikSave: `cd TikSave && git pull && cd deploy/vps && sudo docker compose up -d --build`
- Ver registros: `sudo docker compose logs -f tiksave`
- Copiar las descargas a tu PC: `scp -r usuario@vps:/var/lib/docker/volumes/vps_tiksave-data/_data/downloads .`
  (o usa la Biblioteca → Descargar).
- Imagen más ligera sin Chromium (sin capturas PDF/pantalla): en `docker-compose.yml`, bajo `build:`, agrega
  `args: { WITH_BROWSER: "0" }`.

## Usarlo desde Claude (MCP)

En tu PC, con el servidor MCP de TikSave (`install-mcp.bat`), define dos variables de entorno antes de abrir
Claude: `TIKSAVE_URL=https://tu-dominio` y `TIKSAVE_TOKEN=<el mismo token del .env>`.

## Seguridad

- Todo exige sesión (cookie firmada, HttpOnly, SameSite=Strict, Secure) o el token; cambiar la contraseña
  cierra todas las sesiones.
- 5 contraseñas equivocadas desde la misma IP bloquean el acceso 10 minutos.
- Solo se aceptan peticiones para tu dominio (`TIKSAVE_HOSTS`) y las escrituras deben venir de tu propia página.
- El contenedor de TikSave no publica puertos: solo Caddy (HTTPS) llega a él. Corre sin root.
- No se pueden descargar ni capturar direcciones internas del servidor (protección SSRF).
- Úsalo solo con contenido que tengas derecho a guardar.
