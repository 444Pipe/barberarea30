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

| # | Spec | Estado | Qué falta para empezar |
| --- | --- | --- | --- |
| 001 | [Línea base del proyecto](001-proyecto/README.md) | Vigente (11-dic-2026, `HEAD` `8154537`) | Nada: es documentación viva. Riesgos de prioridad Alta en [pendientes.md](001-proyecto/pendientes.md) |
| 002 | [Servicio de keratina (4 h, precio por valoración)](002-servicio-keratina/requirements.md) | Borrador | Que Cristian diga quién la hace, si se deja Color y qué precio ve el cliente |
| 003 | [La galería no deja borrar fotos](003-galeria-no-deja-borrar/requirements.md) | Borrador | Confirmar con Cristian que lo intentó desde el celular |
| 004 | [Pago de quincena con fecha de corte](004-pago-quincena-con-corte/requirements.md) | Borrador | Quincena por fecha de cobro o de servicio; quién asume el descuento de promo |
| 005 | [Perfil de Cristian como barbero independiente](005-perfil-cristian/requirements.md) | Borrador | Las decisiones de la sección "Preguntas para Juan y Cristian" |

## Origen

- 002–004 salen de la conversación con Cristian del 11-dic-2026 (keratina,
  caso Santiago pagado con vales, captura de "Nuestros trabajos").
- 005 sale del pedido de Juan del 11-dic-2026: un perfil aparte para Cristian
  como trabajador independiente, con contabilidad propia que solo ven él y
  soporte.
