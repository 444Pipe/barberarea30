# Specs (desarrollo guiado por especificaciones, SDD)

Cada cambio grande vive en su propia carpeta `.specs/<nombre-del-cambio>/` con
tres archivos que se escriben **en este orden** y se revisan antes de pasar al
siguiente:

| Archivo | Responde a | Quién lo valida |
| --- | --- | --- |
| `requirements.md` | **Qué** se necesita y cómo sabemos que está bien (historias + criterios de aceptación) | El dueño / socio que lo pidió |
| `design.md` | **Cómo** se construye (modelos, reglas, API, pantallas, riesgos, decisiones) | Quien programa |
| `tasks.md` | **En qué pasos** se hace, cada uno con su prueba | Quien programa, al ir marcando `[x]` |

Reglas de la casa:

- Los criterios de aceptación usan la forma **CUANDO … EL SISTEMA DEBE …**. Cada
  uno tiene al menos una prueba automática (`python manage.py test apps`).
- Lo que no entra en la fase se escribe en **Fuera de alcance**, no se omite.
- Las dudas de negocio van en **Preguntas abiertas** con la opción que se tomó
  mientras tanto. No se inventa la respuesta.
- Al cerrar una fase se marca en `tasks.md` y se actualiza `CLAUDE.md` si
  cambia algo que el próximo que llegue al código debe saber.

## Specs

| Carpeta | Estado |
| --- | --- |
| [traslados-sedes](traslados-sedes/) | Fase 1 implementada (dic-2026) · Fase 2 (Cumaral reserva por la web, sin caja) definida, en espera de que Cristian la revise |
