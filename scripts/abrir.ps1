# Abre deskglance independiente de esta terminal.
# Start-Process desde una pestana de terminal deja el proceso dentro del grupo de esa pestana:
# al cerrarla, Windows lo cierra tambien. Win32_Process.Create lo lanza desde WMI, fuera de ese grupo.
$pythonw = (Get-Command pythonw.exe -ErrorAction Stop).Source
$lanzador = Join-Path $PSScriptRoot 'deskglance.pyw'
$orden = '"{0}" "{1}"' -f $pythonw, $lanzador
$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $orden }
if ($r.ReturnValue -eq 0) { "Abierto (pid $($r.ProcessId))." } else { "No se pudo abrir (codigo $($r.ReturnValue))." }
