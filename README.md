# Sistema local de ventas e inventario

Sistema local en Python, Flet y SQLite.

## Ejecutar

Requiere Python 3.10 o posterior y Flet 0.28.3. Desde `appVentas/` instalá las dependencias:

```powershell
python -m pip install -r requirements.txt
```

La instalación incluye el cliente de escritorio de Flet y ReportLab para exportar PDF. Usá el mismo `python` para instalar y ejecutar la aplicación.

```powershell
python main.py
```

El comando crea o actualiza `data/inventario.sqlite3` y abre una ventana local Flet. No se usa navegador, Flask, inicio de sesión ni servidor remoto. El archivo local de datos está ignorado por Git. Ejecutá el comando desde `appVentas/` en una computadora con entorno gráfico.

Si modificás el código mientras la app está abierta con `python main.py`, cerrá la ventana y ejecutá el comando otra vez: esa forma de inicio no recarga automáticamente los cambios. Las operaciones ya guardadas en SQLite permanecen.

## Datos de muestra

### Base comercial simulada independiente

Para probar la aplicación con un supermercado de cinco sucursales y 90 días de actividad, desde `appVentas/` ejecutá:

```powershell
python scripts/seed_comercial.py
python main.py --demo
```

El primer comando crea `data/inventario_demo.sqlite3`; el segundo abre **esa** base. `python main.py` sigue abriendo `data/inventario.sqlite3`. La base activa no recibe las operaciones simuladas. Antes de generar la demostración, el cargador deja un respaldo fechado de la base activa en `data/`. Si el archivo de demostración ya existe, el cargador se detiene sin borrarlo, actualizarlo ni duplicar registros. Para conservar una demostración existente y generar otra, mové o renombrá ese archivo antes de repetir el comando; no reemplaces el archivo activo.

La carga contiene 1 CD documental sin stock administrado, 5 sucursales plausibles de Córdoba, 10 categorías, 100 productos, 15 proveedores con identificadores **SIMCUIT** no fiscales, 40 reposiciones, 38 remitos, 58 bultos, 500 ventas y 22 devoluciones. Los códigos `SIM-`, comprobantes `SIM-TICKET-`, remitos `SIM-REM-` y bultos `SIM-BUL-` identifican datos simulados. Las ventas tienen varios productos, cuatro medios de pago y algunos cobros combinados. Los bultos incluyen preparación, precintado, tránsito, recepción pendiente, verificación y rechazo; solo los verificados habilitan stock. Hay entregas parciales, stock bajo mínimo y productos sin stock.

Los precios y su procedencia figuran producto por producto en [precios_demo.csv](documentacion/precios_demo.csv): 22 precios observados y 78 estimados. **Observado** indica un precio minorista publicado en la fuente citada al consultarla el 03-11-2026; **Estimado para demostración** es una cifra orientativa basada en surtidos comparables, no un precio verificado de ese artículo. Todos los costos de adquisición son estimaciones por categoría. Las 20 referencias más rotativas tienen un precio histórico inicial estimado y una actualización a mitad del período; cada venta guarda el precio y costo vigentes al registrarse. Las operaciones y las direcciones genéricas no representan transacciones ni domicilios reales. Los proveedores son nombres ficticios y sus identificadores no tienen validez fiscal. Los valores minoristas pueden variar por sucursal y promoción.

El script usa una semilla fija para la distribución simulada y toma la fecha local de ejecución como final de los 90 días. Genera primero el stock mediante logística, luego ventas y devoluciones en orden temporal. Las verificaciones automáticas incluyen integridad de SQLite, claves foráneas, cantidades, saldos, caja, remitos y fechas; también consultan los reportes y el tablero. Si alguna falla, no se publica la base incompleta.

Si querés repetir la comprobación:

```powershell
python -m unittest discover -s tests -v
```

El cargador no crea compras ni administra existencias del CD: conserva el alcance documental del Centro de Distribución. Las fuentes citadas son referencias de precios, no acuerdos con proveedores ni costos reales.

### Ejemplos mínimos anteriores

Para cargar ejemplos en la base local antes de abrir la app:

```powershell
python seed_demo.py
python main.py
```

