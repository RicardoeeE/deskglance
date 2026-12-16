# Contrato de la tarjeta de tareas

La tarjeta de tareas («Segundo cerebro» en el código) no genera datos: pinta los que le da otra aplicación del mismo equipo. Esa aplicación
no está en este repositorio. Sin ella, la tarjeta se queda en «Leyendo el Cerebro…» y el resto funciona igual. Se puede ocultar desde el
menú o alimentarla con cualquier servidor que cumpla esto.

## Leer: `GET /widget.json`, puerto 8771 del propio equipo
```jsonc
{
  "version": 1,
  "generado": "2026-01-15 20:06",
  "abierto": {"que": "Maqueta del puente", "grupo": "Proyecto", "desde": "2026-01-15T19:09+01:00",
              "tarea": null, "previstoMin": null},          // null si no hay nada en marcha
  "siguiente": {"titulo": "Cena", "inicio": "…ISO…", "fin": "…ISO…"},
  "quedaHoy": [{"titulo": "…", "inicio": "…", "fin": "…"}],
  "tareas": [{"grupo": "Proyecto", "items": [{"proyecto": "puente", "texto": "…", "h": 1.5, "prio": 3, "vence": null}]}],
  "proyectos": {"total": 6, "pausados": 2},
  "hoy": {"min": {"Trabajo": 186, "Estudio": 116}, "apuntadoMin": 302},
  "semana": {"dias": 7, "min": {"Estudio": 900}}
}
```
Con otra `version`, el provider rechaza los datos y lo apunta en el log.

## Escribir: `POST /evento`, mismo puerto
Con las cabeceras `Content-Type: application/json` y `X-Cerebro-Local: 1`:
```jsonc
{"uuid": "…", "tipo": "cierro", "hora_movil": "ISO en UTC"}
{"uuid": "…", "tipo": "abro", "hora_movil": "…", "nombre": "…", "grupo": "Proyecto", "clave": "proyecto::texto"}
```
Debe responder 200 con `{"ok": true}`, también si el `uuid` ya estaba: así un reintento no duplica nada. Conviene que el servidor rechace las
peticiones con cabecera `Origin` o sin la cabecera propia, para que una página web abierta en el navegador no pueda usarlo.
