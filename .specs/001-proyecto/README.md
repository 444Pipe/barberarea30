# 001 · Línea base del proyecto (spec-driven development)

Fecha de verificación: 11-dic-2026, contra `HEAD` de `main` (`8154537`, "WhiteNoise 6.12…").
Producción corre `HEAD`. Lo que está **sin commitear** en el árbol de trabajo (panel admin responsivo, insignia de perfil) se marca como *en curso (sin commitear)*.

Esta carpeta **documenta cómo es y qué hace el sistema hoy**, verificado contra el código. No propone cambios. Las specs de cambios futuros (`.specs/002-…`, `003-…`) se apoyan en ella: citan sus invariantes, sus dominios y sus pendientes en vez de volver a describir el sistema.

## Índice

| Archivo | Para qué sirve |
| --- | --- |
| [producto.md](producto.md) | Negocio, actores, los cuatro roles y su matriz de permisos **real**, capacidades por área y reglas de negocio vigentes |
| [arquitectura.md](arquitectura.md) | Apps, mapa de URLs, settings, arranque en Railway, `seed.py`, almacenamiento, correo, tareas programadas, frontend |
| [invariantes.md](invariantes.md) | Reglas duras del sistema: dónde se hacen cumplir y qué prueba las verifica |
| [pendientes.md](pendientes.md) | Deuda técnica, riesgos e inconsistencias (Alta / Media / Baja), incluidas las diferencias entre `CLAUDE.md` y el código |
| [dominios/usuarios-y-roles.md](dominios/usuarios-y-roles.md) | Cuentas, roles, permisos, login, cuentas de barbero, soporte |
| [dominios/reservas-y-disponibilidad.md](dominios/reservas-y-disponibilidad.md) | `Booking`, creación pública y walk-in, "el primero libre", bloqueos, reagendar, cancelar, reseñas |
| [dominios/barberos-y-horarios.md](dominios/barberos-y-horarios.md) | `Barber`, horario semanal, festivos, `BarberWorkHours`, "horario a elección", bloqueos de inactividad, galería y reels |
| [dominios/servicios.md](dominios/servicios.md) | `Service`, catálogo canónico, servicios a consulta, exclusivos, servicio manual |
| [dominios/caja-y-comisiones.md](dominios/caja-y-comisiones.md) | Checkout, `Sale`, `Commission`, aprobación, cierre diario, ledger de Frank, liquidaciones, control de caja |
| [dominios/salidas-de-dinero.md](dominios/salidas-de-dinero.md) | `Expense`, vales, liquidaciones, movimientos manuales, `compute_outflows` |
| [dominios/inventario.md](dominios/inventario.md) | `InventoryItem`, consumo por servicio, ventas de inventario |
| [dominios/roi-socios.md](dominios/roi-socios.md) | Socios, aportes, snapshot mensual, reparto |
| [dominios/clientes-y-sellos.md](dominios/clientes-y-sellos.md) | Clientes derivados de reservas, tarjeta de sellos |
| [dominios/sitio-publico.md](dominios/sitio-publico.md) | Inicio, `/reservar/`, páginas interiores, "Tu reserva", calificación |
| [dominios/panel-admin.md](dominios/panel-admin.md) | Páginas del panel, quién entra a cada una, convenciones de UI |
| [dominios/analitica.md](dominios/analitica.md) | Estadísticas, reportes, notificaciones, auditoría, middleware de errores |

## Cómo usar esta línea base

1. **Antes de escribir una spec nueva**, lee el dominio afectado y `invariantes.md`. Si tu cambio toca un invariante, dilo explícitamente en el `design.md` de tu spec.
2. **Cita por referencia, no copies.** Usa `ruta:línea` (por ejemplo `apps/cashflow/services.py:482`) y enlaza a la sección de esta línea base.
3. **Si tu cambio resuelve un pendiente**, nómbralo por su código (`P-A3`, `P-M7`…) en `requirements.md` y, al cerrar, márcalo como resuelto en `pendientes.md` con el número de spec.
4. **Si encuentras que esta línea base está mal**, corrígela en el mismo PR que la spec que lo descubrió (es documentación viva, como `CLAUDE.md`).
5. Las líneas citadas son de `HEAD` al 11-dic-2026; con el tiempo se corren. Si una referencia ya no apunta a lo que dice, busca el símbolo (función o clase), no la línea.

Relación con los demás documentos del repo:

- [CLAUDE.md](../../CLAUDE.md): guía operativa para agentes. Esta línea base lo resume y lo verifica; donde no coinciden, manda el código y la diferencia está en [pendientes.md](pendientes.md#diferencias-entre-claudemd-y-el-código).
- [GUIA_CAJA.md](../../GUIA_CAJA.md) y [PLAN_CONCILIACION_CAJA.md](../../PLAN_CONCILIACION_CAJA.md): uso diario de la caja y el diseño de la conciliación (sep-2026). Vigentes.
- [AUDITORIA.md](../../AUDITORIA.md): auditoría y remediación del 9-jul-2026. Útil como historia; algunos hallazgos "corregidos" reaparecen por otra vía (ver pendientes).
- [ADMIN_GUIDE.md](../../ADMIN_GUIDE.md) y [RAILWAY_DEPLOYMENT.md](../../RAILWAY_DEPLOYMENT.md): **desactualizados** (ver pendientes `P-B1`, `P-B2`). No usarlos como fuente.

## Convención SDD del repo

Cada cambio futuro va en su propia carpeta `.specs/<NNN>-<slug>/`:

- `NNN`: número correlativo de tres dígitos (`002`, `003`…). `001` es esta línea base.
- `slug`: corto, en español, con guiones (`005-perfil-cristian`).

Con tres archivos:

### `requirements.md`

Qué tiene que pasar, desde fuera. Criterios de aceptación en la forma:

```
CUANDO <actor/condición> <hace algo>
ENTONCES el sistema <resultado observable>
```

Ejemplo:

```
CUANDO un barbero registra un walk-in con barber_id de otro barbero
ENTONCES el sistema responde 403 y no crea la reserva.
```

Incluye: contexto (por qué), alcance y lo que queda fuera, actores/roles afectados, pendientes de esta línea base que resuelve.

### `design.md`

Cómo se hará:

1. **Estado actual** con referencias `archivo:línea` (apóyate en esta línea base).
2. **Diseño**: modelos, migraciones, endpoints, vistas, plantillas; qué invariantes toca y cómo los conserva.
3. **Riesgos**: datos de producción, migraciones en Railway (seguir el patrón de autorreparación de `seed.py` si aplica, ver [arquitectura.md](arquitectura.md#seedpy-capa-de-autorreparación)), permisos, cajas que dejan de cuadrar.
4. **Pruebas**: qué clases de prueba nuevas o existentes lo cubren (`python manage.py test apps`).

### `tasks.md`

Lista ejecutable:

```
- [ ] 1. Migración …
- [ ] 2. Vista …
- [ ] 3. Prueba …
```

Más una sección de **verificación** (comandos, páginas a revisar, anchos de pantalla si toca el panel: 320–1920 px y celular acostado) y un **checklist de despliegue** (migraciones, cambios en `seed.py`, variables de entorno, qué mirar en los logs del arranque).

Reglas generales para cualquier spec:

- Textos de cara al usuario en español; identificadores de código pueden ir en inglés.
- Dinero en COP con `DecimalField(decimal_places=0)`.
- No commitear `bookings.db` (datos de prueba locales).
- Pruebas nuevas dentro de la app correspondiente; correr siempre `python manage.py test apps` (nunca sin la etiqueta `apps`).
