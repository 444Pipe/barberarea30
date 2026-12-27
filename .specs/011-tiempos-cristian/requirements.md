# 011 — Tiempos propios de Cristian (perfil independiente)

**Estado:** aprobada por Juan para desplegar (27-dic-2026).

**Pedido (Cristian, por Juan, 27-dic-2026):** solo en su perfil, Silver Premium
40 min, Silver + Barba 60, barba 20, Gold 90, Diamond 120, y que la gente se
pueda agendar cada 40 minutos. El Gold sigue en $60.000.

- `Barber.service_durations` ({slug: minutos}) y `Barber.slot_minutes`. Vacíos,
  todo funciona igual que antes (30 min y la duración del catálogo).
- Los turnos van cada 40 min desde que abre; después de una cita o un bloqueo
  la cuenta empieza cuando termina, para no dejar huecos.
- Los pone la migración `barbers 0025`, solo al usuario `cristian.barber`.
- Las citas ya creadas conservan su duración; si se mueven, toman la nueva.

Pruebas: `TiemposPropiosTests` en `apps/barbers/tests.py`.