La carga agrega 2 locales, 3 categorías, 3 proveedores, 6 productos, 6 remitos con 8 bultos, 2 ventas y 1 devolución. Hay stock verificado, mercadería pendiente, un bulto rechazado y estados logísticos intermedios. Los productos usan códigos como `CAF-250` y `ARR-1000`; los remitos y comprobantes usan `REM-` y `COMP-`. Si ya existían datos de muestra con el prefijo anterior, el script renombra sus identificadores dentro de una transacción y conserva sus ventas, movimientos y relaciones. También puede ejecutarse nuevamente sin duplicar los ejemplos. Si la app ya estaba abierta, cerrala y volvé a abrirla para ver los nuevos nombres.

## Uso de la interfaz

1. Usá el botón **Menú** de la barra superior para desplegar las secciones. **Resumen** muestra unidades disponibles, pendientes, alertas de mínimo y bultos recibidos por verificar.
2. En **Locales y CD**, **Proveedores** y **Productos**, pulsá **Nuevo** para abrir el formulario de alta; seleccionar una fila abre su edición. En **Categorías** también podés cargar y modificar el catálogo. Debe haber un único CD. Los precios y costos se ingresan en pesos: `1.234,50` representa mil doscientos treinta y cuatro pesos con cincuenta centavos. Los puntos de miles se agregan mientras escribís. Los proveedores de un producto se indican mediante CUIT separados por coma. En **Productos**, lo que escribas en el formulario queda como borrador al cambiar de pantalla y volver mientras la app siga abierta. **Guardar** registra el producto y **Nuevo** descarta el borrador.
3. En **Existencias**, filtrá por local y producto. **Disponible** es vendible; **pendiente** corresponde a bultos recibidos sin verificar. La consulta también muestra saldos en cero y alertas de mínimo.
4. En **Reposiciones**, elegí local, producto y cantidad, pulsá **Agregar producto** para cada renglón y después **Crear reposición**. La orden muestra solicitado, embalado vigente, verificado, rechazado y habilitado. **Continuar: crear remito** abre Remitos con esa orden seleccionada. En **Bultos**, creá uno o más bultos del remito y asignales contenido mientras estén Preparados. Podés agregar otra cantidad del mismo producto al mismo bulto mientras no supere lo solicitado. Si ya verificaste o rechazaste un bulto y todavía quedan cantidades solicitadas, podés crear otro bulto sobre el mismo remito; el límite suma todos los bultos no rechazados. Precintá todos los bultos preparados antes del despacho. Despachá, recibí y verificá o rechazá cada bulto según el control del precinto. Al pulsar **Verificar** en un bulto recibido intacto, el sistema controla automáticamente su remito y pasa el contenido de ese bulto de pendiente a disponible, dentro de una única transacción. No requiere volver a Remitos ni esperar los demás bultos. El rechazo por precinto violado pide confirmación. La pantalla muestra estados, contenido e historial.
5. En **Ventas**, elegí un local: el selector muestra solo los productos que tienen stock disponible y verificado allí, junto con cantidad y precio. Agregá uno o varios productos y después los pagos. La pantalla de cobro muestra el total, lo recibido y el saldo o vuelto; el importe recibido debe cubrir el total. Si sobra efectivo, se muestra el vuelto y ese excedente no entra en caja. Ingresá los pagos en **pesos** (`55` equivale a `$55,00`); el campo agrega los puntos de miles mientras escribís. Podés quitar renglones o pagos cargados por error. Al confirmar se muestra el número de comprobante. La tabla permite seleccionar una venta y ver sus detalles. En **Devoluciones**, elegí esa venta, cargá los renglones y cantidades y marcá cada producto como vendible o dañado. Los dañados no vuelven al disponible. Debajo del formulario, **Historial de devoluciones** muestra fecha, comprobante, venta, local, reintegro y medio; sus detalles se muestran únicamente al pulsar **Ver detalle**. Filtrá con fechas inclusivas `DD-MM-AAAA` o con parte del comprobante o el ID exacto de la venta; pulsá **Buscar**. El botón de calendario junto a cada fecha permite elegirla sin escribirla. **Ver detalle** muestra productos, cantidades, condición y motivo. **Limpiar filtros** vuelve a mostrar todo el historial. Los importes del historial se muestran en pesos.
6. En **Reportes**, elegí uno de los cuatro reportes. Las fechas visibles usan `DD-MM-AAAA`, son inclusivas y se pueden elegir con los botones de calendario junto a **Desde** y **Hasta**. Aplicá local y, en ingresos, medio de pago; **Todos** quita ese filtro. Consultá antes de exportar a CSV o PDF. Si no hay filas para los filtros elegidos, la pantalla lo indica. Los títulos de columnas, los medios de pago y los encabezados exportados aparecen en español; los importes del reporte se expresan en centavos.

