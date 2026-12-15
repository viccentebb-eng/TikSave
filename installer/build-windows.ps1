<#
.SYNOPSIS
    Construye el instalador de Windows de TikSave: installer\dist\TikSave-Setup-<version>.exe

.DESCRIPTION
    Ejecutar en Windows 10/11 (PowerShell 5.1 o superior), desde la raiz del repositorio:

        powershell -NoProfile -ExecutionPolicy Bypass -File installer\build-windows.ps1

    Que hace:
      1. Descarga (y guarda en installer\build\downloads) Python 3.12 embebible, get-pip.py y FFmpeg.
      2. Arma installer\build\TikSave con la misma estructura que tendra la carpeta instalada:
             TikSave\app\                  codigo de TikSave (paquete Python "app")
             TikSave\extension\            extension para Firefox/Chrome
             TikSave\bin\                  ffmpeg.exe y ffprobe.exe (app\__init__.py antepone esta carpeta al PATH)
             TikSave\python\               Python embebible + dependencias + pip (yt-dlp se actualiza solo con pip)
             TikSave\TikSave-consola.cmd   TikSave con consola visible, para diagnosticar problemas
      3. Instala requirements.txt dentro de ese Python y comprueba que todo carga.
      4. Compila installer\TikSave.iss con Inno Setup 6.3+ (ISCC.exe).

    Se puede ejecutar las veces que haga falta: la carpeta installer\build\TikSave se rehace desde cero y
    las descargas se reutilizan.

.PARAMETER SkipInstaller
    Solo arma installer\build\TikSave y la prueba; no compila el instalador (no necesita Inno Setup).

.PARAMETER Clean
    Borra las descargas guardadas y las vuelve a bajar.

.PARAMETER IsccPath
    Ruta a ISCC.exe si Inno Setup no esta instalado en el lugar habitual.
#>
[CmdletBinding()]
param(
    [switch]$SkipInstaller,
    [switch]$Clean,
    [string]$IsccPath = ""
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"  # sin barra de progreso Invoke-WebRequest es mucho mas rapido
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

# ---------------------------------------------------------------------------------------------------------------
# Versiones y descargas
# ---------------------------------------------------------------------------------------------------------------
# 3.12.10 es la ultima 3.12 publicada con binarios para Windows (las 3.12.11+ son solo codigo fuente).
$PythonVersion = "3.12.10"
$PythonUrl = "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-embed-amd64.zip"
$PythonSha256 = "4ACBED6DD1C744B0376E3B1CF57CE906F9DC9E95E68824584C8099A63025A3C3"
$GetPipUrl = "https://bootstrap.pypa.io/get-pip.py"
# FFmpeg estatico para Windows (64 bits). Se prueba en orden: gyan.dev "release essentials" (version estable,
# ~110 MB por ejecutable) y, si falla, la compilacion diaria de FFmpeg-Builds (antes BtbN) en GitHub.
$FfmpegUrls = @(
    "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
    "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip"
)

# ---------------------------------------------------------------------------------------------------------------
# Rutas
# ---------------------------------------------------------------------------------------------------------------
$InstallerDir = $PSScriptRoot
$RepoRoot = Split-Path -Parent $InstallerDir
$BuildDir = Join-Path $InstallerDir "build"
$DownloadDir = Join-Path $BuildDir "downloads"
$StageDir = Join-Path $BuildDir "TikSave"
$DistDir = Join-Path $InstallerDir "dist"
$IssFile = Join-Path $InstallerDir "TikSave.iss"
$PyDir = Join-Path $StageDir "python"
$Py = Join-Path $PyDir "python.exe"
$BinDir = Join-Path $StageDir "bin"

# ---------------------------------------------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------------------------------------------
function Stop-Build([string]$Message) {
    Write-Host ""
    Write-Host "ERROR: $Message" -ForegroundColor Red
    if ($env:GITHUB_ACTIONS -eq "true") {
        Write-Host "::error::$Message"
    }
    exit 1
}

function Write-Step([string]$Text) {
    Write-Host ""
    Write-Host "==> $Text" -ForegroundColor Cyan
}

# Ejecuta un programa externo y detiene todo si devuelve un codigo de error.
function Invoke-Checked([string]$FilePath, [string[]]$Arguments, [string]$ErrorMessage) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"  # los avisos que un programa escribe en stderr no son errores
    try {
        & $FilePath @Arguments | Out-Host
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previous
    }
    if ($code -ne 0) {
        Stop-Build "$ErrorMessage (codigo de salida $code)"
    }
}

