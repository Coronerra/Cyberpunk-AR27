# Cyberpunk AR27 - add-on installer for an existing AR27 folder (updated 2026-12-02).
# Cyberpunk AR27 shares AR27's Python, trackers (FAB / FAH), model weights and sign-up files, so nothing big is
# downloaded twice. It only adds two Cyberpunk tools (pinned, checksum-checked) and its own shortcut.
#
# Layout it makes (everything inside the AR27 folder; nothing system-wide, no admin rights):
#   <AR27>\venv-fab, venv-fah, FAB, FAH, cache\...   AR27's (reused as they are; the 3D preview's PyOpenGL is in venv-fab)
#   <AR27>\cyberpunk\tools\...                       this app (from the Cyberpunk AR27 zip)
#   <AR27>\cyberpunk\tools\app\config.json           Cyberpunk-only settings (WolvenKit, .NET, cache, game folder)
#   <AR27>\tools\wolvenkit-cli\                      WolvenKit CLI 10.0.0-beta.1 (reads / writes Cyberpunk files)
#   <AR27>\tools\dotnet-sdk\                         .NET SDK 10.0.404, portable zip (runs the WolvenKit import script)
#   <AR27>\cache\cp77\                               the game's own animation files, read once per game version
#   <AR27>\Cyberpunk AR27.lnk (+ .bat)               what users click (Cyberpunk AR27 icon)
#
#   install_cyberpunk.bat               install / update (safe to re-run: finished steps are skipped)
#   install_cyberpunk.bat -CheckOnly   only check this PC and the AR27 folder, change nothing
#   install_cyberpunk.bat -NoPrompt    never ask (no desktop-shortcut question)
param([switch]$CheckOnly, [switch]$NoPrompt, [string]$Root = '')
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

# Where things are. Release zip: <AR27>\install_cyberpunk.bat + <AR27>\cyberpunk\... (this script in
# cyberpunk\installer). Dev folder: <project>\installer\ next to <project>\tools\ (then -Root names the AR27 folder).
$CP = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if (-not $Root) { $Root = Split-Path $CP -Parent }
if (-not (Test-Path -LiteralPath $Root)) { Write-Host "ERROR: the folder '$Root' does not exist." -ForegroundColor Red; exit 1 }
$ROOT = (Resolve-Path -LiteralPath $Root).Path
# Never treat a random folder (the Desktop, the project folder...) as the AR27 folder: it must hold AR27's venv-fab.
# Checked before anything is written (no log file, no folders) so a wrong start leaves nothing behind.
if (-not (Test-Path -LiteralPath (Join-Path $ROOT 'venv-fab\Scripts\python.exe'))) {
  Write-Host ''
  Write-Host "ERROR: '$ROOT' is not an AR27 folder (no venv-fab\Scripts\python.exe in it)." -ForegroundColor Red
  Write-Host '  Install AR27 first (its install.bat), unpack the Cyberpunk AR27 zip into that same AR27 folder, and run' -ForegroundColor Yellow
  Write-Host '  install_cyberpunk.bat from there. From a development folder, name the AR27 folder: -Root <path to AR27>.' -ForegroundColor Yellow
  exit 1
}
$TOOLS = Join-Path $ROOT 'tools'
$LOG = Join-Path $ROOT 'install_cyberpunk_log.txt'

# ---- pinned (keep in sync with docs/SETUP.md) ----
$WK_URL = 'https://github.com/WolvenKit/WolvenKit/releases/download/10.0.0-beta.1/WolvenKit.Console-10.0.0-beta.1.zip'
$WK_SHA = '292185C2F51D1CA85B95E1A7CA63A2D1BC8A3FC5EE387275E9A42EC78103155E'   # 45 MB
$NET_URL = 'https://builds.dotnet.microsoft.com/dotnet/Sdk/10.0.404/dotnet-sdk-10.0.404-win-x64.zip'
$NET_SHA512 = '330DDD2665B43CD2E428216A0D8EA1AC7BB19B5434FDC530E62010DC3B52823A620BF95489D628E1ED6F5122401793EE4887CCA4A019122361A1231497F632EE'   # 304 MB

