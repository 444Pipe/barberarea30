# 006 · Comisión por servicio: Frank 60 % en Color y Keratina — Requisitos

- **Estado:** Implementada en la rama `feat/comision-por-servicio` (11-dic-2026, falta merge). Ver `tasks.md`.
- **Fecha:** 2026-12-11
- **Origen:** WhatsApp de Cristian (socio) del 11-dic-2026, 8:15 p. m., confirmado por Juan. Respuestas de Juan a las preguntas de esta spec, 11-dic-2026.
- **Preguntas respondidas:** P-1, P-2, P-3 y P-4 (Juan, 11-dic-2026). Juan también pidió la tarea opcional 6.3: solo los socios cambian el % base del perfil.

## Contexto

Cristian:

> "Solo en Color y en Keratina a Franco el 60 % para él. Y lo demás, planchado y corte, sí el 50 %. ¿Se puede hacer eso en el perfil de Franco? Él es el único que está haciendo color y keratina de los muchachos."

Juan: "la keratina va a ser para Frank, el 60 % para él, solamente para él".

Hoy cada barbero tiene **un solo porcentaje**, `Barber.commission_percentage` (Frank: 50 %, y `seed.py` se lo vuelve a poner en 50 en cada arranque). El porcentaje se toma en el cobro y queda congelado en `Commission.percentage`. Para los servicios de Frank con materiales, la base de la comisión es **solo la mano de obra** (detalle en `design.md` §1).

Respuestas de Juan (11-dic-2026):

1. **¿El 60 % sobre qué?** "Sobre todo." En Color y Keratina, el 60 % va sobre el **total cobrado**: precio más valor agregado, con el descuento según quién lo asume. Los materiales siguen siendo un gasto del local, pero **no bajan la base** de la comisión en esos dos servicios.
2. **¿Desde cuándo?** "Desde ahorita que se hace el cambio": aplica solo a los cobros hechos después de desplegar.
3. **¿Lo ya cobrado?** "Los ya pagados ya quedan atrás." No se recalcula nada anterior al cambio, esté pagado o no.

Con la spec 002 (respondida), Keratina y Color quedan además **exclusivos de Frank** en todos los caminos de agenda.

## Objetivo

Que un socio pueda configurar, desde el modal del barbero, un porcentaje distinto para un servicio concreto ("excepción por servicio"), y que el cobro lo aplique sobre el total. El primer caso es Frank: 60 % en Color y Keratina, 50 % en lo demás. Ningún otro barbero cambia, y ninguna pantalla de plata (Caja, Finanzas, pago diario de Frank, estadísticas, ROI) debe quedar con números distintos entre sí.

## Actores y roles

| Rol | Qué hace en esta spec |
| --- | --- |
| Socio (`superadmin`) | Crea, cambia y borra excepciones de comisión |
| Operativo (Frank), admin | Ven las excepciones; no las cambian |
| Barbero | Ve en "Mis estadísticas" el porcentaje real de cada servicio |
| Quien cobra | No elige nada: el cobro aplica la excepción solo |

## Historias de usuario

- **HU-1 (socio):** como socio quiero abrir el perfil de Frank en Barberos y decir "Color 60 %" y "Keratina 60 %", para no tener que corregir comisiones a mano.
- **HU-2 (Frank):** como Frank quiero que, al cobrar un Color o una Keratina, mi comisión salga al 60 % del total, y en lo demás al 50 % como siempre.
- **HU-3 (socio):** como socio quiero ver en la bitácora quién cambió un porcentaje de comisión, cuándo y de cuánto a cuánto.
- **HU-4 (socios y Juan):** quiero que la Caja, el pago diario de Frank, Finanzas, "Mis estadísticas" y el ROI usen la misma comisión, sin descuadres.

## Criterios de aceptación

Configuración
1. CUANDO un socio edita a un barbero en Barberos ENTONCES ve la sección "Comisión por servicio" con las excepciones (servicio y %) y puede agregar, cambiar o quitar una.
2. CUANDO un socio guarda "Color 60 %" para Frank ENTONCES queda una sola excepción por barbero y servicio (guardar otra vez la actualiza), y la bitácora registra quién, cuándo, qué barbero, qué servicio y el porcentaje anterior y el nuevo.
3. CUANDO un admin, el operativo o un barbero intenta crear, cambiar o borrar una excepción ENTONCES el servidor responde 403. CUANDO la consultan admin u operativo ENTONCES la ven.
4. CUANDO el porcentaje no está entre 0 y 100, o el servicio o el barbero no existen, ENTONCES el servidor responde 400.
5. CUANDO cambia el `commission_percentage` del perfil de cualquier barbero ENTONCES también queda en la bitácora (hoy no queda).
6. CUANDO se despliega este cambio ENTONCES Frank queda con las excepciones Color 60 % y Keratina 60 % (Keratina, en cuanto exista ese servicio), sin que `seed.py` las vuelva a crear o a pisar en los arranques siguientes.

