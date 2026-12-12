# 004 · Pago de quincena con fecha de corte (y que un pago no se registre como vale) — Requisitos

- **Estado:** En pausa — Juan, 11-dic-2026: "el tema de la quincena ya quedó resuelto". Se conserva por si vuelve a pasar.
- **Fecha:** 2026-12-11
- **Origen:** caso Santiago (corregido en datos el 10-dic-2026) y conversación de WhatsApp del 11-dic-2026 entre Juan (desarrollador) y Cristian (socio).

## Contexto

Hechos que reportó Juan (los datos de producción **no** se revisaron para esta spec; se toman como los dio él):

- A Santiago le pagaron dos quincenas con el botón **"Dar vale"** en vez de **"Marcar pagado"**: el 19-nov ($277.550) y el 2-dic ($219.500). La plata salió de caja, pero sus comisiones de noviembre nunca se cerraron. Como la tarjeta de Finanzas solo mira los **últimos 30 días**, quedó en negativo. Se corrigió convirtiendo esos vales en pagos de quincena (misma fecha y fuente; la caja no cambió).
- Juan: "Camilo [el otro socio] para quincenas da vales, creo que siempre lo hizo, y de razón había tanto descuadre".
- **Causa de fondo** (confirmada en el código, ver `design.md` §1): "Marcar pagado" liquida **todo** el período que se ve en pantalla (últimos 30 días o el mes elegido) y no deja cortar "hasta el día 15" o "hasta el 30". Por eso, para pagar por quincena, usan "Dar vale".
- Además usan **"Ajuste de saldo"** para deshacer pagos, que es otra fuente de descuadres.
- Falta que el dueño decida quién asume el descuento de una promoción en la comisión.

## Objetivo

1. Que "Marcar pagado" pueda liquidar **hasta una fecha de corte** (el 15, el último día del mes o cualquier fecha), sin depender de la ventana de 30 días, y que deje registrado qué período cubrió.
2. Que sea difícil registrar un pago de quincena como vale: avisar cuando el vale **se parece** a un pago y dejar claros los nombres de los botones.
3. Un comando **de solo lectura** que encuentre vales que parecen pagos de quincena (y ajustes de saldo que parecen deshacer pagos), para revisar la historia sin tocarla.

Todo esto **sin romper** el invariante de caja: `Σ compute_outflows(source=X) == compute_cash_box()[f'{X}_out']` (`ConciliacionCajaTests`).

## Historias de usuario

- **HU-1 (socio u operativo):** como quien paga, quiero elegir "1ª quincena de noviembre (1–15)" y pagar exactamente eso, aunque hoy sea 2 de diciembre y aunque parte de esas comisiones ya no esté en los últimos 30 días.
- **HU-2:** antes de pagar, quiero ver cuánto es: servicios y comisiones del período, vales que se descuentan, lo que queda para la próxima y lo que hay pendiente de antes.
- **HU-3:** cuando vaya a dar un vale que en realidad es la quincena, quiero que el sistema me avise y me ofrezca registrarlo como pago.
- **HU-4 (barbero, indirecto):** quiero que mi saldo no aparezca negativo por cómo se registró un pago.
- **HU-5 (Juan):** quiero un comando que me liste los vales sospechosos de ser pagos, por barbero, para llevarle la lista al dueño.
- **HU-6 (socio):** si me equivoqué en un pago, quiero saber que lo correcto es "Eliminar pago" y no "Ajuste de saldo".

## Criterios de aceptación

