# Activa o desactiva el arranque de deskglance al iniciar sesion en Windows.
# Uso:   .\scripts\inicio-windows.ps1              (activar)
#        .\scripts\inicio-windows.ps1 -Desactivar  (quitar)
# Escribe un unico valor, "deskglance", en la clave Run del usuario (sin administrador).
# Ejecutalo desde una terminal normal: desde la app de Claude, el registro va a una copia privada
# de la app que Windows no lee al iniciar sesion (por eso fallo la primera vez, 2026-12-14).
param([switch]$Desactivar)

$key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$name = 'deskglance'

if ($Desactivar) {
    Remove-ItemProperty -LiteralPath $key -Name $name -ErrorAction SilentlyContinue
    Write-Output 'deskglance ya no arranca con Windows.'
    return
}

$pythonw = (Get-Command pythonw.exe -ErrorAction Stop).Source
$launcher = Join-Path $PSScriptRoot 'deskglance.pyw'
$value = '"{0}" "{1}"' -f $pythonw, $launcher
Set-ItemProperty -LiteralPath $key -Name $name -Value $value

$check = (Get-ItemProperty -LiteralPath $key -Name $name).$name
if ($check -eq $value) {
    Write-Output "Activado. Orden: $check"
} else {
    Write-Output 'ERROR: el valor no quedo escrito.'
}

# Si se desactivo a mano en Configuracion > Aplicaciones > Inicio, Windows lo apunta aqui.
$approved = Get-ItemProperty -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run' -Name $name -ErrorAction SilentlyContinue
if ($approved -and ($approved.$name[0] -band 1)) {
    Write-Output 'Aviso: esta desactivado en Configuracion > Aplicaciones > Inicio. Activalo alli.'
}