function Say($m, $c = 'Gray') { Write-Host $m -ForegroundColor $c; Add-Content -LiteralPath $LOG -Value "[$(Get-Date -f 'HH:mm:ss')] $m" }
function Step($m) { Say "`n=== $m" 'Cyan' }
function Fail($m) { Say "ERROR: $m" 'Red'; Say 'Fix the problem above, then run install_cyberpunk.bat again (finished steps are skipped).' 'Yellow'; exit 1 }
try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch { }   # older Windows PowerShell
function Get-File($url, $out) {
  Say "  downloading $url"
  for ($i = 1; $i -le 3; $i++) {
    try { Invoke-WebRequest -Uri $url -OutFile $out -UseBasicParsing -Headers @{ 'User-Agent' = 'AR27-installer' }; return }
    catch { if ($i -eq 3) { throw }; Say "  download failed ($($_.Exception.Message)); retrying ($i/3)" 'Yellow'; Start-Sleep -Seconds (3 * $i) }
  }
}
# Unpack a tool zip so that $exe ends up at <dest>\<exe>, whether the zip has its files at the top or inside ONE
# top folder. Unpacks beside the destination first, so a failed or interrupted run never leaves a half-filled
# destination that looks installed. Antivirus (Norton) can hold fresh files: moves are retried.
function Expand-Tool($zip, $dest, $exe, $what) {
  $tmp = "$dest.unpacking"
  if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force }
  Expand-Archive -LiteralPath $zip -DestinationPath $tmp -Force
  $src = $tmp
  if (-not (Test-Path -LiteralPath (Join-Path $tmp $exe))) {
    $kids = @(Get-ChildItem -LiteralPath $tmp -Force)
    if ($kids.Count -eq 1 -and $kids[0].PSIsContainer -and (Test-Path -LiteralPath (Join-Path $kids[0].FullName $exe))) { $src = $kids[0].FullName }
  }
  if (-not (Test-Path -LiteralPath (Join-Path $src $exe))) {
    Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
    Fail "${what}: $exe was not found inside the downloaded zip (checksum was fine, so the release layout changed). Send install_cyberpunk_log.txt."
  }
  if (Test-Path -LiteralPath $dest) { Remove-Item -LiteralPath $dest -Recurse -Force }   # a leftover without the exe
  $moved = $false
  for ($i = 0; $i -lt 30 -and -not $moved; $i++) {
    try { Move-Item -LiteralPath $src -Destination $dest -ErrorAction Stop; $moved = $true } catch { Start-Sleep -Seconds 2 }
  }
  if (-not $moved) { Fail "${what}: could not move the unpacked files into place (is antivirus holding them? wait a minute and run again)." }
  if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue }
  if (-not (Test-Path -LiteralPath (Join-Path $dest $exe))) { Fail "${what}: $exe is not at $dest after unpacking." }
}
function Quiet($exe, [string[]]$a) { $e = $ErrorActionPreference; $ErrorActionPreference = 'Continue'; try { & $exe @a 2>$null } finally { $ErrorActionPreference = $e } }
# Python one-liner -> its output as one trimmed string ('' if none). PS 5.1 strips double quotes from native
# arguments, so the Python code must use single quotes only.
function PyOut($code) { if (-not (Test-Path $PY)) { return '' }; return ((@(Quiet $PY @('-c', $code)) -join "`n").Trim()) }

Write-Host ''
Write-Host '  =============================================================' -ForegroundColor DarkMagenta
Write-Host '   Cyberpunk AR27 : installer (add-on to AR27)' -ForegroundColor Magenta
Write-Host '   Uses AR27''s models; adds about 1 GB of Cyberpunk tools.' -ForegroundColor Magenta
Write-Host '  =============================================================' -ForegroundColor DarkMagenta
Say "Cyberpunk AR27 installer - AR27 folder: $ROOT  (app: $CP)" 'Green'