Las confirmaciones y validaciones aparecen en una franja de texto dentro de la pantalla, sin tapar el formulario; el rechazo logístico usa una confirmación explícita. Cada operación de negocio conserva además las validaciones y transacciones de los servicios. La interfaz no ejecuta SQL.

La interfaz usa una presentación clara orientada a operaciones: un resumen superior muestra unidades disponibles, pendientes, alertas de stock mínimo y bultos recibidos que esperan verificación. En existencias se ven el mínimo y la alerta de cada producto; las filas logísticas distinguen preparación, recepción pendiente, verificación y rechazo con colores y texto. Las tablas admiten desplazamiento horizontal para conservar legibles todas las columnas.

La ventana se adapta al ancho disponible: la navegación está en un botón **Menú** desplegable en la barra superior, sin ocupar una columna lateral y los campos y botones se apilan con el ancho de su panel. Las tablas se convierten en tarjetas con etiquetas y acciones; al ampliar la ventana vuelven a ser tablas. El cambio de tamaño conserva los valores escritos. Los importes se muestran en pesos, aunque los servicios y SQLite siguen almacenándolos en centavos para conservar los cálculos existentes.

Los listados muestran inicialmente cinco registros. Cuando tienen ID se eligen los cinco más recientes, conservando el orden de la tabla; los resultados calculados sin ID muestran las primeras cinco filas según su orden. **Ver todos** despliega el listado completo y **Ver últimos 5** vuelve a limitarlo, sin reconstruir la ventana. El contador indica cuántos registros se ven del total. La exportación de reportes conserva todas las filas de los filtros, aunque la vista esté reducida.

## Estructura

- `main.py`: entrada que prepara la base local y abre Flet.
- `seed_demo.py`: carga repetible de datos de muestra mediante los servicios.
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
- El `status` agregado del remito describe el avance de sus bultos, pero no es su control documental. El campo `document_status` registra ese control: Pendiente hasta la primera verificación aceptada; Verificado automáticamente al verificar un bulto; Rechazado si todos los bultos fueron rechazados. Cada bulto aceptado libera su propio stock una sola vez al pulsar Verificar, aunque otros bultos sigan en tránsito. Un remito mixto libera únicamente los bultos aceptados. Mientras queden cantidades solicitadas, se pueden agregar nuevos bultos al mismo remito, incluso después de verificar otro; cuando no quedan cantidades pendientes, el remito queda cerrado para nuevos bultos. Si el remito fue completamente rechazado, se usa otro remito de la misma reposición.
- La suma vigente del contenido de bultos no rechazados por línea de reposición no puede superar lo solicitado. Las cantidades rechazadas permanecen en el historial y liberan capacidad para un envío posterior. SQLite protege la pertenencia de la línea, el contenido, la secuencia y la integridad de cantidades.
- La orden pasa de BORRADOR a PREPARANDO, DESPACHADA y CERRADA según el avance. CERRADA significa que la cantidad habilitada de cada línea cubre lo solicitado; un rechazo deja faltantes pendientes de reenvío.
- Los proveedores se identifican por CUIT sin puntos, guiones ni espacios. La migración detecta colisiones antes de instalar el índice único y exige corregirlas manualmente; no fusiona registros.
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

La suite de integración usa una base temporal aislada y crea el inventario únicamente con reposiciones, bultos, recepción, verificación del bulto con control automático del remito; no inicializa saldos directamente.

## Reportes

