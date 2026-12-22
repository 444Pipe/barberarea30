# 008 · Interruptor "Administrador / Barbero" — Tareas

- **Estado:** **Implementada** (22-dic-2026) en `feat/cambio-de-panel`; falta el visto bueno de Juan para desplegar.

## Fase 1 · Servidor

- [x] `apps/independientes/cambio_panel.py`: `cuenta_barbero_de`, `cuenta_admin_de`, `interruptor`, `cambiar_panel` (design §2.A).
- [x] `EventoIndependiente.ACCIONES` + `cambio_de_panel`; migración `independientes 0003`.
- [x] `cambiar_panel_view` + ruta `admin-panel/cambiar-panel/` (§2.B).
- [x] `admin_role_badge` devuelve `panel_switch` (§2.C).

## Fase 2 · Panel

- [x] `base_admin.html`: interruptor en la tarjeta del usuario; ocultar "Mi Agenda" y "Mis Estadísticas" con `panel_switch`.
- [x] `admin.css`: `.panel-switch`.

## Fase 3 · Pruebas

- [x] `CambioDePanelTests` (design §4).
- [x] `python manage.py test apps` en verde.
- [x] Navegador (celular y computador): ida y vuelta, menú de cada panel, sin errores.

## Despliegue

- [ ] Juan lo revisa en local.
- [ ] Merge a `main` (Railway despliega solo; la migración solo cambia opciones).
- [ ] Avisar a Cristian: entra con `cristian.admin` y cambia abajo con "Barbero" / "Administrador".
