<div align="center">

<img src="docs/img/hero-es.png" alt="DeskGlance: dale uso al espacio libre del escritorio. Tarjetas de batería, sistema, uso de Claude y tarea en marcha" width="860">

### [Descargar para Windows 11](https://github.com/RicardoeeE/deskglance/releases)

Beta gratis · sin instalación · tus datos no salen del PC

[English](README.md) · **Español**

![Windows 11](https://img.shields.io/badge/Windows-11-0078D4)
![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB)
![Dependencias: ninguna](https://img.shields.io/badge/dependencias-ninguna-2ea44f)
![Sin telemetría](https://img.shields.io/badge/telemetr%C3%ADa-ninguna-2ea44f)
[![Licencia: MIT](https://img.shields.io/badge/licencia-MIT-blue)](LICENSE)

</div>

## Por qué

El escritorio es el espacio más grande de la pantalla y no hacía nada: un fondo y cuatro iconos. El móvil y el iPad ya usan ese hueco para
contarme cosas de un vistazo. El PC, no.

Así que puse una regla: tiene que **vivir en el escritorio, como una carpeta, no ser una ventana más**. No tapa lo que estás haciendo, no te quita
el teclado y no sale en la barra de tareas. Minimizas lo que tengas abierto y ahí están las respuestas.

![Las tarjetas en marcha: se despliegan, se recolocan y siguen el tema de Windows](docs/img/demo-es.gif)

<sub>Tarjetas reales, datos inventados. <a href="docs/img/demo-es.mp4">Ver en MP4</a>.</sub>

## Qué te contesta de un vistazo

| Te preguntas… | La tarjeta enseña |
|---|---|
| ¿Me aguanta el ratón esta tarde? | La batería del portátil, de lo conectado por Bluetooth y de los **Logitech inalámbricos, sin G HUB** |
| ¿Por qué va lento? | Procesador, memoria, disco y red |
| ¿Cuánto Claude Code llevo gastado? | Los tokens de la ventana de 5 horas, por modelo y por chat, y qué chats se están alargando demasiado |
| ¿Qué estaba haciendo y qué viene después? | La tarea en marcha, con su cronómetro, y lo siguiente de la agenda |

Todas comparten una rejilla: mismo ancho y misma separación. Abres una y las demás le hacen sitio. El tema claro u oscuro es el de Windows.

## Pruébalo

1. Descarga **DeskGlance.exe** de la [última beta](https://github.com/RicardoeeE/deskglance/releases) (Windows 11, no hay nada que instalar).
2. Ábrelo y minimiza las ventanas: las tarjetas están en el escritorio, arriba a la derecha.
3. Clic derecho en cualquier tarjeta para lo demás: moverlas, ocultar las que no quieras, **Iniciar con Windows**, idioma y cerrar.

> El fichero no está firmado, así que Windows puede avisar de que el editor es desconocido. Cada descarga la fabrica GitHub a partir de este código, y su
> SHA-256 está en las notas de la versión. Si prefieres no fiarte, ejecútalo desde el código.

**Desde el código**, con [Python 3.13](https://www.python.org/downloads/) y sin instalar ningún paquete:

```powershell
git clone https://github.com/RicardoeeE/deskglance
cd deskglance
python scripts\demo.py
```

Eso lo abre con datos inventados y no toca tu configuración. Con tus datos: `pythonw scripts\deskglance.pyw`.

## Privado por diseño

- Sin cuenta, sin nube, sin telemetría y sin permisos de administrador.
- A tus dispositivos solo les pregunta la batería. Nunca cambia su configuración.
- De los ficheros locales de Claude Code usa los contadores, los títulos y la descripción de los agentes. Nada sale de tu ordenador.
- La tarjeta de tareas recibe los datos de otra aplicación mía del mismo ordenador, que no está en este repositorio. Sin ella, oculta esa tarjeta desde
  el menú; el resto funciona. Si quieres alimentarla tú, este es el [formato de los datos](docs/CONTRATO_WIDGET.md).

## Por dentro

Python y la API de Windows, sin paquetes de terceros. Cada fuente de datos va en su hilo, así que un ratón dormido no congela lo demás. En la única
medida que hice, en mi portátil, usó 50 MB de memoria y un 2 % de un núcleo.

¿Cómo se le pregunta la batería a un ratón Logitech? ¿Cómo se convierte una ventana en parte del escritorio? Está en la
[guía del código](docs/GUIA_CODIGO.md) y en las [decisiones de diseño](docs/DECISIONES.md).

## Hecho con IA, y cómo

Puse la idea y las reglas, elegí entre maquetas y lo probé con mis aparatos. **Claude Code escribió la mayor parte del código y de la documentación.**
Las lecturas de los Logitech se compararon con G HUB, y el arranque, con un reinicio de verdad. Las pruebas automáticas
cubren los cálculos, el protocolo de Logitech y las traducciones. Todavía no lo ha revisado nadie más.

## Límites conocidos

- Probado en un solo portátil con Windows 11. Si en el tuyo algo se ve mal, [abre un aviso](https://github.com/RicardoeeE/deskglance/issues/new?template=device.yml).
- Es una beta: tendrá fallos. Solo en español e inglés.
- El formato de los ficheros de Claude Code no es público y puede cambiar.

## Licencia

[MIT](LICENSE). Proyecto independiente, sin relación con Logitech, Microsoft ni Anthropic.
