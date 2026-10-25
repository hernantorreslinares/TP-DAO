# Sistema local de ventas e inventario

Sistema local en Python, Flet y SQLite.

## Ejecutar

Requiere Python 3.10 o posterior y Flet 0.28.3. Desde `appVentas/` instalá las dependencias:

```powershell
python -m pip install -r requirements.txt
```

La instalación incluye el cliente de escritorio de Flet. CSV no requiere otra dependencia. Para exportar PDF instalá ReportLab con `python -m pip install reportlab`.

```powershell
python main.py
```

El comando crea o actualiza `data/inventario.sqlite3` y abre una ventana local Flet. No se usa navegador, Flask, inicio de sesión ni servidor remoto. El archivo local de datos está ignorado por Git. Ejecutá el comando desde `appVentas/` en una computadora con entorno gráfico.

## Uso de la interfaz

1. Usá la navegación lateral. **Resumen** muestra unidades disponibles, pendientes, alertas de mínimo y bultos recibidos por verificar.
2. En **Locales y CD**, **Categorías**, **Proveedores** y **Productos**, cargá y modificá el catálogo. Debe haber un único CD. Los precios y costos se ingresan en centavos enteros; los proveedores de un producto se indican mediante IDs separados por coma.
3. En **Existencias**, filtrá por local y producto. **Disponible** es vendible; **pendiente** corresponde a bultos recibidos sin verificar. La consulta también muestra saldos en cero y alertas de mínimo.
4. En **Reposiciones**, agregá varios productos y creá la orden dirigida a un local. En **Remitos**, vinculá un número a la reposición. En **Bultos**, creá el bulto, seleccioná su fila y agregá contenido de la misma reposición. Luego precintá, despachá, recibí y verificá o rechazá según el control del precinto. El rechazo por precinto violado pide confirmación. La pantalla muestra estados, contenido e historial.
5. En **Ventas**, agregá uno o varios productos y pagos cuya suma coincida con el total; al confirmar se muestra el número de comprobante. La tabla permite seleccionar una venta y ver sus detalles. En **Devoluciones**, elegí esa venta, cargá los renglones y cantidades y marcá cada producto como vendible o dañado. Los dañados no vuelven al disponible.
6. En **Reportes**, elegí uno de los cuatro reportes. Las fechas usan `AAAA-MM-DD` y son inclusivas. Aplicá local y, en ingresos, medio de pago. Consultá antes de exportar a CSV o PDF.

Las validaciones se muestran en diálogos. Cada operación de negocio conserva además las validaciones y transacciones de los servicios. La interfaz no ejecuta SQL.

La interfaz usa una presentación clara orientada a operaciones: un resumen superior muestra unidades disponibles, pendientes, alertas de stock mínimo y bultos recibidos que esperan verificación. En existencias se ven el mínimo y la alerta de cada producto; las filas logísticas distinguen preparación, recepción pendiente, verificación y rechazo con colores y texto. Las tablas admiten desplazamiento horizontal para conservar legibles todas las columnas.

## Estructura

- `main.py`: entrada que prepara la base local y abre Flet.
- `inventario/ui_flet.py`: navegación, formularios y tablas Flet conectados a servicios.
- `inventario/domain.py`: tipos del dominio y estados de bulto (State).
- `inventario/database.py`: conexiones e inicialización SQLite.
- `inventario/schema.sql`: tablas, relaciones, restricciones y triggers.
- `inventario/dao.py`: consultas iniciales de ubicaciones y catálogo (DAO).
- `inventario/sales_service.py`: operaciones transaccionales de ventas, cobros, comprobantes y devoluciones.
- `inventario/report_dao.py` y `inventario/reporting.py`: consultas de reportes y cálculos/exportación independiente de UI.
- `tests/`: pruebas automáticas de ventas, devoluciones, logística integrada y reportes.
- `data/`: base creada en la primera ejecución.

## Decisiones de esta etapa

- Cada producto pertenece a una categoría y puede vincularse con varios proveedores; un proveedor puede suministrar varios productos.
- Los proveedores se identifican por CUIT, y los productos por código/SKU; ambos son únicos.
- Se admite asignación/embalaje parcial: la línea conserva lo solicitado y lo asignado, que nunca puede exceder lo pedido.
- Los importes se guardan como centavos enteros para evitar errores de redondeo binario.
- Los saldos separan cantidad disponible de cantidad pendiente de verificación. El rechazo no se convierte en disponible; se conserva como estado logístico y el flujo de movimientos lo registrará en la etapa operativa.
- El control del precinto se guarda en cada bulto, porque un remito puede contener varios bultos con resultados distintos.
- El remito conserva un estado agregado que sigue el avance más lento de sus bultos: Preparado, Precintado, En tránsito y Recibido. Al terminar, queda Verificado si todos los bultos se verificaron, Rechazado si todos se rechazaron y Parcialmente rechazado si hay resultados mixtos.
- El stock solo se habilita por bulto cuando ese bulto está Verificado; el estado agregado del remito nunca habilita stock por sí mismo.
- La suma del contenido de los bultos por línea de reposición no puede superar lo solicitado. SQLite valida tanto altas como modificaciones de contenido.
- El historial registra el estado inicial Preparado y cada transición. SQLite impide actualizar o borrar eventos y valida la secuencia y la concordancia entre control del precinto y resultado final.
- Al inicializar, una base creada con la versión anterior recibe la nueva columna por bulto y copia a cada bulto el resultado que antes figuraba en su remito, si existía.

## Ventas y devoluciones

`SalesService.register_sale(local_id, lineas, pagos)` recibe `SaleLineInput(product_id, cantidad)` y `PaymentInput(medio, centavos, referencia)`; acepta pagos divididos si su suma coincide con el total. Genera un comprobante `T-...` único y congela precio/costo por producto en el detalle.

`SalesService.refund_sale(venta_id, lineas, medio, motivo)` recibe `RefundLineInput(id_detalle_venta, cantidad, "VENDIBLE" o "DANADO")`. Devuelve al saldo disponible solo los productos vendibles; los dañados quedan registrados como merma. El reintegro usa el precio histórico de venta y no puede exceder cantidades ni cobros todavía disponibles.

Ejecutar pruebas con:

```powershell
python -m unittest discover -s tests -v
```

Las operaciones de venta y devolución incluyen sus efectos sobre stock, movimientos de caja, comprobante y trazabilidad en una única transacción.

La suite de integración usa una base temporal aislada y crea el inventario únicamente con reposiciones, bultos, recepción y verificación; no inicializa saldos directamente.

## Reportes

`ReportService` ofrece `revenue(inicio, fin, local_id, medio)`, `product_margin(inicio, fin, local_id)`, `stock_levels(local_id)` y `rejected_packages(inicio, fin, local_id)`. Las fechas son inclusivas en formato ISO `YYYY-MM-DD`. Los importes se expresan en centavos.

Ingresos muestra cobros, reintegros y neto por fecha/local/medio. El margen usa los precios y costos congelados en cada venta y descuenta cantidades devueltas. Existencias separa disponible de pendiente y compara solo el disponible con el mínimo. El reporte de bultos muestra cantidad involucrada en el rechazo y, en otra columna, la merma medida explícitamente mediante movimientos `RECHAZO_LOGISTICO`; no supone que todo lo rechazado se perdió ni suma la merma otra vez al rechazo.

La exportación implementa Strategy mediante `CSVExportStrategy` (sin dependencias) y `PDFExportStrategy`. PDF requiere ReportLab (`python -m pip install reportlab`); si falta, el CSV continúa disponible.

Ejecutar la suite completa:

```powershell
python -m unittest discover -s tests -v
```
