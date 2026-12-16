# halo-desk

**Widgets fijos en el escritorio de Windows 11, hechos con Python y la API de Windows, sin una sola librería de terceros.**

Batería de ratón, teclado y cascos, estado del PC, uso de Claude Code y la tarea que tienes en marcha, siempre a la vista
y sin ventanas que molesten. Todo se queda en el equipo.

*Desktop widgets for Windows 11 built with plain Python and the Win32 API: Logitech battery over HID++ 2.0, Bluetooth battery over
SetupAPI, system stats and local Claude Code usage. No third-party dependencies, no cloud. Built with AI assistance (see «Uso de IA»).*

![Las tarjetas en marcha: se despliegan, se recolocan y cambian con el tema de Windows](docs/img/demo.gif)

Datos inventados, tarjetas reales. [Vídeo en MP4](docs/img/demo.mp4) · [Guía del código](docs/GUIA_CODIGO.md) · [Decisiones](docs/DECISIONES.md)

## Qué tiene de interesante

| Problema | Solución | Dónde |
|---|---|---|
| Windows no sabe la batería de un ratón Logitech con receptor USB | Preguntárselo al ratón con su protocolo, HID++ 2.0, a la vez que G HUB y sin chocar con él | [`logitech_hidpp.py`](src/halo_desk/providers/logitech_hidpp.py), [`hid.py`](src/halo_desk/hid.py) |
| Leer la batería Bluetooth con PowerShell tardaba más de 20 s | Llamar directamente a SetupAPI: 16 ms | [`bt_pnp.py`](src/halo_desk/providers/bt_pnp.py) |
| Una ventana normal tapa, roba el foco y sale en la barra de tareas | Anclarla al escritorio como si fuera un icono más | [`desktop.py`](src/halo_desk/desktop.py) |
| tkinter dibuja los arcos con escalones | Calcular el anillo píxel a píxel, con suavizado | [`ring.py`](src/halo_desk/ring.py) |
| ¿Cuánto le queda al ratón? | Mínimos cuadrados sobre la descarga real | [`history.py`](src/halo_desk/history.py) |
| Las conversaciones de Claude Code ocupan mucho | Lectura incremental: 16,3 s la primera vez y 0,03 s después | [`claude_usage.py`](src/halo_desk/providers/claude_usage.py) |

Medido en un portátil el 16-dic-2026, una sola vez: 50 MB de RAM y un 2 % de un núcleo durante 20 s.

## Cómo funciona

Cada fuente de datos va en su hilo y deja lo que lee en una cola. La interfaz solo vacía la cola y repinta lo que ha cambiado, así que
una fuente lenta o rota nunca congela las demás.

```mermaid
flowchart LR
    F["Fuentes<br/>Windows, Bluetooth, USB, ficheros"] --> P["Providers<br/>un hilo cada uno"]
    P --> Q[["Cola"]]
    Q --> A["App<br/>rejilla, historial, avisos"]
    A --> T["Tarjetas<br/>repintan solo si algo cambia"]
```

Con más detalle: [docs/GUIA_CODIGO.md](docs/GUIA_CODIGO.md).

| Oscuro, desplegado | Claro, con una tarea en marcha |
|---|---|
| ![Tarjetas desplegadas en tema oscuro](docs/img/demo-desplegado.png) | ![Tarjetas en tema claro](docs/img/demo-claro.png) |

## Probarlo

Hace falta Windows 11 y Python 3.13. No hay nada que instalar.

```powershell
python scripts\demo.py
```

Eso lo abre con datos inventados, sin tocar ninguna configuración. Se cierra con clic derecho → Cerrar halo-desk. Con los datos de tu equipo:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\abrir.ps1
```

Para que arranque con Windows: `powershell -ExecutionPolicy Bypass -File scripts\inicio-windows.ps1` (`-Desactivar` para quitarlo).

La tarjeta de tareas necesita otra aplicación local que no está aquí; sin ella, el resto funciona igual. Se oculta desde el menú o se alimenta con
[este contrato](docs/CONTRATO_WIDGET.md).

## Privacidad y permisos
- No hay cuentas, nube ni telemetría. La única conexión es a `127.0.0.1`, y el código rechaza cualquier otra dirección.
- No necesita administrador. Escribe solo en `%APPDATA%\halo-desk\` y, si activas el arranque, un valor en la clave Run.
- A los dispositivos solo se les pregunta: no se cambia ninguna configuración.
- De las conversaciones de Claude Code usa los contadores, los títulos y la descripción de los agentes, y no salen del equipo.

## Uso de IA

Este proyecto está hecho con **Claude Code** (Anthropic), y conviene saber quién hizo qué:

| | Ricardo | Claude Code |
|---|---|---|
| Idea, requisitos y reglas del proyecto | ✔ | |
| Elegir entre alternativas y maquetas | ✔ | Las propuso |
| Código y documentación | Revisión del resultado en uso | Escribió la mayor parte |
| Pruebas con aparatos reales | ✔ | Pruebas de cada pieza en terminal |

**Cómo se comprobó:** las lecturas de los Logitech se compararon con G HUB, el arranque automático con un reinicio y el resto usándolo en un portátil.
**Lo que no hay:** pruebas automáticas ni revisión por otra persona.

## Límites conocidos
- Probado en un solo equipo, con Windows 11.
- El formato de las conversaciones de Claude Code no es público y puede cambiar.

## Licencia
[MIT](LICENSE). Proyecto independiente, sin relación con Logitech, Microsoft ni Anthropic.