`ReportService` ofrece `revenue(inicio, fin, local_id, medio)`, `product_margin(inicio, fin, local_id)`, `stock_levels(local_id)` y `rejected_packages(inicio, fin, local_id)`. Las fechas son inclusivas en formato ISO `YYYY-MM-DD`. Los importes se expresan en centavos.

Ingresos muestra cobros y reintegros en la fecha de cada movimiento de caja, por local y medio. El margen toma la venta en su fecha y la devolución en la fecha del reintegro, usando siempre precio y costo históricos del detalle. Una devolución vendible recupera su costo estimado; una dañada conserva el costo consumido como pérdida y resta el importe reintegrado. Los filtros y el resumen usan días de Argentina (UTC−3); SQLite conserva las marcas originales en UTC. Existencias separa disponible de pendiente y compara solo el disponible con el mínimo. El reporte de bultos muestra cantidad involucrada en el rechazo y, en otra columna, la merma medida explícitamente mediante movimientos `RECHAZO_LOGISTICO`; no supone que todo lo rechazado se perdió ni suma la merma otra vez al rechazo.

El CD funciona como origen documental de la reposición. Este alcance no incluye compras ni un saldo de origen del CD que se descuente al despachar; no se presenta como inventario integral CD-locales. El reporte obligatorio informa los bultos rechazados. La merma logística registrada se muestra por separado si existe un movimiento específico; la aplicación no ofrece todavía una operación para declararla. Las devoluciones dañadas sí generan movimientos de merma.

Antes de actualizar una base existente, guardá una copia del archivo `data/inventario.sqlite3`. Esta migración recalcula estados agregados y detecta colisiones de CUIT o movimientos de recepción duplicados sin resolverlos automáticamente. Las recepciones históricas que ya habían liberado stock se conservan; un remito histórico aún abierto queda marcado con `legacy_stock_exception=1` hasta completarse, sin duplicar sus movimientos. Esta marca no permite nuevas liberaciones sin el control del remito.

La exportación implementa Strategy mediante `CSVExportStrategy` y `PDFExportStrategy`. ReportLab figura en `requirements.txt`; si aún no está instalado, ejecutá `python -m pip install -r requirements.txt` con el mismo Python usado para `python main.py`.

Ejecutar la suite completa:

```powershell
python -m unittest discover -s tests -v
```

## Ajustes de uso de noviembre de 2026

- Categorías, proveedores y productos se consultan por ID ascendente. Agregar un producto repetido al pedido o carrito acumula cantidades y vuelve a validar el límite disponible.
- Ventas tiene tres vistas: Productos, Continuar al cobro e Historial de ventas. El cobro se habilita con al menos un producto; los detalles del historial aparecen al seleccionar una venta.
- Se ofrecen efectivo, débito, crédito y transferencia. Solo efectivo pide un importe recibido; los demás medios cubren el saldo pendiente. Se eliminó Referencia del formulario. Si el efectivo cubre $196 con $200, se entregan $4 y caja registra $196. Si falta dinero se informa “Importe Insuficiente”. Los pagos divididos siguen disponibles: se puede cargar efectivo parcial y cubrir el saldo electrónicamente.
- Las notificaciones verdes y rojas desaparecen después de cinco segundos. Los identificadores duplicados muestran mensajes en español.
- Seleccionar un remito solo se permite cuando está Preparado y abre Bultos con ese remito. La verificación y la actualización de stock se hacen desde el botón Verificar del bulto; no hay un botón adicional de control en Remitos.
- Los botones logísticos deshabilitados se muestran grises. En Devoluciones, cambiar la venta actualiza sus renglones sin Cargar detalles; el detalle del historial se abre mediante Ver detalle.
- La navegación permanece montada al cambiar de vista; los formularios se distribuyen según el ancho y las tablas admiten desplazamiento horizontal. Se verificaron anchos de 320, 800 y 1280 con eventos de Flet.

El menú se despliega sobre el contenido y se cierra al elegir una sección. Al redimensionar, se usa el ancho del evento de Flet para evitar conservar un diseño de escritorio en una ventana angosta. Se verificó visualmente a 420 píxeles, incluido el despliegue de las opciones.

### Verificación en un paso

