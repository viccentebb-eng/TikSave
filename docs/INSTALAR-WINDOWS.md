# Instalar TikSave en Windows

Esta guía es para instalar TikSave como cualquier otro programa: bajas un archivo, le das doble clic, pulsas
**Siguiente** y listo. No hace falta saber de programación, ni instalar Python, ni tener permisos de administrador.

Necesitas Windows 10 u 11 de 64 bits, conexión a internet y alrededor de 1 GB libre en el disco.

## 1. Descargar el instalador

1. Entra en la página de versiones de TikSave: <https://github.com/viccentebb-eng/TikSave/releases>
2. En la versión más reciente (la de arriba), busca la sección **Assets** y haz clic en
   **`TikSave-Setup-X.Y.Z.exe`** (X.Y.Z es el número de versión, por ejemplo `TikSave-Setup-0.8.0.exe`).
3. El archivo se guarda en tu carpeta **Descargas**. Pesa unos cientos de MB: puede tardar un poco.

> **¿Te pasaron una versión de prueba?** Se baja desde la pestaña **Actions** del proyecto: abre la ejecución más
> reciente de **Instalador Windows** que tenga una marca verde y, abajo del todo, en **Artifacts**, haz clic en
> **TikSave-Setup**. Para esto necesitas haber iniciado sesión en GitHub. Se baja un `.zip`: ábrelo y saca
> el archivo `TikSave-Setup-....exe` que trae dentro.

## 2. Instalar

1. Haz doble clic en `TikSave-Setup-....exe`.
2. Es posible que Windows muestre una ventana azul que dice **"Windows protegió su PC"**. Aparece porque el
   instalador no tiene firma digital (un certificado de pago que tienen los programas comerciales), no porque
   tenga un virus. Haz clic en **Más información** y luego en **Ejecutar de todas formas**.
3. El instalador está en español. Deja marcada la casilla **Crear un acceso directo en el escritorio** si
   lo quieres ahí también, y pulsa **Siguiente** e **Instalar**.
4. Al final deja marcada la casilla **Iniciar TikSave** y pulsa **Finalizar**.

Windows **no te pedirá permisos de administrador**: TikSave se instala solo para tu usuario.

A partir de ahora abres TikSave como cualquier otro programa:

- **Menú Inicio → TikSave**, o
- el icono **TikSave** del escritorio.

Se abre en su propia ventana. Al cerrarla se cierra TikSave.

## ¿Dónde queda cada cosa?

| Qué | Dónde |
|---|---|
| El programa | `C:\Users\TU_USUARIO\AppData\Local\Programs\TikSave` (escribe `%LOCALAPPDATA%\Programs\TikSave` en la barra del Explorador para llegar) |
| Tus descargas | **Descargas\TikSave** (las páginas capturadas, en `Descargas\TikSave\Sitios`) |
| Ajustes, historial y registros de errores | `C:\Users\TU_USUARIO\.tiksave` |
| La extensión para Firefox/Chrome | la carpeta `extension` dentro de la carpeta del programa |

El instalador ya trae todo lo necesario: Python, FFmpeg (para MP3, recortes y video en alta calidad), Deno (lo
que YouTube exige) y las demás piezas. Para capturas de pantalla y PDF de páginas usa el Microsoft Edge que ya
viene con Windows.

## Actualizar

- **El motor de descargas (yt-dlp) se actualiza solo**, como mucho una vez al día al abrir TikSave. Si una
  descarga deja de funcionar, también puedes ir a **Ajustes → Actualizar yt-dlp**.
- **Para una versión nueva de TikSave**, baja el nuevo `TikSave-Setup-....exe` (paso 1) e instálalo encima
  (paso 2). No hace falta desinstalar antes. Si TikSave está abierto, el instalador lo cierra. Se conservan tus
  descargas, tus ajustes y tu historial.

## Desinstalar

1. Abre **Configuración → Aplicaciones → Aplicaciones instaladas** (en Windows 10: **Configuración →
   Aplicaciones**).
2. Busca **TikSave**, pulsa los tres puntos (o sobre el nombre) y elige **Desinstalar**.

Se borra el programa y sus accesos directos. **Tus descargas (Descargas\TikSave) y tus ajustes
(`C:\Users\TU_USUARIO\.tiksave`) no se borran.** Si quieres quitarlos también, borra esas dos carpetas a mano.

## Si algo no funciona

- **No se abre la ventana o se cierra sola:** abre **Menú Inicio → TikSave (consola de diagnóstico)**. Es el mismo
  TikSave, pero abre tu navegador y deja una ventana negra con los mensajes. Si sale un error, cópialo (o
  sácale una foto) para pedir ayuda.
- **Falla una descarga:** en la cola pulsa **Ver detalle técnico → Copiar detalle**. Los errores también quedan en
  `C:\Users\TU_USUARIO\.tiksave\logs\tiksave.log`.
- **El antivirus avisa o borra algo:** pasa a veces con programas nuevos sin firma digital. Puedes volver a
  instalar y, si tu antivirus lo permite, marcar la carpeta del programa como confiable.
- **Antes usabas TikSave con `install-windows.bat`:** el instalador reemplaza los accesos directos *TikSave*
  del menú Inicio y del escritorio por los nuevos. La carpeta vieja (donde hiciste `git clone`) ya no se usa;
  puedes borrarla. Tus descargas y ajustes no estaban ahí, así que no se pierden.

