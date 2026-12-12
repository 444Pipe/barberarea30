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
| 002 | [Servicio de keratina (4 h, precio por valoración)](002-servicio-keratina/requirements.md) | Borrador | Ya respondido: la hace solo Frank y Color se queda. Falta qué precio ve el cliente y el horario del domingo |
| 003 | [La galería no deja borrar fotos](003-galeria-no-deja-borrar/requirements.md) | Borrador | Confirmar con Cristian que lo intentó desde el celular |
| 004 | [Pago de quincena con fecha de corte](004-pago-quincena-con-corte/requirements.md) | **En pausa** | Juan, 11-dic-2026: "el tema de la quincena ya quedó resuelto". Se conserva por si vuelve a pasar |
| 005 | [Perfil de Cristian como barbero independiente](005-perfil-cristian/requirements.md) | Borrador (decisiones de Juan del 11-dic incluidas) | Para desplegar: usuario y nombre público, correo, "Ocupado" o invisible en el panel del local, si entra en "El primero libre" y si `soporte_tecnico` también es soporte |
| 006 | [Comisión por servicio: Frank 60 % en Color y Keratina](006-comision-por-servicio/requirements.md) | Borrador | Si el 60 % va sobre la mano de obra o el total, y desde qué fecha. Requiere arreglar antes `fix-frank-history` (P-A2) |

## Origen

- 002–004 salen de la conversación con Cristian del 11-dic-2026 (keratina,
  caso Santiago pagado con vales, captura de "Nuestros trabajos").
- 005 sale del pedido de Juan del 11-dic-2026: un perfil aparte para Cristian
  como trabajador independiente, con contabilidad propia que solo ven él y
  soporte.
- 006 sale del mensaje de Cristian del 11-dic-2026 (8:15 p. m.): "Solo en
  Color y en Keratina a Franco el 60 % para él; lo demás, planchado y corte,
  el 50 %. Él es el único que está haciendo color y keratina."
