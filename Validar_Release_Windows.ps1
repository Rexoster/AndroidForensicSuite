# Run in a disposable Windows test machine, with Python, PyInstaller and Inno Setup installed.
# Optional -ProbarInstalacion installs and removes a test copy. Do not run it on a production AFS machine.
param([switch]$ProbarInstalacion)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if ($env:OS -ne 'Windows_NT') { throw 'Este script requiere Windows.' }
$py = Get-Command py.exe -ErrorAction Stop
& $py.Source -3 -m unittest discover -s tests -q
if ($LASTEXITCODE -ne 0) { throw 'Pruebas de regresion fallidas.' }
& $py.Source -3 -m PyInstaller --noconfirm --clean --onedir --windowed --name AndroidForensicSuite app.py
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller fallo.' }
$iscc = Get-Command ISCC.exe -ErrorAction SilentlyContinue
$compiler = if ($iscc) { $iscc.Source } else { Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe' }
if (-not (Test-Path -LiteralPath $compiler)) { throw 'Falta Inno Setup 6.' }
& $compiler Instalador_Windows.iss
if ($LASTEXITCODE -ne 0) { throw 'Inno Setup fallo.' }
$root = Join-Path ([IO.Path]::GetTempPath()) ('AFS-release-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $root | Out-Null
function Test-Executable([string]$exe, [string]$report) {
    $p = Start-Process -FilePath $exe -ArgumentList @('--release-check', ('"'+$report+'"'), '--gui') -PassThru
    if (-not $p.WaitForExit(120000)) { $p.Kill(); throw 'Tiempo de autoprueba excedido.' }
    if ($p.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $report)) { throw 'Autoprueba ejecutable fallida.' }
    $json = Get-Content -LiteralPath $report -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($json.estado -ne 'correcto' -or -not $json.congelado -or $json.pruebas.GUI -ne 20) { throw 'Informe de ejecutable incorrecto.' }
}
$exe = Join-Path $PSScriptRoot 'dist\AndroidForensicSuite\AndroidForensicSuite.exe'
Test-Executable $exe (Join-Path $root 'compilado.json')
$setup = Join-Path $PSScriptRoot 'dist-installer\AndroidForensicSuite_Setup.exe'
if ($ProbarInstalacion) {
    # Require a clean disposable profile: never uninstall an existing AFS installation.
    if (Test-Path (Join-Path $env:LOCALAPPDATA 'AndroidForensicSuite')) { throw 'Usa un perfil/VM limpio sin AFS.' }
    foreach ($key in @('HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\AndroidForensicSuite_is1','HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\AndroidForensicSuite_is1','HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\AndroidForensicSuite_is1')) {
        if (Test-Path $key) { throw 'Existe un registro de instalacion AFS; usa una VM limpia.' }
    }
    $dest = Join-Path $root 'instalado'
    $p = Start-Process -FilePath $setup -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-',('/DIR="'+$dest+'"'),('/LOG="'+(Join-Path $root 'instalacion.log')+'"')) -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw 'Instalacion de prueba fallida.' }
    Test-Executable (Join-Path $dest 'AndroidForensicSuite.exe') (Join-Path $root 'instalado.json')
    $uninstall = Join-Path $dest 'unins000.exe'
    $p = Start-Process -FilePath $uninstall -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART') -Wait -PassThru
    if ($p.ExitCode -ne 0 -or (Test-Path (Join-Path $dest 'AndroidForensicSuite.exe'))) { throw 'Desinstalacion de prueba fallida.' }
}
Get-FileHash -Algorithm SHA256 -LiteralPath $setup | ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $root 'setup-sha256.json')
Write-Host "Informes: $root"
