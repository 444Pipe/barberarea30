# Traslados de barberos entre sedes: requisitos

**Pedido por:** Cristian (socio), dic-2026.
**Pedido textual:** "que el sistema deje que un barbero se pueda trasladar a una
sede a trabajar y se pueda de sede en sede. Que uno de Cumaral se pueda ir pa'
Restrepo y así. A veces un fin de semana le toca a uno en Restrepo, después el
otro finde en Cumaral."

## Contexto

Área 30 tiene sede en **Restrepo** y en **Cumaral**. Los barberos rotan entre
ellas, sobre todo los fines de semana y a veces en semanas alternas.

Hoy el sistema solo conoce **una** barbería (`Barbershop`). Todo el código usa
`Barbershop.objects.first()` y la web pública es la de Restrepo. Además hay dos
filas de barbería que son la misma sede de Restrepo: `seed.py` crea "Area 30" y
`seed_services` crea "Área 30 Barber Club".

## Glosario

- **Sede:** un local de Área 30 (Restrepo, Cumaral). En el código es `Barbershop`.
- **Sede principal:** la de Restrepo (la fila más antigua). Es la que atiende la
  web pública hoy.
- **Sede base:** donde trabaja normalmente un barbero.
- **Traslado:** periodo en que un barbero trabaja en otra sede (fechas, días de
  la semana y cada cuántas semanas).

## Historias y criterios de aceptación

### H1. Sedes registradas
Como socio quiero tener registradas las sedes (Restrepo, Cumaral) para poder
mover barberos entre ellas.

- **1.1** CUANDO arranca el sistema por primera vez con este cambio, EL SISTEMA
  DEBE dejar una sola sede de Restrepo activa (la principal). Las filas
  duplicadas se desactivan y sus barberos y perfiles pasan a la principal, sin
  borrar nada.
- **1.2** CUANDO un socio (superadmin) crea una sede con su ciudad, EL SISTEMA
  DEBE guardarla y mostrarla en la lista de sedes.
- **1.3** CUANDO alguien que no es socio intenta crear o editar una sede, EL
  SISTEMA DEBE rechazarlo (403).
- **1.4** CUANDO se intenta desactivar la sede principal, o una sede con
  barberos de base o traslados futuros, EL SISTEMA DEBE impedirlo y decir por qué.

### H2. Sede base del barbero
- **2.1** CUANDO se crea un barbero, EL SISTEMA DEBE asignarle la sede
  principal como base, salvo que se elija otra.
- **2.2** CUANDO un admin cambia la sede base de un barbero, EL SISTEMA DEBE
  guardarla y aplicarla a todos los días sin traslado.

### H3. Programar traslados
Como admin u operativo quiero decir "Fulano trabaja en Cumaral los sábados y
domingos, un finde sí y otro no, de tal fecha a tal fecha".

- **3.1** CUANDO un admin (admin, operativo o socio) registra un traslado con
  sede destino, fecha desde, fecha hasta, días de la semana y "cada N semanas"
  (1 o 2), EL SISTEMA DEBE guardarlo.
- **3.2** CUANDO "cada 2 semanas" está activo, EL SISTEMA DEBE aplicar el
  traslado solo en la semana de la fecha inicial y de ahí una sí y otra no.
- **3.3** CUANDO dos traslados cubren el mismo día, EL SISTEMA DEBE usar el más
  reciente. Así se puede decir "este finde se queda en Restrepo" encima de una
  rotación.
- **3.4** CUANDO se crea un traslado y el barbero ya tiene citas activas en
  esos días, EL SISTEMA DEBE guardarlo igual y listar esas citas para que
  alguien llame al cliente. No las cancela ni las mueve.
- **3.5** CUANDO se borra un traslado, EL SISTEMA DEBE devolver al barbero a
  su sede base en esos días.
- **3.6** CUANDO un barbero (rol barber) intenta crear o borrar traslados, EL
  SISTEMA DEBE rechazarlo (403).
- **3.7** CUANDO las fechas son inválidas, el rango es al revés, pasa de 365
  días o no aplica a ningún día, EL SISTEMA DEBE responder 400 con un mensaje claro.

### H4. La web de reservas respeta la sede
- **4.1** CUANDO un cliente consulta horas en la web (sede principal) para un
  día en que el barbero está trasladado a otra sede, EL SISTEMA DEBE mostrar ese
  día sin horas para él e indicar en qué sede está ("En Cumaral este día").
- **4.2** CUANDO un barbero de otra sede está trasladado a la sede principal un
  día, EL SISTEMA DEBE ofrecerlo en la web ese día con su horario normal.
