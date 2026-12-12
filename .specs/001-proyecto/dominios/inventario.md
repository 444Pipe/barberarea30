# Dominio: inventario

## Modelos (`apps/inventory/models.py`)

- `InventoryItem` (`:5-45`): `name`, `category` (`beverage`, `hair_product`, `consumable`, `other`), `image`, `unit`, `quantity` (decimal), `minimum_stock` (default 5), `cost_per_unit`, `sale_price`, `is_active`.
- `ServiceInventoryItem` (`:47-66`): receta, cuánto de cada producto consume un servicio (`quantity_per_service`).
- `InventoryMovement` (`:68-104`): `in`, `out`, `adjustment`, `purchase`, `waste`; guarda cantidad, antes, después, cita opcional, quién y nota (máx. 300).
- `InventorySale` (`apps/cashflow/models.py:305-336`): venta directa de un producto; `total_price = quantity × unit_price` en `save()`; entra a la caja y al cierre diario.

## Flujos

- **Consumo por servicio**: el checkout descuenta la receta del servicio y registra un movimiento `out` por producto; si el stock quedaría negativo lo deja en 0, pero el movimiento registra la cantidad completa (`apps/cashflow/services.py:1351-1371`).
- **Reverso al rechazar una venta**: devuelve la cantidad del movimiento original (no la que realmente se descontó) y marca el original `[revertido venta #id]` (`apps/cashflow/views.py:1272-1310`). Con stock truncado a 0, el reverso **infla** el stock (`P-M13`).
- **Consumibles que registra el barbero** desde su cita (`apps/inventory/views.py:293-371`): solo en sus propias citas; descuenta con tope en 0.
- **Venta directa** (`POST /api/admin/cashflow/inventory-sales/`, `apps/cashflow/views.py:1488-1566`): operativo y socios; rechaza si no hay stock suficiente; descuenta con `F()`; precio = `item.sale_price`; bitácora.
- **CRUD y ajustes** (`apps/inventory/views.py:33-261`): operativo y socios; imagen validada (`_validate_product_image`).
- **Compras de inventario** como gasto: egreso tipo `inventory`, solo socios (ver [salidas-de-dinero.md](salidas-de-dinero.md)). No suma stock por sí solo.
- `Service.includes_beverage` no descuenta nada: el campo no lo lee ningún código (`P-B9`).

## Endpoints (`/api/admin/inventory/`, `apps/inventory/urls_admin.py`)

| Ruta | Permiso |
| --- | --- |
| `GET items/` | `IsBarberOrAbove` |
| `POST items/create/`, `POST items/<id>/update/`, `POST items/<id>/delete/`, `POST <id>/adjust/` | operativo y socios |
| `GET consumables/`, `POST consumables/<booking_id>/` | `IsBarberOrAbove` (barbero: solo sus citas) |

Página `/admin-panel/inventory/`: `operational_admin_required` (`apps/users/views.py:572-590`). El rol `admin` no entra aunque `can_manage_inventory` diga que sí (`P-M1`).

## Invariantes

- Una venta de inventario no deja stock negativo (`apps/cashflow/views.py:1523-1527`).
- Un consumo ya revertido no se revierte otra vez (marca en `notes`).

## Pruebas

No hay clase de prueba de inventario.

## Huecos de prueba

- Consumo por receta en el checkout y su reverso al rechazar (BIZ-07 de la auditoría).
- Venta directa: stock insuficiente, método de pago, entrada a la caja.
- Permisos de consumibles por barbero (SEC-08 de la auditoría).