# Igual que Invoke-Checked, pero devuelve lo que el programa escribio en la salida estandar.
function Get-NativeOutput([string]$FilePath, [string[]]$Arguments, [string]$ErrorMessage) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $output = & $FilePath @Arguments
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previous
    }
    if ($code -ne 0) {
        if ($output) { $output | Out-Host }
        Stop-Build "$ErrorMessage (codigo de salida $code)"
    }
    return $output  # quien llama usa @(...) para tener siempre una lista de lineas
}

function Remove-Dir([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return }
    Remove-Item -LiteralPath $Path -Recurse -Force -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath $Path) {
        $previous = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        & cmd.exe /c rd /s /q $Path | Out-Null
        $ErrorActionPreference = $previous
    }
    if (Test-Path -LiteralPath $Path) {
        Stop-Build "No se pudo borrar $Path. Cierra TikSave y cualquier ventana o programa que use esa carpeta y vuelve a intentarlo."
    }
}

function Get-Download {
    param([string]$Url, [string]$FileName, [string]$Sha256 = "", [switch]$Optional)
    $dest = Join-Path $DownloadDir $FileName
    if (Test-Path -LiteralPath $dest) {
        if ((-not $Sha256) -or ((Get-FileHash -LiteralPath $dest -Algorithm SHA256).Hash -eq $Sha256)) {
            Write-Host "    Ya descargado: $FileName"
            return $dest
        }
        Remove-Item -LiteralPath $dest -Force
    }
    $part = "$dest.part"
    Write-Host "    Descargando $Url"
    try {
        Invoke-WebRequest -Uri $Url -OutFile $part -UseBasicParsing
    } catch {
        if (Test-Path -LiteralPath $part) { Remove-Item -LiteralPath $part -Force }
        $reason = "No se pudo descargar $Url ($($_.Exception.Message))."
        if ($Optional) {
            Write-Host "    AVISO: $reason" -ForegroundColor Yellow
            return $null
        }
        Stop-Build "$reason Revisa tu conexion a internet y vuelve a ejecutar el script."
    }
    if ($Sha256) {
        $hash = (Get-FileHash -LiteralPath $part -Algorithm SHA256).Hash
        if ($hash -ne $Sha256) {
            Remove-Item -LiteralPath $part -Force
            Stop-Build "El archivo bajado de $Url no es el esperado (SHA256 $hash, se esperaba $Sha256). Vuelve a intentarlo."
        }
    }
    Move-Item -LiteralPath $part -Destination $dest -Force
    return $dest
}

Add-Type -AssemblyName System.IO.Compression.FileSystem
function Expand-Zip([string]$Zip, [string]$Destination) {
    try {
        [System.IO.Compression.ZipFile]::ExtractToDirectory($Zip, $Destination)
    } catch {
        Stop-Build "No se pudo descomprimir $Zip ($($_.Exception.Message)). Ejecuta el script con -Clean para bajarlo de nuevo."
    }
}

# Copia una carpeta sin basura de desarrollo (__pycache__, tests, .git...). robocopy: codigos 0-7 = exito.
function Copy-Tree([string]$From, [string]$To) {
    if (-not (Test-Path -LiteralPath $From)) {
        Stop-Build "No existe la carpeta $From."
    }
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & robocopy.exe $From $To /E /R:2 /W:1 /NFL /NDL /NJH /NJS /NP `
            /XD __pycache__ .pytest_cache .mypy_cache .ruff_cache .git tests node_modules `
            /XF *.pyc *.pyo .DS_Store Thumbs.db | Out-Host
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previous
    }
    if ($code -ge 8) {
        Stop-Build "No se pudo copiar $From a $To (robocopy devolvio $code)."
    }
}

