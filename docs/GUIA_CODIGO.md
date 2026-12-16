# Guía del código de DeskGlance

Para entender el proyecto y mantenerlo. Escrita el 2026-12-16.
El porqué de cada decisión está en [DECISIONES.md](DECISIONES.md).

1. [La idea en un minuto](#1-la-idea-en-un-minuto)
2. [El viaje de un dato](#2-el-viaje-de-un-dato)
3. [Las cinco piezas que hay que entender](#3-las-cinco-piezas-que-hay-que-entender)
4. [Qué pasa desde que enciendes el PC](#4-qué-pasa-desde-que-enciendes-el-pc)
5. [Qué hace falta para que siga funcionando](#5-qué-hace-falta-para-que-siga-funcionando)
6. [Cómo se hizo](#6-cómo-se-hizo)
7. [Cómo añadir algo](#7-cómo-añadir-algo)
8. [Preguntas de diseño](#8-preguntas-de-diseño)
9. [En qué orden leer el código](#9-en-qué-orden-leer-el-código)

## 1. La idea en un minuto

DeskGlance tiene dos mitades que casi no se conocen:

- **Providers** (`src/deskglance/providers/`): consiguen datos. No saben nada de ventanas.
- **Tarjetas** (`src/deskglance/ui/`): dibujan. No saben de dónde sale el dato.

En medio está `app.py`, que recoge lo que traen unos y avisa a las otras. Lo que viaja entre ellos son dos fichas
sencillas definidas en `model.py`: `DeviceBattery` (una batería) y `ProviderResult` (lo que devuelve un provider).

```mermaid
flowchart LR
    subgraph F["Fuentes"]
        W["Windows<br/>CPU, RAM, disco, red, batería"]
        B["Bluetooth<br/>propiedades PnP"]
        L["Receptor USB Logitech<br/>protocolo HID++ 2.0"]
        C["Conversaciones de<br/>Claude Code en disco"]
        S["Segundo cerebro<br/>otra app del mismo PC"]
    end
    subgraph P["Providers: un hilo cada uno"]
        P1["system_power<br/>system_stats"]
        P2["bt_pnp"]
        P3["logitech_hidpp"]
        P4["claude_usage"]
        P5["cerebro"]
    end
    Q[["Cola<br/>queue.Queue"]]
    A["app.py<br/>hilo principal"]
    subgraph T["Tarjetas"]
        T1["Baterías"]
        T2["Sistema"]
        T3["Claude y chats"]
        T4["Segundo cerebro"]
    end
    W --> P1 --> Q
    B --> P2 --> Q
    L --> P3 --> Q
    C --> P4 --> Q
    S --> P5 --> Q
    Q --> A --> T1 & T2 & T3 & T4
    A --> H[("historial.csv")]
    A --> N["Aviso de batería baja"]
```

## 2. El viaje de un dato

Cómo llega el 34 % del ratón a la pantalla:

```mermaid
sequenceDiagram
    participant R as Ratón (por su receptor)
    participant P as logitech_hidpp (su hilo)
    participant Q as Cola
    participant A as app.py (hilo principal)
    participant H as history.py
    participant T as Tarjeta de baterías
    loop cada 60 s
        P->>R: ¿en qué índice tienes la feature 0x1004 (batería)?
        R-->>P: en el 6
        P->>R: al índice 6: dame el estado
        R-->>P: 34 %, sin cargar
        P->>Q: ProviderResult con un DeviceBattery
    end
    loop cada 500 ms
        A->>Q: ¿hay algo nuevo?
        Q-->>A: 34 %
        A->>H: apúntalo si aporta algo
        A->>T: render()
        T->>T: ¿cambia algo visible? Solo entonces repinta
    end
```

Dos ritmos distintos a propósito: el ratón puede tardar segundos en contestar si está dormido, y la pantalla nunca
lo espera. El «6» es un ejemplo: cada modelo pone la batería en un índice distinto, por eso se pregunta antes.

## 3. Las cinco piezas que hay que entender

### 3.1 Hilos y cola (`app.py`, `_poll_loop` y `_drain`)
tkinter solo funciona bien desde **un hilo**. Si ese hilo se pusiera a leer el USB, las tarjetas se congelarían. Por eso cada
provider vive en el suyo, en un bucle de «pregunta, deja el resultado en la cola, duerme». El hilo principal vacía la cola cada
500 ms y es el único que dibuja. «Actualizar ahora» despierta a los hilos antes de tiempo con un `threading.Event`.

### 3.2 ctypes: hablar con Windows sin librerías (`winapi.py`, `hid.py`, `desktop.py`)
Windows ofrece sus funciones en DLL escritas para C. `ctypes`, que viene con Python, permite llamarlas si le dices **qué tipos
recibe y devuelve** cada una (`argtypes` y `restype`). Es lo que evita depender de `psutil`, `hidapi` o `pywin32`.
El precio: una firma mal declarada no da un error de Python, puede cerrar el programa entero.

### 3.3 HID++ 2.0 (`logitech_hidpp.py`)
Windows no sabe la batería de un ratón con receptor USB de Logitech; solo la sabe el ratón. Se le pregunta con mensajes de 20 bytes:

| Byte | 0 | 1 | 2 | 3 | 4–19 |
|---|---|---|---|---|---|
| Significa | tipo (`0x11`, largo) | ranura del receptor (1–6) | índice de la función | función y remitente | parámetros |

El «remitente» (`0x0D`) vuelve copiado en la respuesta. Así se distinguen las nuestras de las de G HUB, que habla con el ratón
a la vez. Solo se hacen preguntas: no se cambia ninguna configuración.

Algunos modelos dan voltaje en vez de porcentaje. Entonces se estima con una curva típica de batería LiPo e interpolación lineal,
y el dato se marca como `estimated`.

### 3.4 Una ventana que no parece una ventana (`desktop.py`, `ui/card.py`)
El escritorio de Windows es otra ventana, llamada `Progman`. Cada tarjeta declara a Progman como su **propietaria**, se marca como
no activable (no roba el teclado) y se manda al fondo cada 3 s. Resultado: queda encima del fondo y debajo de las aplicaciones.
En ese mismo repaso de 3 s, si alguien la minimiza o el Explorador se reinicia, vuelve sola a su sitio.

### 3.5 Los cálculos propios
- **Tiempo restante** (`history.py`): recta de mínimos cuadrados sobre el porcentaje desde la última carga. Con pendiente
  b = Σ(t−t̄)(p−p̄) / Σ(t−t̄)², el tiempo que queda es el porcentaje actual entre |b|. Usa todas las lecturas para que el ruido de una
  no estropee el resultado, y no dice nada si hay menos de 3 lecturas, 2 h o 3 puntos de caída.
- **Anillos suavizados** (`ring.py`): tkinter dibuja los arcos con escalones. Aquí se calcula cada píxel: según su distancia al borde
  del trazo, mezcla el color del anillo con el del fondo. Las imágenes repetidas salen de una caché.
- **Lectura incremental** (`claude_usage.py`): recuerda hasta qué byte leyó cada conversación y solo lee lo nuevo.
  Medido el 16-dic: 16,3 s la primera vez y 0,03 s la siguiente.

## 4. Qué pasa desde que enciendes el PC

```mermaid
flowchart TD
    I["Inicias sesión en Windows"] --> R["La clave Run del registro lanza<br/>pythonw scripts/deskglance.pyw"]
    R --> M{"¿Ya hay un<br/>DeskGlance abierto?"}
    M -- sí --> X["Este sale sin hacer nada"]
    M -- no --> K["Lee config.json: colocación, tarjetas ocultas"]
    K --> V["Crea las tarjetas y las ancla al escritorio"]
    V --> H["Arranca un hilo por provider"]
    H --> D["Cada 500 ms: vacía la cola y repinta lo que cambió"]
    D --> D
    H -. "cada 3 s" .-> G["¿Minimizada o sin ancla? Vuelve a su sitio"]
    H -. "cada 30 s" .-> Z["¿Cambió el tema o la pantalla? Se adapta"]
    R -. "si falla al arrancar" .-> E["Lo apunta en arranque-error.log,<br/>espera 15 s y reintenta, 3 intentos"]
    E -.-> M
```

### Uso del día a día

| Quiero | Cómo |
|---|---|
| Abrirlo | `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\abrir.ps1` |
| Ver más de una tarjeta | Clic: las de Claude y la del Segundo cerebro se despliegan |
| Saber qué es un anillo | Pasar el ratón; con un clic en las baterías, el detalle |
| Moverlas | Clic derecho → Mover widgets; al acabar, Fijar aquí |
| Ponerlas en orden otra vez | Clic derecho → Colocación → Columna derecha |
| Ocultar una, actualizar o cerrar | Clic derecho |
| Enseñarlo sin mis datos | `python scripts\demo.py` |

## 5. Qué hace falta para que siga funcionando

No hay servidor, cuenta ni base de datos que mantener. Depende de esto:

| Depende de | Si cambia o falta | Qué se ve | Qué hacer |
|---|---|---|---|
| Python 3.13 en el sitio donde estaba | Al desinstalarlo o moverlo, la clave Run apunta a nada | No arranca, y sin ningún log | Repetir `scripts\inicio-windows.ps1` |
| La carpeta del proyecto | Si se mueve, pasa lo mismo | No arranca | Lo mismo |
| Formato de los `.jsonl` de Claude Code (no es un formato público) | Una actualización de Claude puede cambiarlo | Tarjetas de Claude a cero o vacías | Ajustar las expresiones `_RE_*` de `claude_usage.py` |
| Servidor del Segundo cerebro | Si está parado | Su tarjeta se queda con el último dato | Arrancar el Cerebro |
| Contrato del Cerebro, versión 1 | Si sube de versión | El log dice «contrato del Cerebro v2, espero v1» | Adaptar `from_contract()` |
| `Progman` y las esquinas de Windows 11 | Una versión nueva de Windows | Tarjetas sin anclar o con esquinas rectas | Mirar `desktop.py` |

**Si algo falla, en este orden:**
1. Mirar `%APPDATA%\deskglance\deskglance.log` y, si ni arranca, `arranque-error.log`.
2. Probar solo la pieza que falla, sin ventanas: `cd src` y `python -m deskglance.providers.logitech_hidpp --detalle`
   (o `bt_pnp --nodos`, `system_stats`, `claude_usage`, `cerebro`).
3. Si la pieza va bien sola, el problema está en la tarjeta. Comprobarlo con `python scripts\demo.py`.

Un provider que falla **no tumba a los demás**: devuelve un error, queda en el log y su último dato bueno vale 3 intervalos
más. Las de Claude y la del Segundo cerebro lo conservan aunque sea viejo.

> Si se mira el registro o `%APPDATA%` desde la app de Claude, se ve una copia privada de la app, no la real. Hay que usar una
> terminal normal ([ADR-0005](DECISIONES.md)).

## 6. Cómo se hizo

| Cuándo | Qué | Qué se aprendió |
|---|---|---|
| 13-dic | Un prototipo con PowerShell que no enseñaba nada | Tardaba más de 20 s y un `except` se tragaba el fallo. De ahí sale la regla de no ocultar errores |
| 13-dic | Bluetooth con SetupAPI | De más de 20 s a milisegundos. La batería de unos cascos no estaba en el nodo «Bluetooth» |
| 13-dic | Logitech con HID++ | Preguntar a una ranura vacía por el canal corto: contesta al momento en vez de agotar la espera |
| 13-dic | De ventana a widget | Anclaje a Progman, una sola copia y anillos propios |
| 14-dic | Rejilla, Claude, chats y Segundo cerebro | Un dato sin fecha engaña: la de chats enseña cuándo se comprobó |
| 14-dic | Arranque con Windows | Parecía activado y no lo estaba: se escribía en una copia privada del registro |
| 16-dic | «El ahora manda», modo demo y esta guía | Lo primero que se mira tiene que ser lo más grande |

**Quién hizo qué.** Ricardo decidió qué construir, puso las reglas (todo local, sin terceros, solo lo conectado), eligió entre maquetas,
probó con sus aparatos y encontró fallos usándolo. **Claude Code escribió la mayor parte del código y de la documentación**, y
propuso las soluciones técnicas.

**Método:** leer la fuente por separado en la terminal, conectarla a la tarjeta, usarla de verdad, apuntar la decisión en un ADR y el
comportamiento en su spec.

**Pruebas:** `python -m unittest discover tests` comprueba los cálculos, el protocolo de Logitech con un receptor simulado, la lectura de
conversaciones y las traducciones. Las tarjetas y los dispositivos reales se prueban a mano.

## 7. Cómo añadir algo

Un provider nuevo solo necesita un nombre, un intervalo y un `poll()` que no lance excepciones:

```python
class MiProvider:
    name = "mi_dato"
    interval_s = 30.0

    def poll(self) -> ProviderResult:
        try:
            return ProviderResult(self.name, metrics={"valor": leer()})
        except Exception as exc:
            return ProviderResult(self.name, error=str(exc))
```

1. Añadirlo a `make_providers()` en `app.py`.
2. Crear su tarjeta heredando de `Card`, con `view_key()` (lo que, si cambia, obliga a repintar) y `draw()`.
3. Registrarla en `App.__init__`, `ORDER` y `CARD_LABELS`.
4. Apuntar la decisión y añadir datos inventados a `src/deskglance/demo.py`.

## 8. Preguntas de diseño

<details><summary><b>¿Por qué ctypes y no psutil o hidapi?</b></summary>

Por una regla del proyecto: nada de terceros. Menos código ajeno que auditar, nada que actualizar y arranca con Python recién instalado.
A cambio hay que declarar las firmas a mano y un error ahí puede cerrar el programa. Para un producto con más gente, usar las librerías
sería razonable.
</details>

<details><summary><b>¿Por qué tkinter y no Qt o Electron?</b></summary>

Viene con Python y ocupa poco: 50 MB de RAM medidos el 16-dic. Qt daría mejores gráficos a cambio de unos 100 MB de dependencia.
El límite de tkinter se nota en los arcos, y por eso `ring.py` los calcula.
</details>

<details><summary><b>¿Por qué hilos y no asyncio?</b></summary>

Las llamadas a Windows bloquean: asyncio no ayudaría sin meterlas en hilos igualmente. Son seis tareas que pasan casi todo el tiempo
durmiendo, así que el GIL de Python no molesta.
</details>

<details><summary><b>¿Qué pasa si el ratón está apagado?</b></summary>

El receptor contesta que no hay enlace, o no contesta nadie y se agota la espera. No es un error: el ratón se ve atenuado 10 minutos con
su último dato y luego desaparece.
</details>

<details><summary><b>¿Cómo sabes que el porcentaje es correcto?</b></summary>

Las lecturas se compararon con G HUB, el programa de Logitech. Cuando sale del voltaje es una estimación y se marca como tal.
</details>

<details><summary><b>¿Es seguro leer las conversaciones de Claude?</b></summary>

Se leen en local y de cada respuesta solo se guardan en memoria su id, la hora, el modelo, los tokens y el proyecto; además, el título del chat y la
descripción de los agentes. Nada sale del PC.
La única conexión es con otra aplicación del mismo ordenador, y el código rechaza cualquier otra.
</details>

<details><summary><b>¿Qué cambiarías?</b></summary>

Separar de `app.py` el cálculo de la rejilla, para poder probarlo solo: hoy es lo más enrevesado que no tiene pruebas.
</details>

## 9. En qué orden leer el código

Unas 2 horas `[criterio]`. Cada fichero empieza explicando qué hace.

1. `model.py` (44 líneas): las dos fichas que viajan por todo el programa.
2. `providers/system_power.py` (69): el provider más sencillo; enseña ctypes y el contrato.
3. `app.py`, solo `_poll_loop`, `App.__init__` y `_drain`: el corazón.
4. `ui/system_card.py` (79): una tarjeta completa.
5. `history.py`: los mínimos cuadrados.
6. `desktop.py`: los trucos con las ventanas.
7. `providers/logitech_hidpp.py` y `hid.py`: lo más difícil. Al final.

**Para comprobar que lo entiendes:** ejecuta la demo, cambia en `src/deskglance/demo.py` el 34 % del ratón por 15 y predice antes de mirar el
color del anillo. Después busca en qué función se decide.
