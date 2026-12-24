# 010 — Letrero "Activo" según la agenda (Cristian)

**Estado:** implementada (24-dic-2026) en `feat/estado-activo-cristian`; falta el visto bueno de Juan para desplegar.

**Pedido (Cristian, por Juan, 24-dic-2026):** saber cuándo está activo; que
siempre diga "Activo" cuando tenga agenda disponible.

## Reglas

| Estado | Cuándo |
| --- | --- |
| Activo | Alguna hora libre en los próximos 7 días |
| Sin agenda disponible | Recibe reservas, pero sin horas libres en 7 días |
| Inactivo | Perfil oculto (`is_available=False`); solo soporte lo cambia |

- Se calcula en `apps/barbers/availability.py::estado_agenda`, con el mismo
  servicio de referencia y los mismos 14 días que `/reservar/`. No se guarda nada.
- Se ve en Mi agenda, en la tarjeta de Barberos (también la ficha vieja del
  local, enlazada con `misma_persona`) y bajo el interruptor del menú.
- Los socios solo ven disponibilidad, que ya es pública (I-5 de 005 no cambia).
- Los demás barberos quedan igual.

## Abierto

- Botón para que Cristian se ponga inactivo él mismo: hoy no existe.

Pruebas: `EstadoAgendaTests` en `apps/independientes/tests.py`.