Step '0. Checking AR27 and this PC'
$missing = @()
$PYW = Join-Path $ROOT 'venv-fab\Scripts\pythonw.exe'
$PY = Join-Path $ROOT 'venv-fab\Scripts\python.exe'
if (-not (Test-Path $PYW)) { $missing += "AR27 itself (no venv-fab in $ROOT). Install AR27 first (install.bat), then run this again in the same folder." }
if (-not (Test-Path (Join-Path $CP 'tools\app\cp_gui.py'))) { $missing += "the 'cyberpunk' folder from the Cyberpunk AR27 zip (unpack the whole zip into your AR27 folder)" }
foreach ($f in @('cache\fab\body_models\smpl\SMPL_NEUTRAL.pkl', 'cache\fab\sam-3d-body-dinov3\model_config.yaml', 'cache\fah\mano\MANO_RIGHT.pkl')) {
  if (-not (Test-Path (Join-Path $ROOT $f))) { Say "  note: AR27's sign-up file $f is not set up yet (run AR27's install.bat; Cyberpunk AR27 needs it to convert videos)" 'Yellow' }
}
if ((Test-Path $PY) -and (PyOut 'import OpenGL, pyopengltk; print(1)') -ne '1') {
  Say '  note: the 3D preview needs PyOpenGL + pyopengltk in venv-fab (AR27''s install.bat adds them; re-run it)' 'Yellow'
}
$free = [math]::Round((Get-PSDrive ($ROOT.Substring(0, 1))).Free / 1GB)
Say "  free space on $($ROOT.Substring(0,2)) $free GB (need ~2 GB, plus ~1 GB per game version for the cache)"
if ($free -lt 3) { $missing += 'about 3 GB free disk space on this drive' }
# the game: Steam library folders, GOG, Epic (the app also finds it by itself; 'Game...' sets it by hand)
$game = PyOut "import sys; sys.path.insert(0, r'$CP\tools\app'); import cp_pipeline as c; print(c.find_game_dir())"
if ($game) { Say "  Cyberpunk 2077: $game" 'Green' } else { Say '  Cyberpunk 2077: not found automatically (use "Game..." in the app)' 'Yellow' }
if ($missing) { $missing | ForEach-Object { Say "  MISSING: $_" 'Red' }; Fail 'something Cyberpunk AR27 needs is missing' }
Say '  OK' 'Green'
if ($CheckOnly) { Say 'Check only: done (nothing changed).' 'Green'; exit 0 }

Step '1. WolvenKit CLI (reads and writes Cyberpunk animation files; GPL-3.0, from its official GitHub release)'
$wk = Join-Path $TOOLS 'wolvenkit-cli'
if (-not (Test-Path "$wk\WolvenKit.CLI.exe")) {
  New-Item -ItemType Directory -Force $TOOLS | Out-Null
  $z = Join-Path $TOOLS 'wolvenkit-cli.zip'; if (Test-Path $z) { Remove-Item $z -Force }; Get-File $WK_URL $z
  if ((Get-FileHash $z -Algorithm SHA256).Hash -ne $WK_SHA) { Remove-Item $z; Fail 'WolvenKit CLI download checksum mismatch' }
  Expand-Tool $z $wk 'WolvenKit.CLI.exe' 'WolvenKit CLI'; Remove-Item $z
}
if (-not (Test-Path "$wk\WolvenKit.CLI.exe")) { Fail "WolvenKit CLI: WolvenKit.CLI.exe is missing in $wk" }
# import settings: .glb -> .anims, keep every frame (Compressed encoding; SIMD resampled our clips, 2026-12-02)
$set = @'
{
  "Logging": { "LogLevel": { "Default": "Information", "Microsoft": "Warning", "Microsoft.Hosting.Lifetime": "Warning" } },
  "XbmExportArgs": { "UncookExtension": "dds" },
  "GltfImportArgs": { "ImportFormat": "Anims", "ForceCompressedEncoding": true, "AdditiveStripLocalTransform": true }
}
'@
[IO.File]::WriteAllText("$wk\appsettings.json", $set, (New-Object Text.UTF8Encoding $false))
Say '  OK' 'Green'

