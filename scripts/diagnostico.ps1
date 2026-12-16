# Diagnóstico de deskglance: qué dispositivos exponen batería y cómo.
# Uso:  powershell -ExecutionPolicy Bypass -File scripts\diagnostico.ps1 | Tee-Object docs\diagnostico.txt

$key = '{104EA319-6EE2-4701-BD47-8DDBF425BBE5} 2'

Write-Host "=== 1. Dispositivos Bluetooth (estado OK) ==="
Get-PnpDevice -Class Bluetooth -Status OK -ErrorAction SilentlyContinue |
  Select-Object FriendlyName, InstanceId | Format-Table -AutoSize

Write-Host "`n=== 2. Batería por propiedad PnP (todas las clases) ==="
$con = Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | ForEach-Object {
  $b = Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName $key -ErrorAction SilentlyContinue
  if ($b -and $b.Data -ne $null) { [pscustomobject]@{ Dispositivo = $_.FriendlyName; Clase = $_.Class; Bateria = "$($b.Data)%" } }
}
if ($con) { $con | Format-Table -AutoSize } else { Write-Host "Ningún dispositivo expone batería por PnP." }

Write-Host "`n=== 3. Dispositivos Logitech (VID 046D) ==="
Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue |
  Where-Object { $_.InstanceId -match 'VID_046D' } |
  Select-Object FriendlyName, Class, InstanceId | Format-Table -AutoSize

Write-Host "`n=== 4. Software de Logitech en ejecución ==="
Get-Process -ErrorAction SilentlyContinue |
  Where-Object { $_.ProcessName -match 'lghub|logi|options' } |
  Select-Object ProcessName, Id | Format-Table -AutoSize

Write-Host "`n=== 5. Batería del equipo ==="
Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue |
  Select-Object Name, EstimatedChargeRemaining, BatteryStatus | Format-Table -AutoSize

Write-Host "`n=== 6. Python ==="
try { python --version } catch { Write-Host "Python no encontrado en PATH" }