---

## Para desarrolladores: cómo se construye el instalador

### Con GitHub Actions (recomendado)

El flujo `.github/workflows/windows-installer.yml` corre en `windows-latest`:

- a mano, desde **Actions → Instalador Windows → Run workflow**;
- en cada push a una rama `claude/**` que cambie `app/`, `installer/` o `requirements.txt`;
- al subir una etiqueta `v*`.

Construye el instalador, lo sube como artefacto **TikSave-Setup** y luego lo prueba en Windows: lo instala en
silencio para el usuario (sin administrador; comprueba que se registra en HKCU), arranca el servidor con un PATH
mínimo y revisa `/api/health` (FFmpeg y Deno disponibles), ejecuta el actualizador de yt-dlp, hace una descarga
real (paso que puede fallar sin romper la construcción porque depende de un sitio externo), vuelve a instalar con
TikSave abierto y desinstala, comprobando que `~/.tiksave` y las descargas siguen ahí.

Para publicar una versión: cambia `__version__` en `app/__init__.py` (por ejemplo `0.9.0`), haz commit y sube la
etiqueta con el **mismo** número:

```bash
git tag v0.9.0
git push origin v0.9.0
```

El flujo crea la Release con `TikSave-Setup-0.9.0.exe`. Si la etiqueta y `__version__` no coinciden, falla a
propósito.

### En tu PC con Windows

Necesitas Windows 10/11, PowerShell 5.1 (viene con Windows), internet e
[Inno Setup 6.3 o superior](https://jrsoftware.org/isdl.php) (o `choco install innosetup -y`). No hace falta
tener Python instalado. Desde la raíz del repositorio:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File installer\build-windows.ps1
```

El resultado queda en `installer\dist\TikSave-Setup-<versión>.exe`. Opciones:
`-SkipInstaller` (solo arma y prueba `installer\build\TikSave`, sin Inno Setup), `-Clean` (vuelve a descargar
todo), `-IsccPath <ruta>` (otra ubicación de `ISCC.exe`).

El script:

1. Descarga a `installer\build\downloads` el Python **3.12.10** embebible oficial (verificado con SHA256),
   `get-pip.py` y FFmpeg estático (gyan.dev *release essentials*; si falla, FFmpeg-Builds de GitHub).
2. Arma `installer\build\TikSave` copiando `app\`, `extension\`, `README.md`, `LICENSE` y `requirements.txt`
   (sin `__pycache__`, `tests` ni `.git`).
3. Reescribe `python\python312._pth` (rutas `python312.zip`, `.`, `Lib\site-packages`, `..` e `import site`) para
   que funcionen pip y site-packages y para que `python -m app.desktop` encuentre el paquete `app` de la carpeta
   de arriba. Instala pip con `get-pip.py` y luego `requirements.txt` con pip **dentro** de ese Python, así el
   actualizador de yt-dlp (`sys.executable -m pip install -U ...`) sigue funcionando una vez instalado. No se usa
   PyInstaller por eso mismo. `proxy_tools` (dependencia de pywebview) solo existe como código fuente: se compila
   con setuptools y `--no-build-isolation` porque el Python embebible ignora `PYTHONPATH`.
4. Prueba el resultado desde otra carpeta: `import app.main, yt_dlp, webview, curl_cffi, deno` (y que `app` se
   cargue desde la carpeta armada), `pip --version`, `deno --version`, `ffmpeg -version`, `ffprobe -version` y que
   FFmpeg tenga el codificador MP3.
5. Compila `installer\TikSave.iss` con `ISCC.exe /DMyAppVersion=<versión de app/__init__.py>`.

Estructura instalada (`%LOCALAPPDATA%\Programs\TikSave`, igual que `installer\build\TikSave`):

```
TikSave\
  app\                    código (paquete "app")
  bin\                    ffmpeg.exe, ffprobe.exe (+ licencia de FFmpeg); app\__init__.py lo antepone al PATH
  extension\              extensión para Firefox/Chrome
  python\                 Python 3.12 embebible: python.exe, pythonw.exe, Lib\site-packages, Scripts\deno.exe
  TikSave-consola.cmd     consola de diagnóstico (python.exe -m app.updater y luego -m app.main)
  README.md, LICENSE, requirements.txt
  unins000.exe            desinstalador
```

Accesos directos: **TikSave** → `python\pythonw.exe -m app.desktop` (carpeta de trabajo: la de TikSave, icono
`app\static\tiksave.ico`), en el menú Inicio y, si se elige, en el escritorio; **TikSave (consola de diagnóstico)**
→ `TikSave-consola.cmd`. Al actualizar, el instalador cierra los procesos que corren desde esa carpeta y
reemplaza `app\`, `bin\`, `extension\` y `python\` enteras. El desinstalador borra esas carpetas (incluido lo que pip
haya actualizado) pero nunca `Descargas\TikSave` ni `~\.tiksave`.

Servidor MCP para Claude con la versión instalada: el comando es
`%LOCALAPPDATA%\Programs\TikSave\python\python.exe` con los argumentos `-m app.mcp_server` (no hace falta
`PYTHONPATH`: el archivo `._pth` ya incluye la carpeta de TikSave).