- **4.3** CUANDO llega una reserva para un barbero que ese día está en otra
  sede, EL SISTEMA DEBE rechazarla (409) aunque la página esté desactualizada.
- **4.4** CUANDO el cliente elige "El primero libre", EL SISTEMA DEBE asignar
  solo entre barberos que estén en la sede ese día.
- **4.5** CUANDO el personal registra un walk-in en el panel, EL SISTEMA NO
  DEBE bloquearlo por sede (es algo que ya está pasando en el local).
- **4.6** EL SISTEMA DEBE listar en la web de reservas a los barberos con base
  en la sede principal y a los de otras sedes que tengan un traslado vigente o
  futuro a ella. Un barbero de Cumaral sin traslados a Restrepo no aparece.
- **4.7** CUANDO se carga la página de inicio, EL SISTEMA DEBE mostrar en "el
  equipo" solo a los barberos con base en la sede principal.

### H5. El barbero ve dónde le toca
- **5.1** CUANDO un barbero abre su agenda y un día está trasladado, EL SISTEMA
  DEBE marcar ese día con la sede ("En Cumaral").
- **5.2** CUANDO hay más de una sede, la tarjeta de cada barbero en el panel
  DEBE mostrar su sede base y, si hoy está en otra, dónde está hoy.

### H6. Sin límite de barberos (decisión del dueño, 1-dic-2026)
- **6.1** CUANDO un admin o socio crea un barbero, EL SISTEMA DEBE permitirlo
  sin importar cuántos haya (antes el tope era 8).

## Decisiones del dueño (1-dic-2026)

| # | Pregunta | Respuesta |
| --- | --- | --- |
| P1 | ¿Cumaral recibe reservas por esta web? | **Sí, por esta web.** → Fase 2 (H7). |
| P2 | ¿La plata de Cumaral va en la misma caja? | **En Cumaral no hay caja: solo reservas.** → Fase 2 (H8). |
| P3 | ¿Los barberos de Cumaral cuentan en el límite de 8? | **Quitar el límite.** → H6, hecho en Fase 1. |
| P4 | ¿Quién puede programar traslados? | Sin respuesta: admin, operativo (Frank) y socios, igual que los horarios de trabajo. Crear y editar sedes: solo socios. |

## Fase 2: Cumaral recibe reservas, sin caja

### H7. Reservar en Cumaral por la web
- **7.1** CUANDO hay más de una sede activa, la página `/reservar/` DEBE pedir
  primero la sede (Restrepo / Cumaral). Con una sola sede no se muestra nada nuevo.
- **7.2** CUANDO el enlace trae `/reservar/?sede=cumaral` (o el id), la sede
  DEBE venir elegida, para compartirlo en el Instagram o WhatsApp de cada sede.
- **7.3** CUANDO el cliente elige una sede, EL SISTEMA DEBE mostrar solo los
  barberos que están en esa sede ese día (base + traslados) y guardar la cita
  con esa sede.
- **7.4** El resumen de la reserva, el correo de confirmación, el recordatorio
  y la página de la cita del cliente DEBEN decir la sede y su dirección.
- **7.5** Los botones de WhatsApp de la reserva (servicios a consulta, "escríbenos")
  DEBEN ir al WhatsApp de la sede elegida; si la sede no tiene, al de Restrepo.
- **7.6** En el panel, la lista de citas y la agenda DEBEN mostrar la sede de
  cada cita y poder filtrar por sede.
- **7.7** Los socios DEBEN poder poner la dirección y el WhatsApp de cada sede.

### H8. Cumaral no lleva caja
- **8.1** Solo la sede principal (Restrepo) lleva caja. Las citas de otras
  sedes NO DEBEN aparecer como "por cobrar" en Caja, ni en la alerta de
  servicios sin cerrar, ni bloquear el cierre del día.
- **8.2** Las citas de Cumaral **no se cierran**: quedan como están y solo
  sirven para agendar (P5). Por eso ninguna pantalla ni alerta de caja DEBE
  tratarlas como pendientes de cobro.
- **8.3** Por no tener venta, las citas de Cumaral no generan comisión en el
  sistema ni sellos de la tarjeta de sellos (que cuenta solo ventas aprobadas).

### Fuera de alcance
- Días especiales del local (`BlockedDate`) por sede: siguen aplicando a todas.
- Estadísticas y ROI por sede (Cumaral no tiene ventas que sumar).

### Decisiones de la Fase 2

| # | Pregunta | Respuesta (1-dic-2026) |
| --- | --- | --- |
| P5 | ¿Quién marca "atendida" una cita de Cumaral? | **Nadie: se quedan así**, solo sirven para agendar. |
| P6 | ¿Cuándo se construye la Fase 2? | **Esperar a que Cristian revise esta spec.** |