El botón **Verificar** confirma el bulto recibido intacto, registra el control documental del remito y habilita únicamente las unidades de ese bulto. La operación se revierte completa si falla cualquier actualización. Repetir la verificación no duplica existencias ni movimientos. Para un bulto verificado con una versión anterior cuyo contenido aún sigue pendiente, el mismo botón permite completar la liberación una única vez, sin duplicar su historial. Las unidades de bultos recibidos sin verificar o rechazados no se habilitan.

## Documentación del proyecto

- [Plan y reglas de negocio](PLAN_TP_PARA_CODEX.md).
- [Tres diagramas UML de negocio en PDF](output/pdf/UML_NEGOCIO_TRES_DIAGRAMAS.pdf).
- [Visor UML con zoom](documentacion/uml/negocio/TRES_DIAGRAMAS.html).
- [Fuentes UML editables en PlantUML](documentacion/uml/negocio/TRES_DIAGRAMAS.puml).

La base local, sus respaldos y los datos temporales de pruebas se conservan en la computadora y están excluidos del repositorio.

## Resumen gerencial y operativo

Resumen tiene tres vistas: **General**, **Inventario y reposición** y **Logística y actividad**. Los filtros de sucursal, período y agrupación se conservan durante la sesión. Se actualiza al entrar, al cambiar filtros o con Actualizar; las consultas se ejecutan en segundo plano y las respuestas antiguas se descartan. La agrupación por semana comienza el lunes; los extremos solo incluyen días del rango. Los gráficos usan Flet 0.28.3, sin dependencias nuevas.

### Cálculos y períodos

- Ventas netas = ventas brutas del período menos reintegros de devoluciones del período, aunque la venta original sea anterior. No se reescribe el período de esa venta.
- Costo consumido = costo histórico de los detalles vendidos en el período menos costo histórico recuperado por devoluciones vendibles del período. Las dañadas no recuperan costo.
- Margen bruto estimado = ventas netas menos costo consumido. No incluye gastos operativos ni impuestos: no es utilidad neta. El porcentaje se muestra solo cuando las ventas netas son positivas.
- Ejemplo: una venta anterior de $100 con costo $40, devuelta este mes, aporta este mes -$100 de ventas netas y -$60 de margen si es vendible; si está dañada aporta -$100 de margen. La venta anterior conserva sus valores históricos.
- Caja se calcula aparte: cobros menos reintegros, con la fecha de cada movimiento. El vuelto no es ingreso. Los pagos divididos no multiplican detalles ni importes.
- La comparación usa los días inmediatamente anteriores, con igual duración. Si el neto anterior es cero o negativo se muestra la diferencia monetaria, sin porcentaje. Las participaciones por local no se muestran si el total no es positivo o algún local tiene neto negativo.
- Fechas inclusivas de Argentina (UTC−3), visibles como DD-MM-AAAA. El tablero admite rangos de hasta diez años. Las marcas persistidas siguen en UTC.

### Inventario y sugerencias

El inventario siempre es actual, sin filtro histórico. Incluye productos y locales activos y cuenta combinaciones producto/local. El mínimo es global por producto. Sin stock significa disponible cero; bajo mínimo positivo significa 0 < disponible < mínimo; normal es disponible >= mínimo, salvo cero, que se identifica explícitamente. El KPI bajo mínimo usa estrictamente disponible < mínimo; el reporte anterior de mínimos conserva su criterio <=.

Pendiente de abastecimiento = solicitado en órdenes activas menos unidades ya habilitadas mediante movimientos de recepción verificada. Se excluyen órdenes CERRADA y CANCELADA. Incluye borradores, preparación, tránsito, recepción sin verificar y reemplazos aún no enviados tras un rechazo. No se vuelve a sumar el saldo pendiente de inventario. El desglose distingue falta embalar/reenviar, preparación, tránsito y pendiente de verificar/habilitar.

Cantidad sugerida = máximo(0, mínimo − disponible verificado − pendiente de abastecimiento). La disponibilidad del CD dice **No administrado**: no se implementa stock del CD ni compras.