Step '2. .NET SDK 10 (portable zip from Microsoft; runs the WolvenKit import script; nothing installed system-wide)'
$net = Join-Path $TOOLS 'dotnet-sdk'
if (-not (Test-Path "$net\dotnet.exe")) {
  $z = Join-Path $TOOLS 'dotnet-sdk.zip'; if (Test-Path $z) { Remove-Item $z -Force }; Get-File $NET_URL $z
  if ((Get-FileHash $z -Algorithm SHA512).Hash -ne $NET_SHA512) { Remove-Item $z; Fail '.NET SDK download checksum mismatch' }
  Expand-Tool $z $net 'dotnet.exe' '.NET SDK'; Remove-Item $z
}
if (-not (Test-Path "$net\dotnet.exe")) { Fail ".NET SDK: dotnet.exe is missing in $net" }
# WolvenKit reads its import settings from the running program's folder; under 'dotnet fsi' that is the SDK's FSharp
# folder (the app also keeps this copy in step by itself)
$fsharp = @(Get-ChildItem "$net\sdk\*\FSharp" -Directory -ErrorAction SilentlyContinue)
if ($fsharp.Count -eq 0) { Fail ".NET SDK: no sdk\*\FSharp folder in $net (the SDK zip looks incomplete)" }
$fsharp | ForEach-Object { Copy-Item "$wk\appsettings.json" $_.FullName -Force }
Say '  OK' 'Green'

Step '3. Settings and the Cyberpunk AR27 shortcut'
$cfgPath = Join-Path $CP 'tools\app\config.json'
$cfg = @{}
if (Test-Path $cfgPath) { (Get-Content $cfgPath -Raw | ConvertFrom-Json).PSObject.Properties | ForEach-Object { $cfg[$_.Name] = $_.Value } }
$cfg['wolvenkit_cli'] = "$wk\WolvenKit.CLI.exe"
$cfg['dotnet'] = "$net\dotnet.exe"
$cfg['cp77_cache'] = Join-Path $ROOT 'cache\cp77'
if (-not $cfg.ContainsKey('game_dir')) { $cfg['game_dir'] = '' }      # empty = found automatically
[IO.File]::WriteAllText($cfgPath, ($cfg | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))   # no BOM
$rel = $CP.Substring($ROOT.Length).TrimStart('\')
@"
@echo off
rem Cyberpunk AR27. Double-click, or drag a video onto this file.
start "" "%~dp0venv-fab\Scripts\pythonw.exe" "%~dp0$rel\tools\app\cp_gui.py" %1
"@ | Set-Content -LiteralPath (Join-Path $ROOT 'Cyberpunk AR27.bat') -Encoding ascii
function Make-Shortcut($lnk) {
  $s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
  $s.TargetPath = $PYW
  $s.Arguments = '"' + (Join-Path $CP 'tools\app\cp_gui.py') + '"'
  $s.WorkingDirectory = Join-Path $CP 'tools\app'
  $s.IconLocation = (Join-Path $CP 'tools\app\assets\cp_ar27.ico') + ',0'
  $s.Description = 'Cyberpunk AR27 - video to Cyberpunk 2077 animations'
  $s.Save()
}
Make-Shortcut (Join-Path $ROOT 'Cyberpunk AR27.lnk')
Say '  Cyberpunk AR27 shortcut created in the AR27 folder' 'Green'
$desk = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Cyberpunk AR27.lnk'
if (-not (Test-Path $desk) -and -not $NoPrompt) {
  if ((Read-Host '  Also put a Cyberpunk AR27 shortcut on your desktop? (Y/n)') -notmatch '^[nN]') { Make-Shortcut $desk; Say '  desktop shortcut created' 'Green' }
}

Step '4. Quick test'
$t = PyOut "import sys; sys.path.insert(0, r'$CP\tools\app'); import cp_pipeline as c; m=c.missing_tools(); print('OK' if not m else '; '.join(a for a,b in m))"
if ($t -eq 'OK') { Say '  everything Cyberpunk AR27 needs is in place' 'Green' } else { Say "  still missing: $t" 'Yellow' }
Say 'DONE. Start Cyberpunk AR27 with its shortcut (in the AR27 folder, or on your desktop).' 'Green'
Say 'WolvenKit prints "Long path support is disabled" on some PCs: harmless; keep your output folder short (e.g. D:\CP_mods).' 'Gray'
exit 0
