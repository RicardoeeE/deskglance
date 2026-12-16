# Fabrica dist\DeskGlance.exe con PyInstaller, que solo hace falta para esto (la aplicacion no lo usa), y comprueba que abre.
#   python -m pip install -r packaging\requirements.txt
#   powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build.ps1
$root = Split-Path $PSScriptRoot -Parent
Set-Location -LiteralPath $root
# Copia con otro nombre: si el lanzador se llama igual que el paquete, PyInstaller confunde uno con otro.
New-Item -ItemType Directory -Force build | Out-Null
Copy-Item scripts\deskglance.pyw build\launcher.pyw -Force
python -m PyInstaller --noconfirm --clean --onefile --windowed --name DeskGlance --paths "$root\src" --icon "$root\packaging\deskglance.ico" --specpath build "$root\build\launcher.pyw"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# Prueba: en modo demo tiene que seguir abierto a los 15 s y no dejar ningun error de arranque.
$log = Join-Path $env:APPDATA 'deskglance\arranque-error.log'
if (Test-Path -LiteralPath $log) { Move-Item -LiteralPath $log "$log.antes" -Force }
$p = Start-Process dist\DeskGlance.exe -ArgumentList '--demo' -PassThru
Start-Sleep 15
$failed = $p.HasExited -or (Test-Path -LiteralPath $log)
taskkill /PID $p.Id /T /F | Out-Null
if ($failed) {
    Write-Output 'ERROR: el .exe no arranca'
    if (Test-Path -LiteralPath $log) { Get-Content -LiteralPath $log }
    exit 1
}
Write-Output ("OK: {0:N1} MB" -f ((Get-Item dist\DeskGlance.exe).Length / 1MB))
exit 0