function Find-Iscc([string]$Preferred) {
    $candidates = @()
    if ($Preferred) { $candidates += $Preferred }
    $pf86 = [Environment]::GetEnvironmentVariable("ProgramFiles(x86)")
    if ($pf86) { $candidates += (Join-Path $pf86 "Inno Setup 6\ISCC.exe") }
    if ($env:ProgramFiles) { $candidates += (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe") }
    if ($env:LOCALAPPDATA) { $candidates += (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe") }
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate) { return $candidate }
    }
    $command = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue
    if ($command) { return $command.Path }
    return $null
}

# ---------------------------------------------------------------------------------------------------------------
# 0. Comprobaciones previas
# ---------------------------------------------------------------------------------------------------------------
Write-Host "TikSave - construccion del instalador de Windows" -ForegroundColor Cyan

if ($env:OS -ne "Windows_NT") {
    Stop-Build "Este script solo funciona en Windows 10/11."
}
if ($PSVersionTable.PSVersion.Major -lt 5) {
    Stop-Build "Se necesita PowerShell 5.1 o superior (viene con Windows 10/11)."
}
if (-not [Environment]::Is64BitOperatingSystem) {
    Stop-Build "Se necesita Windows de 64 bits."
}
foreach ($required in @("app\__init__.py", "requirements.txt", "installer\TikSave.iss")) {
    if (-not (Test-Path -LiteralPath (Join-Path $RepoRoot $required))) {
        Stop-Build "Falta $required. Ejecuta el script desde una copia completa del repositorio de TikSave."
    }
}
Set-Location -LiteralPath $RepoRoot

$InitText = [System.IO.File]::ReadAllText((Join-Path $RepoRoot "app\__init__.py"))
$VersionMatch = [regex]::Match($InitText, '__version__\s*=\s*[''"]([^''"]+)[''"]')
if (-not $VersionMatch.Success) {
    Stop-Build "No se encontro __version__ en app\__init__.py."
}
$Version = $VersionMatch.Groups[1].Value
$NumericMatch = [regex]::Match($Version, '^\d+(\.\d+){0,3}')
if (-not $NumericMatch.Success) {
    Stop-Build "La version '$Version' de app\__init__.py no empieza con numeros (ejemplo valido: 0.8.0)."
}
$NumericVersion = $NumericMatch.Value
Write-Host "Version de TikSave: $Version"

# En GitHub Actions, al publicar la etiqueta vX.Y.Z, la version del codigo debe coincidir.
if (($env:GITHUB_REF_TYPE -eq "tag") -and $env:GITHUB_REF_NAME) {
    $TagVersion = $env:GITHUB_REF_NAME -replace '^v', ''
    if ($TagVersion -ne $Version) {
        Stop-Build "La etiqueta $($env:GITHUB_REF_NAME) no coincide con __version__ = $Version en app\__init__.py. Corrige una de las dos."
    }
}

$Iscc = $null
if (-not $SkipInstaller) {
    $Iscc = Find-Iscc $IsccPath
    if (-not $Iscc) {
        Stop-Build ("No se encontro Inno Setup 6 (ISCC.exe). Instalalo desde https://jrsoftware.org/isdl.php " +
            "o con 'choco install innosetup -y' y vuelve a ejecutar el script. " +
            "(Con -SkipInstaller se arma la carpeta sin compilar el instalador; con -IsccPath indicas otra ruta.)")
    }
    Write-Host "Inno Setup: $Iscc"
}

# ---------------------------------------------------------------------------------------------------------------
# 1. Descargas (se guardan para la proxima vez)
# ---------------------------------------------------------------------------------------------------------------
Write-Step "Descargando Python $PythonVersion embebible, get-pip.py y FFmpeg"
if ($Clean) { Remove-Dir $DownloadDir }
New-Item -ItemType Directory -Force -Path $DownloadDir | Out-Null

$PythonZip = Get-Download -Url $PythonUrl -FileName "python-$PythonVersion-embed-amd64.zip" -Sha256 $PythonSha256
$GetPip = Get-Download -Url $GetPipUrl -FileName "get-pip.py"
$FfmpegZip = $null
foreach ($url in $FfmpegUrls) {
    $FfmpegZip = Get-Download -Url $url -FileName "ffmpeg-win64.zip" -Optional
    if ($FfmpegZip) { break }
}
if (-not $FfmpegZip) {
    Stop-Build "No se pudo descargar FFmpeg de ninguna de estas direcciones: $($FfmpegUrls -join ', ')"
}

# ---------------------------------------------------------------------------------------------------------------
# 2. Carpeta de TikSave (desde cero)
# ---------------------------------------------------------------------------------------------------------------
Write-Step "Armando $StageDir"
Remove-Dir $StageDir
New-Item -ItemType Directory -Force -Path $StageDir, $PyDir, $BinDir | Out-Null

Copy-Tree (Join-Path $RepoRoot "app") (Join-Path $StageDir "app")
Copy-Tree (Join-Path $RepoRoot "extension") (Join-Path $StageDir "extension")
foreach ($file in @("README.md", "LICENSE", "requirements.txt")) {
    $source = Join-Path $RepoRoot $file
    if (Test-Path -LiteralPath $source) {
        Copy-Item -LiteralPath $source -Destination $StageDir
    }
}
if (-not (Test-Path -LiteralPath (Join-Path $StageDir "app\static\tiksave.ico"))) {
    Stop-Build "Falta app\static\tiksave.ico (icono de los accesos directos)."
}

# Acceso directo "TikSave (consola de diagnostico)": muestra los mensajes y errores del servidor.
$ConsoleCmd = @(
    '@echo off',
    'rem TikSave con la consola visible, para ver los mensajes y errores (diagnostico).',
    'title TikSave - consola de diagnostico',
    'cd /d "%~dp0"',
    'set "PATH=%~dp0bin;%PATH%"',
    'echo Revisando si hay una version nueva de yt-dlp...',
    '"%~dp0python\python.exe" -m app.updater',
    'echo.',
    'echo Iniciando TikSave en http://127.0.0.1:8173 (se abrira tu navegador).',
    'echo Para cerrar TikSave cierra esta ventana.',
    'echo.',
    '"%~dp0python\python.exe" -m app.main',
    'echo.',
    'echo TikSave se detuvo. Si ves un error arriba, copialo para pedir ayuda.',
    'pause'
)
Set-Content -LiteralPath (Join-Path $StageDir "TikSave-consola.cmd") -Value $ConsoleCmd -Encoding Ascii

# ---------------------------------------------------------------------------------------------------------------
# 3. Python embebible + dependencias
# ---------------------------------------------------------------------------------------------------------------
Write-Step "Preparando Python $PythonVersion embebible"
Expand-Zip $PythonZip $PyDir
$PthFile = Get-ChildItem -LiteralPath $PyDir -Filter "python3*._pth" | Select-Object -First 1
if (-not $PthFile) {
    Stop-Build "El zip de Python no trae el archivo python3XX._pth esperado."
}
# El archivo ._pth fija sys.path (e ignora PYTHONPATH). Las rutas son relativas a la carpeta python\:
#   python3XX.zip        biblioteca estandar
#   .                    la propia carpeta python\ (modulos .pyd)
#   Lib\site-packages    dependencias instaladas con pip
#   ..                   carpeta de TikSave, para que "python -m app.desktop" encuentre el paquete app
#   import site          activa site-packages y los archivos .pth (pywin32 los necesita)
$PthLines = @(
    "# TikSave: rutas de Python (generado por installer\build-windows.ps1)",
    ($PthFile.BaseName + ".zip"),
    ".",
    "Lib\site-packages",
    "..",
    "import site"
)
Set-Content -LiteralPath $PthFile.FullName -Value $PthLines -Encoding Ascii
New-Item -ItemType Directory -Force -Path (Join-Path $PyDir "Lib\site-packages") | Out-Null

$env:PIP_DISABLE_PIP_VERSION_CHECK = "1"
$env:PIP_NO_INPUT = "1"
$PipArgs = @("--disable-pip-version-check", "--no-warn-script-location", "--no-input")

Write-Step "Instalando pip"
Invoke-Checked $Py (@($GetPip) + $PipArgs) "No se pudo instalar pip en el Python embebido (get-pip.py)."
# setuptools permite compilar los pocos paquetes que no traen version precompilada (p. ej. proxy_tools, que usa
# pywebview). El Python embebible ignora PYTHONPATH, por eso se instala sin "build isolation".
Invoke-Checked $Py (@("-m", "pip", "install") + $PipArgs + @("--upgrade", "setuptools", "wheel")) "No se pudo instalar setuptools."

Write-Step "Instalando las dependencias de requirements.txt (tarda unos minutos)"
Invoke-Checked $Py (@("-m", "pip", "install") + $PipArgs + @("--prefer-binary", "--no-build-isolation", "-r", (Join-Path $StageDir "requirements.txt"))) `
    "No se pudieron instalar las dependencias de requirements.txt. Revisa el mensaje de pip de arriba."

# ---------------------------------------------------------------------------------------------------------------
# 4. FFmpeg
# ---------------------------------------------------------------------------------------------------------------
Write-Step "Preparando FFmpeg en bin\"
$FfmpegTmp = Join-Path $BuildDir "ffmpeg-tmp"
Remove-Dir $FfmpegTmp
Expand-Zip $FfmpegZip $FfmpegTmp
foreach ($exe in @("ffmpeg.exe", "ffprobe.exe")) {
    $found = Get-ChildItem -LiteralPath $FfmpegTmp -Recurse -File -Filter $exe | Select-Object -First 1
    if (-not $found) {
        Stop-Build "El zip de FFmpeg no contiene $exe. Ejecuta el script con -Clean para bajarlo de nuevo."
    }
    Copy-Item -LiteralPath $found.FullName -Destination $BinDir
}
# Licencia y notas de la compilacion de FFmpeg (GPL): viajan junto a los ejecutables.
$FfmpegExtras = @{ "LICENSE" = "FFmpeg-LICENSE.txt"; "LICENSE.txt" = "FFmpeg-LICENSE.txt"; "README.txt" = "FFmpeg-README.txt" }
foreach ($name in $FfmpegExtras.Keys) {
    $extra = Get-ChildItem -LiteralPath $FfmpegTmp -Recurse -File -Filter $name | Select-Object -First 1
    if ($extra) {
        Copy-Item -LiteralPath $extra.FullName -Destination (Join-Path $BinDir $FfmpegExtras[$name]) -Force
    }
}
Remove-Dir $FfmpegTmp

# ---------------------------------------------------------------------------------------------------------------
# 5. Pruebas: lo mismo que hara el acceso directo, pero desde otra carpeta para no usar el codigo del repositorio
# ---------------------------------------------------------------------------------------------------------------
Write-Step "Probando la carpeta armada"
$StageFull = [System.IO.Path]::GetFullPath($StageDir)
Push-Location -LiteralPath ([System.IO.Path]::GetTempPath())
try {
    foreach ($exe in @("python.exe", "pythonw.exe")) {
        if (-not (Test-Path -LiteralPath (Join-Path $PyDir $exe))) { Stop-Build "Falta python\$exe." }
    }

    $code = "import app, app.main, app.desktop, yt_dlp, webview, curl_cffi, deno, os; " +
        "print(os.path.dirname(os.path.dirname(os.path.abspath(app.__file__))))"
    $out = @(Get-NativeOutput $Py @("-c", $code) "El Python embebido no puede cargar TikSave y sus dependencias.")
    $loadedFrom = ([string]$out[-1]).Trim()
    if ($loadedFrom -ne $StageFull) {
        Stop-Build "El paquete app se cargo desde '$loadedFrom' y no desde '$StageFull'. Revisa el archivo $($PthFile.Name)."
    }
    Write-Host "    OK: app, yt_dlp, webview, curl_cffi y deno cargan desde $loadedFrom"

    $out = @(Get-NativeOutput $Py @("-c", "import sys, yt_dlp.version as v; print('Python ' + sys.version.split()[0] + ', yt-dlp ' + v.__version__)") "No se pudo leer la version de yt-dlp.")
    Write-Host "    OK: $($out[-1])"

    $out = @(Get-NativeOutput $Py @("-m", "pip", "--version") "pip no funciona en el Python embebido (TikSave lo usa para actualizar yt-dlp).")
    Write-Host "    OK: $($out[-1])"

    $out = @(Get-NativeOutput $Py @("-c", "from deno import find_deno_bin; print(find_deno_bin())") "No se encontro deno.exe (paquete deno de PyPI).")
    $DenoExe = ([string]$out[-1]).Trim()
    if (-not $DenoExe.StartsWith($StageFull, [System.StringComparison]::OrdinalIgnoreCase)) {
        Stop-Build "deno.exe deberia estar dentro de $StageFull, pero se encontro en $DenoExe."
    }
    $out = @(Get-NativeOutput $DenoExe @("--version") "deno.exe no arranca.")
    Write-Host "    OK: $($out[0])"

    $Ffmpeg = Join-Path $BinDir "ffmpeg.exe"
    $out = @(Get-NativeOutput $Ffmpeg @("-version") "bin\ffmpeg.exe no arranca.")
    Write-Host "    OK: $($out[0])"
    $out = @(Get-NativeOutput (Join-Path $BinDir "ffprobe.exe") @("-version") "bin\ffprobe.exe no arranca.")
    Write-Host "    OK: $($out[0])"
    $encoders = @(Get-NativeOutput $Ffmpeg @("-hide_banner", "-encoders") "No se pudo listar los codificadores de FFmpeg.")
    if (-not ($encoders -match "libmp3lame")) {
        Stop-Build "El FFmpeg descargado no trae el codificador MP3 (libmp3lame)."
    }
    Write-Host "    OK: FFmpeg puede crear MP3 (libmp3lame)"

    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $Py -m pip check --disable-pip-version-check | Out-Host
    if ($LASTEXITCODE -ne 0) {
        Write-Host "    AVISO: 'pip check' encontro dependencias incompatibles (ver arriba)." -ForegroundColor Yellow
    }
    $ErrorActionPreference = $previous
} finally {
    Pop-Location
}

# Las pruebas generan __pycache__ dentro de app\: no se empaquetan (Python los crea al abrir TikSave).
Get-ChildItem -LiteralPath (Join-Path $StageDir "app") -Recurse -Directory -Filter "__pycache__" |
    ForEach-Object { Remove-Item -LiteralPath $_.FullName -Recurse -Force }

$StageMb = [math]::Round(((Get-ChildItem -LiteralPath $StageDir -Recurse -File | Measure-Object -Property Length -Sum).Sum / 1MB), 0)
Write-Host "    Carpeta lista: $StageDir ($StageMb MB)"

if ($SkipInstaller) {
    Write-Host ""
    Write-Host "Listo. Se omitio el instalador (-SkipInstaller). Prueba: $StageDir\python\pythonw.exe -m app.desktop" -ForegroundColor Green
    exit 0
}

# ---------------------------------------------------------------------------------------------------------------
# 6. Instalador
# ---------------------------------------------------------------------------------------------------------------
Write-Step "Compilando el instalador con Inno Setup (puede tardar varios minutos)"
New-Item -ItemType Directory -Force -Path $DistDir | Out-Null
$SetupExe = Join-Path $DistDir "TikSave-Setup-$Version.exe"
if (Test-Path -LiteralPath $SetupExe) {
    Remove-Item -LiteralPath $SetupExe -Force
}
Invoke-Checked $Iscc @("/Qp", "/DMyAppVersion=$Version", "/DMyAppNumericVersion=$NumericVersion", $IssFile) `
    "Inno Setup no pudo compilar el instalador. Revisa los mensajes de arriba."
if (-not (Test-Path -LiteralPath $SetupExe)) {
    Stop-Build "Inno Setup termino, pero no aparece $SetupExe."
}

$SetupMb = [math]::Round(((Get-Item -LiteralPath $SetupExe).Length / 1MB), 1)
$SetupHash = (Get-FileHash -LiteralPath $SetupExe -Algorithm SHA256).Hash
Write-Host ""
Write-Host "Listo: $SetupExe ($SetupMb MB)" -ForegroundColor Green
Write-Host "SHA256: $SetupHash"
exit 0
