# Specs de Área 30 (SDD)

Aquí se planea cada cambio antes de programarlo (*spec-driven development*).
La convención completa (formato de `requirements.md`, `design.md` y `tasks.md`,
numeración y cómo citar el código) está en
[001-proyecto/README.md](001-proyecto/README.md#convención-sdd-del-repo).

Regla corta: un cambio = una carpeta `.specs/<NNN>-<slug>/`. Primero se
responden las preguntas abiertas de su `requirements.md`; luego se implementa
siguiendo `tasks.md`; al terminar, se marca la spec como **Hecha** aquí y en
su encabezado.

## Índice

| # | Spec | Estado | Qué falta |
| --- | --- | --- | --- |
| 001 | [Línea base del proyecto](001-proyecto/README.md) | Vigente (11-dic-2026, `HEAD` `8154537`) | Nada: es documentación viva. Riesgos de prioridad Alta en [pendientes.md](001-proyecto/pendientes.md) |
| 002 | [Servicio de keratina (a consulta, solo Frank, 4 h)](002-servicio-keratina/requirements.md) | **Desplegada** (en `main`; incluye 006). Cambio P-5 (Juan): Keratina a consulta como Color, se agenda desde "Servicio manual" | Tras el despliegue: revisar "Keratina 60 %" en el modal de Frank (la crea `services 0010`) |
| 003 | [La galería no deja borrar fotos](003-galeria-no-deja-borrar/requirements.md) | **Desplegada** (en `main`) | Nada que bloquee. Juan: fue desde el celular (P-1) y sí se borra el archivo en Cloudinary (P-5). P-2/P-3 sin confirmar con Cristian |
| 004 | [Pago de quincena con fecha de corte](004-pago-quincena-con-corte/requirements.md) | **En pausa** | Juan, 11-dic-2026: "el tema de la quincena ya quedó resuelto". Se conserva por si vuelve a pasar |
| 005 | [Perfil de Cristian como barbero independiente](005-perfil-cristian/requirements.md) | **Desplegada** (en `main`; incluye 002, 006, 003 y P-10) | P-9: se deja como está y el perfil tiene "Mis cortes" (Juan, 13-dic). P-10 confirmada por Juan (los dos candados) en `feat/p10-cuentas-y-borrado`. Tras el despliegue, soporte corre `crear_perfil_independiente` (checklist en `tasks.md`) |
| 006 | [Comisión por servicio: Frank 60 % en Color y Keratina](006-comision-por-servicio/requirements.md) | **Desplegada** (en `main`; incluye `fix/fix-frank-history`) | P-4 y 6.3 respondidas por Juan (11-dic-2026). Tras el despliegue: un socio revisa "Color 60 %" y "Keratina 60 %" en el modal de Frank (la de Keratina la crea `services 0010`) |
| 007 | [Reserva con el barbero primero, servicios por barbero y "Consulta" por WhatsApp](007-reserva-barbero-primero/requirements.md) | **Desplegada** (21-dic-2026), con la optimización móvil | Cristian: mandar su presentación (P-5); hoy dice "…" |
| 008 | [Interruptor "Administrador / Barbero" en el panel de Cristian](008-cambio-de-panel-cristian/requirements.md) | **Desplegada** (22-dic-2026) | Avisar a Cristian: entra con `cristian.admin` y cambia abajo con "Administrador" / "Barbero" |
| 009 | [Servicio manual de Franko al 60 %](009-servicio-manual-franko-60/requirements.md) | **Desplegada** (22-dic-2026) | Cristian: qué pasa con lo ya pagado al 50 % ($150.800 o $569.450) |
| 010 | [Letrero "Activo" según la agenda de Cristian](010-estado-activo-cristian/requirements.md) | **Implementada**, sin desplegar | Visto bueno de Juan; ¿botón para ponerse inactivo? |

## Por dónde empezar (próxima sesión)

Orden recomendado. Cada paso en su **propia rama** desde `main`, siguiendo el
`tasks.md` de su spec:

| Paso | Qué | Rama sugerida | Por qué en este orden |
| --- | --- | --- | --- |
| 1 | **Hecho** (falta merge). P-A2: retirar o blindar `fix-frank-history` (`apps/cashflow/views.py:1345`, ruta en `apps/cashflow/urls.py:13`) | `fix/fix-frank-history` | Es pequeño y es prerrequisito de 006: hoy un GET reescribe todas las comisiones de Frank al 50 % |
| 2 | 003 · Galería | `fix/galeria-borrar` | Pequeño y Cristian lo está esperando |
| 3 | **Hecho** (falta merge). 006 · Comisión por servicio | `feat/comision-por-servicio` | Depende del paso 1 (ya va incluido en la rama) |
| 4 | **Hecho** (falta merge). 002 · Keratina | `feat/keratina` | Preguntas respondidas por Juan el 11-dic-2026. La excepción de 60 % de Keratina la crea la migración `services 0010` |
| 5 | **Hecho** (falta merge). 005 · Perfil independiente | `feat/perfil-independiente` | Trae 002 y 006 mergeadas. Encima va `feat/p10-cuentas-y-borrado` (P-10) |

**Antes de tocar código:**

- **`main` en Railway = producción.** Hacer merge a `main` despliega. Las ramas
  se suben y se abren como PR; el merge y el despliegue los decide Juan.
- **Cambios sin commitear de Juan** (panel responsivo e insignia, dic-2026):
  `CLAUDE.md`, `apps/users/context_processors.py`, `apps/users/tests.py`,
  `config/settings/base.py`, `static/css/admin.css`, `templates/admin/*.html`,
  `templates/admin/_role_chip.html`, `static/images/logo_area30_panel.webp`.
  Si siguen sin commitear, **preguntar a Juan antes** de empezar: la 003 toca
  `gallery.html` y `reels.html`, y la 005 depende de la insignia
  (`SUPPORT_USERNAMES`). Nunca mezclarlos en un commit de una spec: usar
  `git add <archivo>` explícito, nunca `git add -A` ni `git add .`.
- `bookings.db` es data local de prueba: no se commitea.
- Pruebas: `python manage.py test apps` (siempre con `apps`). Base: 118 pruebas en verde.
- Nunca tocar la base de producción, ni correr comandos contra Railway, sin que Juan lo pida.
- Las comisiones de Frank de mayo-2026 quedan sin marcar a propósito: no recalcularlas.

## Origen

- 002–004 salen de la conversación con Cristian del 11-dic-2026 (keratina,
  caso Santiago pagado con vales, captura de "Nuestros trabajos").
- 005 sale del pedido de Juan del 11-dic-2026: un perfil aparte para Cristian
  como trabajador independiente, con contabilidad propia que solo ven él y
  soporte. Decisiones de Juan del 11-dic-2026 (tarde y noche) en su §5 y §10.
- 006 sale del mensaje de Cristian del 11-dic-2026 (8:15 p. m.): "Solo en
  Color y en Keratina a Franco el 60 % para él; lo demás, planchado y corte,
  el 50 %. Él es el único que está haciendo color y keratina." Juan: "sobre
  todo", "desde ahorita que se hace el cambio".
