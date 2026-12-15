; TikSave - instalador para Windows 10/11 (Inno Setup 6.3 o superior). Archivo en UTF-8 con BOM.
;
; No se compila a mano: installer\build-windows.ps1 arma antes installer\build\TikSave y llama a
;     ISCC.exe /DMyAppVersion=0.8.0 /DMyAppNumericVersion=0.8.0 installer\TikSave.iss
; El resultado queda en installer\dist\TikSave-Setup-<version>.exe
;
; Se instala SIN permisos de administrador en %LOCALAPPDATA%\Programs\TikSave:
;     app\                  codigo de TikSave (paquete Python "app")
;     bin\                  ffmpeg.exe y ffprobe.exe (app\__init__.py antepone esta carpeta al PATH)
;     python\               Python 3.12 embebible + dependencias + pip (yt-dlp se actualiza solo)
;     extension\            extension para Firefox/Chrome
;     TikSave-consola.cmd   TikSave con la consola visible, para diagnosticar problemas
; Al desinstalar NO se tocan las descargas (Descargas\TikSave) ni los ajustes e historial (%USERPROFILE%\.tiksave).

#if VER < EncodeVer(6,3,0)
  #error Se necesita Inno Setup 6.3 o superior (descarga en jrsoftware.org).
#endif

#ifndef MyAppVersion
  #define MyAppVersion "0.0.0"
#endif
#ifndef MyAppNumericVersion
  #define MyAppNumericVersion MyAppVersion
#endif

#define MyAppName "TikSave"
#define MyAppURL "https://github.com/viccentebb-eng/TikSave"
#define StageDir "build\TikSave"

#if !FileExists(SourcePath + StageDir + "\python\pythonw.exe")
  #error Falta installer\build\TikSave. Ejecuta primero: powershell -ExecutionPolicy Bypass -File installer\build-windows.ps1
#endif

[Setup]
AppId={{EC67FC93-10C0-4909-83C0-7448F85D6FEA}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppName}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
AppCopyright=Licencia MIT
VersionInfoVersion={#MyAppNumericVersion}
VersionInfoProductVersion={#MyAppNumericVersion}
VersionInfoDescription=Instalador de {#MyAppName}
; Sin administrador: todo va a la carpeta del usuario y nunca aparece el aviso de "permitir cambios".
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\{#MyAppName}
DisableDirPage=yes
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
WizardStyle=modern
ShowLanguageDialog=no
SetupIconFile=..\app\static\tiksave.ico
UninstallDisplayIcon={app}\app\static\tiksave.ico
UninstallDisplayName={#MyAppName}
OutputDir=dist
OutputBaseFilename=TikSave-Setup-{#MyAppVersion}
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=4
; Si TikSave esta abierto, el instalador lo cierra (ademas de PrepareToInstall, mas abajo).
CloseApplications=yes
RestartApplications=no
SetupLogging=yes

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Al actualizar se reemplazan estas carpetas enteras: no quedan restos de la version anterior
; (ni las actualizaciones de yt-dlp hechas con pip; la version nueva trae las suyas).
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\bin"
Type: filesandordirs; Name: "{app}\extension"
Type: filesandordirs; Name: "{app}\python"

[Files]
Source: "{#StageDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m app.desktop"; WorkingDir: "{app}"; IconFilename: "{app}\app\static\tiksave.ico"; Comment: "Descargar videos, audio, textos y páginas"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m app.desktop"; WorkingDir: "{app}"; IconFilename: "{app}\app\static\tiksave.ico"; Comment: "Descargar videos, audio, textos y páginas"; Tasks: desktopicon
; Para soporte: abre TikSave con una consola que muestra los errores (python.exe -m app.main).
Name: "{autoprograms}\{#MyAppName} (consola de diagnóstico)"; Filename: "{app}\TikSave-consola.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\app\static\tiksave.ico"; Comment: "Abre TikSave mostrando sus mensajes y errores"

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "-m app.desktop"; WorkingDir: "{app}"; Description: "Iniciar TikSave"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Lo que Python y pip crean despues de instalar (cache .pyc, yt-dlp actualizado...). Solo carpetas del programa:
; las descargas y %USERPROFILE%\.tiksave quedan intactas.
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\bin"
Type: filesandordirs; Name: "{app}\extension"
Type: filesandordirs; Name: "{app}\python"
Type: dirifempty; Name: "{app}"

[Code]
{ Cierra cualquier proceso que se este ejecutando desde la carpeta de TikSave (pythonw.exe, deno.exe, ffmpeg.exe...),
  para poder reemplazar o borrar sus archivos. No toca el desinstalador (unins000.exe). }
procedure StopRunningTikSave();
var
  AppDir, Params: String;
  ResultCode: Integer;
begin
  AppDir := ExpandConstant('{app}');
  if not DirExists(AppDir) then
    Exit;
  AppDir := AddBackslash(AppDir);
  StringChangeEx(AppDir, '''', '''''', True);
  Params := '-NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "' +
    '$dir = ''' + AppDir + '''; ' +
    'Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and ' +
    '$_.ExecutablePath.StartsWith($dir, [StringComparison]::OrdinalIgnoreCase) -and ' +
    '($_.Name -notlike ''unins*'') } | ' +
    'ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"';
  Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), Params, '', SW_HIDE,
    ewWaitUntilTerminated, ResultCode);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopRunningTikSave();
  Result := '';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    StopRunningTikSave();
end;