**Revisar reposición** precarga las sugerencias de la sucursal en el formulario existente. No guarda una orden. Se pueden quitar productos y volver a agregarlos con otra cantidad; Crear reposición confirma. Antes de guardar se vuelven a comprobar disponible, mínimo y pendiente dentro de la transacción. Si cambiaron, no se crea nada y hay que vaciar el borrador y revisar una sugerencia actualizada. No se reemplaza un pedido que ya esté en edición.

### Logística, reportes y arquitectura

Los estados actuales no se filtran por período. El rendimiento histórico cuenta despachos por fecha de despacho, recepciones por fecha de recepción y rechazos por el evento del historial. El promedio pondera cada bulto recibido una vez, incluyendo rechazados, y solo usa pares de fechas válidas. No hay umbral de demora acordado; se muestran fechas para seguimiento sin inventar una alerta de atraso. Los rechazos en órdenes todavía abiertas se destacan como seguimiento; dejan de alertar al cerrar/cancelar esa orden, pero permanecen en el historial.

Los últimos movimientos muestran hasta 30 eventos reales. La recepción rechazada aparece como rechazo, sin otra fila de recepción del mismo bulto. Ventas y devoluciones no se repiten como movimientos de caja. La habilitación de stock aparece por producto/bulto.

Se conservan los cuatro reportes y se agregan **Inventario y reposición sugerida** y **Rendimiento logístico**, exportables por Strategy a CSV/PDF. Los PDF anchos separan columnas en bloques con identificación repetida. Inventario no aplica fechas; los demás reportes mantienen filtros de fecha/local. No hay cambios de esquema ni migraciones para esta etapa.

`dashboard_dao.py` agrupa consultas SQLite; `dashboard_service.py` define períodos, fórmulas y sugerencias; `dashboard_view.py` presenta las tres vistas. La fuente de hechos económicos en `report_dao.py` se comparte con el reporte de margen para evitar diferencias. Las consultas agregan en SQLite y no realizan una consulta por producto/bulto. Se reutilizan los índices existentes; no se agregaron índices sin evidencia de necesidad.

Pruebas: `python -m unittest discover -s tests -v`. Los casos nuevos generan stock por logística en bases temporales y cubren devoluciones antiguas, margen, pagos divididos, comparación, límites horarios, agrupaciones, sugerencias, rechazos, entregas parciales, revalidación transaccional, exportación, navegación y respuestas tardías.

Validación de esta etapa: 66 pruebas automáticas aprobadas. Apertura y revisión visual del cliente Flet con una copia temporal de la base, a 1280 y 420 píxeles. Sin cambios en la base original ni nuevas dependencias.

## Búsquedas y navegación de listados

Los listados muestran diez registros por página, con rango, número de página y botones Anterior/Siguiente. Al cambiar una búsqueda o el filtro de Activos/Inactivos se vuelve a la primera página. La exportación CSV/PDF sigue usando todas las filas consultadas, independientemente de la página visible. En escritorio las tablas ocupan el ancho disponible; con muchas columnas conservan desplazamiento horizontal y en ventanas angostas se presentan como tarjetas.

Productos se buscan por nombre o código sin distinción de mayúsculas. El código/SKU se considera único ignorando mayúsculas y espacios externos. Antes de instalar el índice, la inicialización detecta conflictos y se detiene sin fusionar ni borrar productos. Se guardó un respaldo de la base local antes del cambio de esquema. En el formulario de producto se ingresan CUIT de proveedores separados por coma; Buscar proveedor acepta CUIT con o sin guiones, ID o razón social y permite agregar el CUIT hallado. Si no existe, se muestra «No se encontró proveedor». Las relaciones internas siguen usando IDs.

Locales/CD, productos y proveedores ofrecen filtros Activos/Inactivos, inicialmente Activos. Proveedores se buscan por CUIT o razón social. Existencias operativas incluyen solo locales y productos activos; sus saldos históricos permanecen y los reportes conservan entidades inactivas. Remitos muestran el nombre del local destino, incluso si luego queda inactivo. Los selectores Flet admiten escritura para filtrar opciones. Los rangos históricos exigen Desde antes de Hasta, no permiten una fecha final anterior ni fechas futuras; el calendario se limita al día de Argentina. El gráfico de participación por sucursal usa torta cuando todos los importes permiten porcentajes; de otro modo indica por qué no aplica y conserva la tabla numérica.
