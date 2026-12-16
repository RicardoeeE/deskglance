# Decisiones de diseño

Resumen de las decisiones del proyecto, con lo que se descartó. La numeración es la de los ADR del repositorio de trabajo, que es a la que
remiten los comentarios del código.

## ADR-0002 · Todo en local y sin dependencias de terceros
- **Decisión:** solo la librería estándar de Python y las DLL de Windows mediante `ctypes`. Interfaz con tkinter.
- **Por qué:** poder auditarlo entero y no tener nada que instalar ni actualizar.
- **Descartado:** `hidapi`, `psutil` y PySide6 (esta última, además, unos 100 MB). PowerShell para leer los datos: tardaba 20 s.
- **Coste:** más código propio, y una firma de `ctypes` mal declarada puede cerrar el proceso.

## ADR-0003 · De dónde sale la batería, y solo lo conectado
- **Bluetooth:** una propiedad que Windows guarda en el dispositivo, leída con SetupAPI en todas las clases. En unos cascos no estaba en el
  nodo «Bluetooth», sino en el de manos libres.
- **Logitech:** HID++ 2.0 sobre `hid.dll`, en modo compartido y solo con peticiones de lectura.
- **Solo lo conectado:** Windows conserva el último porcentaje de lo desconectado, y enseñarlo engaña. Excepción: un Logitech dormido se ve
  atenuado 10 minutos, para que no aparezca y desaparezca.
- **Descartado:** Bluetooth LE con `bleak`, porque es una dependencia y Windows ya tiene el dato.

## ADR-0004 · Un widget fijo, no una ventana
- **Decisión:** la ventana tiene como propietario a `Progman` (el escritorio), no se activa y se manda al fondo cada 3 s.
- **Descartado:** «siempre encima», porque tapa las aplicaciones. Incrustarla detrás de los iconos (WorkerW), porque cambia con cada
  versión de Windows.

## ADR-0005 · Arranque con Windows
- **Decisión:** la clave Run del usuario, con un lanzador que apunta los fallos y reintenta 3 veces.
- **Lo que pasó:** parecía activado y no arrancaba. Se había escrito desde una aplicación empaquetada, que guarda el registro en una copia
  privada que Windows no lee al iniciar sesión. Se resolvió escribiéndola desde una terminal normal, y se comprobó reiniciando.
- **Descartado:** una tarea programada, que necesita más permisos y es más difícil de auditar.

## ADR-0006 · Una rejilla común
- **Decisión:** mismo ancho (344 px), alto en bloques de 114 px, 12 px entre tarjetas y 24 px de margen. Si una cambia de alto, las demás
  se recolocan; si no caben, siguen en otra columna.
- **Por qué:** con posiciones sueltas, el conjunto no tenía armonía. Se eligió entre cuatro maquetas.

## ADR-0007 · El uso de Claude Code, leído de sus ficheros locales
- **Decisión:** leer en solo lectura las conversaciones que la herramienta ya guarda, de forma incremental: se recuerda hasta qué byte se
  leyó.
- **Lo que no se enseña:** el porcentaje del límite del plan. No está en local, así que no se inventa.
- **Descartado:** pedirlo a la API (red y credenciales) y `json.loads` en cada línea (mucho más lento con varios GB).

## ADR-0008 · Tarjetas desplegables
- **Decisión:** un clic pasa la tarjeta de 2 a 4 bloques. El contexto de cada chat se marca con un punto verde, ámbar o rojo.
- **Descartado:** una barra de 44 px para el contexto: apenas cambiaba de tamaño, y lo que se leía era el color.

## ADR-0009 · Enchufado no es cargando
- **Decisión:** tres estados para el portátil: cargando, enchufado sin cargar y con batería.
- **Por qué:** con el límite de carga al 80 %, el equipo está enchufado y no carga. Tratarlo igual daba un dato falso.

## ADR-0010 a 0013 · La tarjeta de tareas
- **De dónde sale el dato:** de otra aplicación local, por `127.0.0.1`. El código rechaza cualquier otra dirección. Formato en
  [CONTRATO_WIDGET.md](CONTRATO_WIDGET.md).
- **Un solo escritor:** la tarjeta pide empezar o parar un bloque, pero quien lo guarda es siempre el servidor.
- **Dos toques** para cada acción, porque un clic suelto en el escritorio es fácil de hacer sin querer.
- **El ahora manda:** lo que está en marcha va arriba, siempre en el mismo sitio y con el mismo tamaño. Antes cada estado lo ponía en un
  lugar distinto.