Pago con corte
1. CUANDO se abre "Pagar quincena" para un barbero (que no sea Frank) ENTONCES aparecen atajos de período ("1ª quincena de <mes>", "2ª quincena de <mes>", "Todo hasta hoy") y la opción de escribir "desde" y "hasta".
2. CUANDO se elige un período ENTONCES se muestra una vista previa del servidor con: número de servicios, comisiones, propinas, acumulado, vales que se descuentan (con casillas), neto a pagar, "pendiente anterior al <desde>" (cantidad y monto) y "pendiente después del <hasta>" (monto).
3. CUANDO se paga con `desde=2026-11-01` y `hasta=2026-11-15` ENTONCES solo se marcan como pagadas las comisiones aprobadas y sin pagar cuya **fecha de cobro** (fecha local de `Commission.created_at`) cae entre el 1 y el 15 de noviembre, **sin importar la fecha de hoy**. Las del 16 en adelante quedan pendientes.
4. CUANDO se paga con corte ENTONCES el `BarberPayment` creado guarda `period_start` y `period_end`, su `amount` es el neto (acumulado − vales descontados), las comisiones y vales quedan enlazados a él (`paid_in_payment` / `settled_in_payment`) y la bitácora dice "Pagó la quincena 1–15 nov…".
5. CUANDO no se tocan las casillas de vales ENTONCES se descuentan los vales sin liquidar con fecha **hasta el día de corte inclusive**; los vales posteriores quedan para el siguiente pago. CUANDO se cambian las casillas ENTONCES se descuentan exactamente los vales marcados (el servidor valida que sean de ese barbero y que estén sin liquidar).
6. CUANDO hay comisiones sin pagar anteriores a "desde" ENTONCES no se pagan, salvo que se marque "Incluir también lo anterior". En ningún caso se ocultan: aparecen en la vista previa.
7. CUANDO el neto da negativo ENTONCES el servidor responde 400 ("Los vales marcados superan el acumulado…") y no cambia nada.
8. CUANDO "hasta" es posterior a hoy (jornada de negocio), o "desde" es posterior a "hasta" ENTONCES el servidor responde 400 con un mensaje claro.
9. CUANDO dos personas pagan al mismo barbero al mismo tiempo (o hay doble toque) ENTONCES solo se crea un pago; el segundo recibe "El barbero no tiene saldo pendiente…".
10. CUANDO se llama al endpoint de pago sin `desde`/`hasta` (pantallas viejas o `/barbero/pagos-vales/`) ENTONCES se comporta exactamente como hoy (30 días o `?month=`).
11. CUANDO un socio elimina un pago hecho con corte ENTONCES se revierte exactamente lo que cubrió, como hoy.
12. CUANDO se paga con corte ENTONCES el invariante de caja se mantiene (`ConciliacionCajaTests` y la prueba nueva del pago con corte en verde).
13. CUANDO se intenta pagar a Frank por aquí ENTONCES sigue respondiendo 400 (él se liquida en el cierre diario).

Tarjeta
14. CUANDO un barbero tiene comisiones sin pagar más viejas que el período visible ENTONCES su tarjeta muestra "Anterior sin pagar: $X (N servicios)". Si el neto es negativo por esa razón, dice "Puede ser negativo porque hay comisiones fuera del período: revisa antes de pagar".
15. CUANDO se abre el modal del vale ENTONCES "Disponible para vale" muestra el mismo número que usa el servidor como tope (todo lo pendiente − todos los vales sin liquidar), no el neto de 30 días.

Vale que parece pago
16. CUANDO se registra un vale (barbero que no es Frank) cuyo monto es al menos el 80 % del disponible y al menos $80.000, o cuyo motivo contiene palabras de pago ("quincena", "pago", "liquidación", "cancelado hasta", "sueldo", "nómina"…) ENTONCES el servidor responde 409 con `looks_like_payment: true`, un aviso y la quincena sugerida, y **no** crea el vale.
17. CUANDO aparece ese aviso ENTONCES la pantalla ofrece dos botones: "Registrar como pago de quincena" (abre el modal de pago con la quincena sugerida) y "Sí, es un préstamo" (reenvía con `confirm_vale=true`; el vale se crea y la bitácora anota que se confirmó como préstamo).
18. CUANDO el vale es pequeño y su motivo es normal ENTONCES se registra directo, como hoy.
19. CUANDO se muestran los botones de la tarjeta ENTONCES se llaman "Pagar quincena" y "Vale (préstamo)" (nombres finales según P-4), con una línea de ayuda: "El vale es un préstamo que se descuenta en el próximo pago".

