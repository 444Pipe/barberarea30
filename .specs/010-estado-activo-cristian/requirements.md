# 010 — Letrero "Activo" según la agenda (Cristian)

**Estado:** implementada (24-dic-2026) en `feat/estado-activo-cristian`; falta el visto bueno de Juan para desplegar.

**Pedido (Cristian, por Juan, 24-dic-2026):** saber cuándo está activo; que
siempre diga "Activo" cuando tenga agenda disponible.

## Reglas

| Estado | Cuándo |
| --- | --- |
| Activo | Alguna hora libre en los próximos 7 días |
| Sin agenda disponible | Recibe reservas, pero sin horas libres en 7 días |
| Inactivo | Perfil oculto (`is_available=False`), por la pausa o por soporte |

- Se calcula en `apps/barbers/availability.py::estado_agenda`, con el mismo
  servicio de referencia y los mismos 14 días que `/reservar/`. No se guarda nada.
- Se ve en Mi agenda, en la tarjeta de Barberos (también la ficha vieja del
  local, enlazada con `misma_persona`) y bajo el interruptor del menú.
- Los socios solo ven disponibilidad, que ya es pública (I-5 de 005 no cambia).
- Los demás barberos quedan igual.

## Pausar reservas (Juan, 24-dic-2026: "primero el botón")

- Botón en el letrero de Mi agenda; pausar pide dos toques, reactivar uno.
  `POST /api/admin/independiente/reservas/` `{activas: bool}`, solo el dueño.
- Cambia `is_available` del perfil independiente: sale de la web y no recibe
  citas nuevas. Citas ya agendadas, caja y horario no cambian. No hay
  reactivación automática. `/reservar/` puede tardar hasta 1 min en quitarlo
  (caché de 007), pero el servidor rechaza la cita desde el primer momento. Queda en su bitácora privada.
- No se reactiva si la ficha del local volvió a estar activa (saldría dos veces).

Pruebas: `EstadoAgendaTests` en `apps/independientes/tests.py`.