Cobro
7. CUANDO se cobra un Color o una Keratina de Frank **sin materiales** ENTONCES `Commission.percentage = 60`, la base es la de siempre (`Commission.save()`: precio más valor agregado, con el descuento según quién lo asume) y la comisión es el 60 % de esa base.
8. CUANDO se cobra un Color o una Keratina de Frank **con materiales** ENTONCES la base es el **total** (materiales más mano de obra más valor agregado, con el descuento según quién lo asume), no solo la mano de obra. El gasto de materiales se registra igual que hoy (mismo monto, misma fuente). Ejemplo: materiales $60.000, mano de obra $140.000 → comisión $120.000 (hoy, $70.000).
9. CUANDO se cobra cualquier otro servicio de Frank ENTONCES todo sigue igual que hoy: 50 %, y con materiales la base es solo la mano de obra.
10. CUANDO cobra cualquier otro barbero ENTONCES su comisión no cambia.
11. CUANDO la comisión sale de una excepción ENTONCES queda marcada como tal (`rate_source='service'`). Las demás quedan como `'profile'`.
12. CUANDO la cita se reservó antes del despliegue y se cobra después ENTONCES aplica el 60 %: lo que cuenta es la fecha del cobro.

Lo anterior no se toca
13. CUANDO se despliega ENTONCES ninguna comisión cobrada antes cambia de porcentaje ni de monto, pagada o no.
14. CUANDO Finanzas revisa diferencias de porcentaje (`commission_mismatch`) o un socio corre "Recalcular pendientes" ENTONCES no se marcan ni se cambian las comisiones del 60 % ni los Color cobrados antes al 50 %.
15. CUANDO alguien llama a `fix-frank-history` (URL o comando) ENTONCES no puede devolver al 50 % ninguna comisión de Frank. Prerequisito: ese camino se retira o se corrige antes de desplegar esta spec (pendiente P-A2 de la línea base).

Pantallas y números
16. CUANDO Frank cierra caja o se calcula su saldo (ledger) ENTONCES su pago sugerido y su saldo incluyen la comisión al 60 % de esos servicios, sin cambiar el mecanismo de pago.
17. CUANDO se ve el detalle de una venta en Caja ENTONCES el porcentaje que aparece es el de esa comisión (60 o 50).
18. CUANDO Frank abre "Mis estadísticas" o su panel ENTONCES "Ganado" usa las comisiones reales, y el texto del porcentaje dice "50 % (60 % en Color y Keratina)", no solo "tu 50 %".
19. CUANDO la agenda estima "Ganas" de un Color o una Keratina con precio ENTONCES usa el 60 %.
20. CUANDO el modal de cobro o "Servicio manual" muestran el texto de la mano de obra ("Se divide 50/50", "baja la base de comisión 50/50") para un servicio con excepción ENTONCES dicen "Frank gana el 60 % del total; los materiales no bajan su base".
21. CUANDO se calcula el ROI del mes ENTONCES las comisiones del 60 % entran como costo, igual que hoy entran las del 50 %, sin contarse dos veces con el egreso "Pago Diario: Franko".
22. CUANDO se cobra con excepción ENTONCES el invariante de caja se mantiene: `Σ compute_outflows(source=X) == compute_cash_box()[f'{X}_out']` (`ConciliacionCajaTests` y la prueba nueva en verde).

## Fuera de alcance

- Recalcular comisiones cobradas antes del cambio (decisión de Juan; ver la nota en las preguntas).
- Excepciones por categoría o por palabra del nombre ("todo lo que diga color"). La excepción es por servicio concreto.
- Cambiar el porcentaje base de Frank (sigue en 50 %, y `seed.py` lo sigue fijando).
- Cambiar cómo se reconoce a Frank por el nombre (pendiente P-M2 de la línea base).
- Quién puede cambiar el porcentaje **base** del perfil (hoy también lo cambia un admin). Se anota en `design.md` §3 como hallazgo; no se cambia aquí salvo que Juan lo pida.

## Preguntas abiertas para Cristian / Juan

- ~~**P-1 · ¿El 60 % sobre la mano de obra o sobre el total?**~~ **RESPONDIDA** (Juan, 11-dic-2026): "Sobre todo." Los materiales no bajan la base en Color y Keratina.
- ~~**P-2 · ¿Desde qué fecha?**~~ **RESPONDIDA** (Juan, 11-dic-2026): "Desde ahorita que se hace el cambio", es decir, desde los cobros posteriores al despliegue.
- ~~**P-3 · ¿Se suben al 60 % los Color ya cobrados y sin pagar?**~~ **RESPONDIDA** (Juan, 11-dic-2026): "Los ya pagados ya quedan atrás." No se recalcula nada anterior al cambio. *Nota:* si algún día quieren subir al 60 % lo cobrado antes y aún sin pagar, es un comando aparte, de una sola vez.
- ~~**P-4 · Si una cita de Color o Keratina la atiende otro barbero por excepción, ¿qué porcentaje cobra?**~~ **RESPONDIDA** (Juan, 11-dic-2026): "con el 50 o con el correspondiente puesto por el administrador", es decir, el % de su perfil (la excepción es solo de Frank). Con la spec 002 el sistema ya no deja asignarle esos servicios a otro, así que solo pasaría con citas viejas.
  - **Propuesta base aplicada** (11-dic-2026, falta confirmación de Juan): la excepción es de cada barbero. Si otro barbero cobra un Color o una Keratina, gana el % de su perfil (prueba `ComisionPorServicioTests.test_otro_barbero_no_cambia`). Si Juan decide otra cosa, basta con agregarle a ese barbero su excepción desde el modal de Barberos.
- **Para que lo vean los socios (no es pregunta, es la consecuencia de P-1):** en un Color de $200.000 con $60.000 de materiales, al local le quedan $20.000 (hoy, $70.000). Si los materiales pasan del 40 % del total, el local pierde plata en ese servicio (`design.md` §2.E).