Ajuste de saldo
20. CUANDO un socio abre "Ajustar saldo" ENTONCES el modal advierte: "¿Vas a deshacer un pago o un vale a un barbero? No uses el ajuste: ve a Pagos a barberos → Ver detalle → Eliminar pago, o ✕ en el vale".

Comando de auditoría
21. CUANDO se corre `python manage.py audit_barber_advances` ENTONCES lista, por barbero, los vales que parecen pagos de quincena, con un puntaje y las razones (motivo, coincidencia con el neto de una quincena, proporción del disponible, antigüedad sin liquidar) y la quincena con la que coinciden.
22. CUANDO se corre ENTONCES también lista: (a) los barberos cuya tarjeta de 30 días difiere de su saldo completo, y (b) los ajustes de saldo positivos que parecen deshacer un pago o un vale.
23. CUANDO se corre, con cualquier opción (`--barber`, `--since`, `--json`, `--include-frank`, `--limit`) ENTONCES **no escribe nada** en la base de datos (verificado por prueba) y termina con "Este comando no cambia nada".

## Fuera de alcance

- **Tocar datos de producción.** Ni los de Santiago (ya corregidos el 10-dic), ni los de Sebastián, ni las comisiones viejas de Jesús. Este trabajo solo da herramientas para detectarlos.
- Un comando para convertir un vale en pago. Lo que se hizo el 10-dic fue un script manual fuera del repo; si se quiere uno con `--apply`, va en otra spec.
- Cambiar el pago diario de Frank (cierre).
- Pagos parciales (pagar menos que el neto del período).
- Decidir quién asume el descuento de las promociones (es pregunta para el dueño, P-5).
- Bloquear del todo el "Ajuste de saldo".

## Preguntas abiertas para Cristian / Juan (y Camilo)

- **P-1 · ¿Quincena por fecha de cobro o por día del servicio?** Caja y cierres usan la fecha de cobro; las estadísticas del barbero usan el día del servicio. Propuesta: fecha de cobro (casi siempre es el mismo día).
- **P-2 · Vales dados después del corte** (por ejemplo, un vale el 17 cuando se paga la 1ª quincena el 18): ¿se descuentan en ese pago o en el siguiente? Propuesta: en el siguiente, con casilla para cambiarlo.
- **P-3 · Umbral del aviso "esto parece un pago":** ¿80 % del disponible y desde $80.000 está bien?
- **P-4 · Nombres de los botones:** "Pagar quincena" / "Vale (préstamo)". ¿Otros?
- **P-5 · ¿Quién asume el descuento de una promoción en la comisión?** ¿La empresa, el barbero o mitad y mitad? Hoy se elige en cada cobro y, si no se toca, la comisión se calcula sobre el precio sin descuento (lo asume la empresa). Los pagos del 2-dic se hicieron a mano como "50 % de lo cobrado", y ahí está la diferencia que vio Juan. ¿Se fija una regla por defecto?
- **P-6 · "Ajuste de saldo" para deshacer pagos:** ¿basta con el aviso o el ajuste debe pedir confirmación cuando el motivo menciona un pago o un vale? ¿El operativo (Frank) debería poder eliminar pagos? Hoy solo pueden los socios.
- **P-7 · Comisiones viejas sin pagar** (por ejemplo, Jesús: $174.000 del 30-oct al 1-nov): ¿se pagaron por fuera, se pagan ahora o se dejan? Es una decisión de datos, no de código.
- **P-8 · ¿Se sigue pagando a todos por quincena** (1–15 y 16–fin), o hay barberos con otra frecuencia?
- **P-9 · Capacitación:** ¿quién le explica a Camilo el flujo nuevo? Hay que actualizar GUIA_CAJA.md.
