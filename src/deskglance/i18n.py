"""Textos de la interfaz en español e inglés, sin librerías.

Cómo funciona: el texto en español está en el código y hace de clave. `t("Nada conectado")` devuelve ese mismo texto en
español, o su traducción si el idioma es inglés. Si falta una traducción, sale el español: nunca un hueco ni un error
(`tests/test_i18n.py` comprueba que no falte ninguna).

- Con datos dentro: `t("Batería: {pct}", pct=...)`. Se traduce la plantilla y luego se rellena.
- Idioma: `language` en config.json, "auto" (el de Windows), "es" o "en". Se cambia en el menú, sin reiniciar.
- Los datos del usuario (títulos, tareas, nombres de dispositivos) no se traducen.
"""
from __future__ import annotations

import ctypes

LANGUAGES = {"auto": "Automático", "es": "Español", "en": "English"}
LANG_SPANISH = 0x0A  # idioma principal del español en los LANGID de Windows (los 10 bits bajos)

_lang = "es"

EN = {
    # Menú y avisos (app.py)
    "Columna derecha": "Right column",
    "Esquina inferior derecha": "Bottom right corner",
    "Esquina inferior izquierda": "Bottom left corner",
    "Widget de baterías": "Batteries widget",
    "Widget de sistema": "System widget",
    "Widget de Claude": "Claude widget",
    "Widget de chats de Claude": "Claude chats widget",
    "Widget del Segundo cerebro": "Second brain widget",
    "Actualizar ahora": "Refresh now",
    "Mover widgets": "Move widgets",
    "Fijar aquí": "Lock here",
    "Libre (donde los muevas)": "Free (wherever you move them)",
    "Colocación": "Layout",
    "Iniciar con Windows": "Start with Windows",
    "Avisos de batería baja": "Low battery alerts",
    "Idioma": "Language",
    "Automático": "Automatic",
    "Español": "Español",
    "English": "English",
    "Cerrar DeskGlance": "Quit DeskGlance",
    "Batería baja": "Low battery",
    "{name}: {pct}.": "{name}: {pct}.",
    " Le queda ≈ {rem}.": " About {rem} left.",
    # Duraciones (history.py)
    "{n} min": "{n} min",
    "{n} h": "{n} h",
    "{n} días": "{n} days",
    # Baterías
    "Windows (batería del equipo)": "Windows (built-in battery)",
    "Bluetooth, vía Windows": "Bluetooth, through Windows",
    "Receptor Logitech (HID++ 2.0)": "Logitech receiver (HID++ 2.0)",
    "Portátil": "Laptop",
    "Nada conectado": "Nothing connected",
    "dormido": "asleep",
    "cargando": "charging",
    "enchufado, sin cargar": "plugged in, not charging",
    "con batería": "on battery",
    "dormido o apagado (último dato)": "asleep or off (last reading)",
    "enchufado y cargando": "plugged in and charging",
    "enchufado, sin cargar (límite de carga o llena)": "plugged in, not charging (charge limit or full)",
    "con batería (desenchufado)": "on battery (unplugged)",
    "conectado": "connected",
    " (estimado por voltaje)": " (estimated from voltage)",
    " (hace {n} min)": " ({n} min ago)",
    " (según el historial)": " (from its history)",
    "calculando: faltan datos de descarga": "working it out: not enough discharge data yet",
    "Batería: {x}": "Battery: {x}",
    "Estado: {x}": "Status: {x}",
    "Fuente: {x}": "Source: {x}",
    "Última lectura: {x}": "Last reading: {x}",
    "Duración estimada: {x}": "Estimated time left: {x}",
    # Sistema
    "Leyendo…": "Reading…",
    "Procesador · {pct} de uso": "Processor · {pct} in use",
    "Memoria · {used} de {total} GB": "Memory · {used} of {total} GB",
    "Disco {name} · {free} GB libres de {total}": "Disk {name} · {free} GB free of {total}",
    "Sin conexión": "Offline",
    "Sin conexión a la red": "No network connection",
    "Red · {name}": "Network · {name}",
    # Claude
    "Leyendo conversaciones…": "Reading conversations…",
    "ventana de 5 h del plan": "5-hour plan window",
    "reinicio": "resets",
    "límite: reinicio": "limit: resets",
    "sin ventana": "no window",
    "tokens gastados desde las {hm}": "tokens used since {hm}",
    "respuestas de Claude": "replies from Claude",
    "tokens gastados hoy": "tokens used today",
    "respuestas en 5 h": "replies in 5 hours",
    "Modelos en la ventana de 5 h": "Models in the 5-hour window",
    "Origen: chats, subagentes y auditorías": "Source: chats, subagents and audits",
    "Por origen y modelo": "By source and model",
    "hoy {a} · 7 días {b}": "today {a} · 7 days {b}",
    "Sin respuestas en la ventana": "No replies in this window",
    "Agentes en estas 5 h": "Agents in these 5 hours",
    "Ninguno: todo el gasto es de los chats": "None: chats account for all of it",
    "No hay ninguna ventana de 5 h abierta: empieza con el próximo mensaje":
        "No 5-hour window is open: it starts with your next message",
    "Ventana {a}–{b} · quedan {h} h {m} min": "Window {a}–{b} · {h} h {m} min left",
    "Chats": "Chats",
    "Agentes": "Agents",
    "Auditorías": "Audits",
    "Council": "Council",
    "Otro": "Other",
    # Chats de Claude
    "Chats de Claude": "Claude chats",
    "más gastan en 5 h": "most used in 5 h",
    "últimos usados": "recently used",
    "Sin chats esta semana": "No chats this week",
    "✓ al día · comprobado {hms}": "✓ up to date · checked {hms}",
    "⚠ sin actualizar desde {hm}": "⚠ not updated since {hm}",
    "% de la semana": "% of the week",
    "contexto {n}": "context {n}",
    "contexto —": "context —",
    "{n} compact.": "{n} compact.",
    "en proceso": "working",
    "última respuesta {ago}": "last reply {ago}",
    "ahora": "just now",
    "hace {n} min": "{n} min ago",
    "hace {n} h": "{n} h ago",
    "{n} conversaciones leídas hasta el final · última respuesta registrada {last} · se comprueba cada 30 s":
        "{n} conversations read to the end · last reply on record {last} · checked every 30 s",
    # Segundo cerebro
    "Segundo cerebro": "Second brain",
    "Leyendo el Cerebro…": "Waiting for data…",
    "AHORA": "NOW",
    "Nada en marcha": "Nothing in progress",
    "Sin grupo": "No group",
    "desde las {hm}": "since {hm}",
    "te has pasado {x}": "{x} over",
    "de {x} previstos": "of {x} planned",
    "■ Parar": "■ Stop",
    "¿Parar? Toca otra vez": "Stop? Tap again",
    "Parando…": "Stopping…",
    "Empezando…": "Starting…",
    "No se pudo: {msg}": "Failed: {msg}",
    "el Cerebro no responde": "no answer from the task app",
    "No cabe: a las {hm} tienes {title}. Te quedan {n} min.": "Too tight: {title} is at {hm}. You have {n} min.",
    "Cambiar a (cierra esto y empieza)": "Switch to (ends this one)",
    "O empieza otra cosa": "Or start something else",
    "¿Seguro?": "Sure?",
    "✎ Otro…": "✎ Other…",
    "{name} ({group}) · dos toques: cierra lo que tengas y empieza":
        "{name} ({group}) · two taps: ends what you have and starts this",
    "libre hasta las {hm}, {title}": "free until {hm}, {title}",
    "Nada más hoy · {when} {title}": "Nothing else today · {when} {title}",
    "Nada más en la agenda": "Nothing else on the calendar",
    "Queda hoy: {x}": "Left today: {x}",
    "Después": "Next",
    "mañana {hm}": "tomorrow {hm}",
    "en {x}": "in {x}",
    "{h} h {m}": "{h} h {m}",
    "¿Empezar ya? Toca otra vez": "Start now? Tap again",
    "{project}: {task} · dos toques para empezar el cronómetro": "{project}: {task} · two taps to start the timer",
    "Sin tareas pendientes": "No pending tasks",
    "Hoy": "Today",
    "La semana": "This week",
    "{a} apuntado · {b} sin apuntar": "{a} logged · {b} not logged",
    "{n} día con datos": "{n} day of data",
    "{n} días con datos": "{n} days of data",
    "Sin tramos": "Nothing logged",
    "Cerebro cargado a las {hm}": "Data loaded at {hm}",
    "⚠ el Cerebro no carga desde {when}": "⚠ no new data since {when}",
    "■ ▶ y fichas con dos toques": "■ ▶ and chips take two taps",
    "Dato del Cerebro de las {hm}. Si ya cerraste el bloque, saldrá al recargar.":
        "Data from {hm}. If you already ended the task, it will show on the next load.",
    "Empezar en el Cerebro": "Start a task",
    "Cierra «{what}» y empieza:": "End “{what}” and start:",
    "¿Qué empiezas?": "What are you starting?",
    "Modo": "Group",
    "Escribe qué vas a hacer.": "Type what you are going to do.",
    "Elige un modo.": "Pick a group.",
    "Cancelar": "Cancel",
    "▶ Empezar": "▶ Start",
    "Bloque": "Task",
    # Grupos y fichas rápidas: se traduce lo que se ve; al guardar se envía el nombre en español
    "Estudio": "Study", "Proyecto": "Project", "Trabajo": "Work", "Casa": "Home", "Descanso": "Rest",
    "Gestiones": "Errands", "Salud": "Health", "Ocio": "Leisure", "Sistema": "System", "Aprender": "Learning",
    "Leer": "Reading", "Uni": "Uni", "Desplazamiento": "Commute", "Procrastinar": "Stalling", "Dormir": "Sleep",
    "Comer": "Eat", "Cocinar": "Cook", "Pausa": "Pause",
}


def windows_language() -> str:
    """Idioma de la interfaz de Windows: español si es español de cualquier país; si no, inglés."""
    try:
        return "es" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == LANG_SPANISH else "en"
    except Exception:
        return "en"


def set_language(choice: str) -> None:
    global _lang
    _lang = choice if choice in ("es", "en") else windows_language()


def language() -> str:
    return _lang


def t(text: str, **data) -> str:
    out = EN.get(text, text) if _lang == "en" else text
    return out.format(**data) if data else out


def dec(number: str) -> str:
    """«3.5» con coma decimal en español."""
    return number if _lang == "en" else number.replace(".", ",")


def pct(value) -> str:
    """Porcentaje: «76 %» en español, «76%» en inglés."""
    return f"{value}%" if _lang == "en" else f"{value} %"
