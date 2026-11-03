# TP Tema 3 — Especificación para trabajar con Codex

Este documento reúne las decisiones acordadas y los requisitos de la consigna. Usalo como contexto principal al trabajar con Codex. La consigna `tema3.pdf` es la fuente de verdad si hubiera alguna diferencia.

## 1. Objetivo

Desarrollar un sistema local para administrar las ventas y el inventario de un comercio minorista con un Centro de Distribución (CD) que abastece a varios locales. El sistema debe mantener actualizado el inventario, registrar el flujo logístico y permitir conocer el resultado económico de las operaciones por período.

El control del inventario debe ser confiable: la recepción física de mercadería no alcanza para habilitarla para la venta; debe completarse la verificación logística.

## 2. Decisiones de alcance acordadas

- Aplicación local, utilizada por una persona. No se requieren usuarios, inicio de sesión ni roles.
- Un Centro de Distribución central y varios locales.
- Incluir los procesos obligatorios de la consigna, incluso la administración de proveedores.
- Incluir cuatro reportes no triviales: ventas e ingresos; productos vendidos y margen estimado; existencias y mínimos; bultos rechazados y mermas.
- La entrega actual es el sistema. No se acordaron entregables documentales adicionales.
- Tecnología de trabajo sugerida por los apuntes: Python, POO, SQLite y Tkinter. Mantener la interfaz local y la persistencia en un archivo local. Codex debe proponer una estructura sencilla, explicarla y no sumar servicios externos.

### Fuera del alcance inicial

La consigna marca como opcionales; no son requisitos de esta versión:

- sugerir o emitir órdenes de compra a proveedores;
- promociones, descuentos y listas de precios;
- lotes, números de serie y vencimientos;
- clientes frecuentes, cuentas corrientes y beneficios;
- inventarios físicos y conciliación de diferencias.

Administrar proveedores sí está dentro del alcance obligatorio. La exclusión de compras no excluye el alta, consulta, modificación ni control de duplicados de proveedores.

## 3. Requisitos funcionales obligatorios

### RF-01 — Estructura de ubicaciones

Administrar el Centro de Distribución y las sucursales/locales. Cada local debe poder identificarse como origen o destino de operaciones logísticas. Debe haber un CD central y uno o más locales.

### RF-02 — Catálogo

Administrar productos, categorías, precios, niveles mínimos de existencia y proveedores. Definir identificadores únicos para productos y proveedores y evitar duplicados según esos identificadores.

El sistema debe conservar el precio aplicado a cada venta para que cambios posteriores del precio del catálogo no alteren operaciones anteriores. Para calcular el margen estimado de los reportes debe conservar también el costo de referencia usado en cada venta.

### RF-03 — Reposición interna

Consolidar necesidades de uno o más locales en una orden de reposición dirigida al CD. La orden debe identificar el origen (CD), el destino (local) y los productos/cantidades solicitados.

### RF-04 — Preparación y despacho logístico

Empaquetar los productos de la reposición en uno o más bultos/contenedores. Asignar un remito de despacho y un precinto de seguridad identificable. Registrar el despacho de los bultos desde el CD.

### RF-05 — Recepción y verificación

Registrar la recepción en el local de destino y comprobar el estado del precinto. Si el precinto llega intacto, registrar la verificación del remito y contenedor. Si llega violado/roto, rechazar el envío como rechazo logístico.

La cantidad recibida no pasa a stock disponible del local hasta que el bulto esté Verificado y su remito tenga el control documental Verificado. El botón Verificar del bulto realiza ambos controles y libera su stock en una única transacción, sin una acción adicional en Remitos. Un envío Rechazado nunca habilita venta en ese local.
El remito mantiene un estado agregado: Preparado, Precintado, En tránsito, Recibido, Verificado, Rechazado o Parcialmente rechazado. En etapas intermedias refleja el avance más lento de sus bultos: mientras alguno permanezca Preparado, el remito está Preparado; una vez que todos estén al menos Precintados, refleja Precintado; luego En tránsito y Recibido con la misma regla. Cuando todos los bultos llegan a estado terminal, queda Verificado si todos fueron verificados, Rechazado si todos fueron rechazados, o Parcialmente rechazado si hay una mezcla. Este agregado solo resume la logística. El control documental del remito se registra aparte: Pendiente hasta la primera verificación aceptada; Verificado automáticamente al pulsar Verificar en un bulto recibido intacto; Rechazado si todos fueron rechazados. Ese mismo botón habilita únicamente el contenido de ese bulto una vez por producto y bulto, sin esperar los restantes ni solicitar control manual en Remitos.

### RF-06 — Ventas

Registrar ventas en un local, con uno o más productos y sus cantidades. Registrar cobros con el/los medio(s) de pago utilizado(s) y emitir un comprobante asociado a la venta.

### RF-07 — Devoluciones

Registrar devoluciones vinculadas a una venta existente y aplicar el impacto correspondiente en el stock y la caja. Rechazar devoluciones que no correspondan a una venta registrada o que incumplan las reglas definidas.

### RF-08 — Trazabilidad logística

Mantener un historial inmutable de los cambios de estado de cada bulto/contenedor. Como mínimo deben quedar registrados los estados Preparado, Precintado, En tránsito, Recibido y Verificado o Rechazado.

### RF-09 — Reportes

Implementar al menos estos cuatro reportes, con filtros apropiados y datos suficientes para que sean no triviales:

1. Ventas e ingresos por período, local y medio de pago.
2. Productos más vendidos y margen de ganancia/pérdida estimado.
3. Existencias actuales y productos en stock mínimo.
4. Bultos rechazados y mermas por rotura/violación de precinto logístico.

## 4. Reglas de negocio

### Inventario

- El stock disponible para vender es el stock verificado del local. Mercadería recibida, pero aún no verificada, no se suma a ese saldo.
- Un bulto rechazado por precinto violado no aumenta el stock disponible del local destino.
- No se puede registrar una venta cuya cantidad supere el stock disponible y verificado del local.
- Cada cambio de inventario debe poder relacionarse con su operación de origen: recepción verificada, venta, devolución u operación logística que corresponda.
- Las cantidades de los movimientos y detalles deben ser positivas. No aceptar cantidades nulas o negativas.

### Reposición y bultos

- Toda reposición debe indicar CD de origen, local destino, productos y cantidades.
- Los bultos pertenecen a una reposición/remito y deben permitir conocer su contenido y cantidades.
- No se puede despachar un bulto que no esté preparado y precintado.
- No se puede recibir un bulto que no haya sido despachado.
- No se puede verificar un bulto que no haya sido recibido.
- El cambio de estado debe respetar la secuencia válida y agregar una entrada al historial; no se borra ni reemplaza el historial previo.
- En la recepción debe registrarse por cada bulto/contenedor el resultado del control de su precinto. Precinto violado/roto implica Rechazado para ese bulto; precinto intacto permite continuar a Verificado.
- El estado agregado del remito no sustituye el control documental ni los estados individuales: solo el contenido de bultos Verificados de un remito documentalmente Verificado puede generar stock disponible.
- La suma vigente de cantidades de una línea en bultos no rechazados no puede superar lo solicitado. El contenido histórico rechazado permanece trazable, pero libera capacidad para un nuevo remito de la misma reposición.
- El estado Rechazado es terminal para ese envío: no se puede convertir luego en Verificado ni habilitar sus cantidades para la venta.

### Catálogo

- El identificador elegido para cada producto es único (por ejemplo, código/SKU).
- El identificador elegido para cada proveedor es único (por ejemplo, CUIT).
- Rechazar altas con identificadores duplicados y validar campos requeridos.
- Los precios, costos de referencia y niveles mínimos no pueden ser negativos.

### Ventas, pagos y comprobantes

- Cada venta tiene un local, fecha, uno o más detalles de producto, cantidades, precios unitarios aplicados y cobros.
- El precio aplicado queda registrado en el detalle de venta como dato histórico.
- El cobro total debe corresponder al total de la venta antes de finalizarla.
- El comprobante debe tener identificación única y relación con la venta. Se trata del comprobante generado por el sistema del TP; la consigna no pide integración con facturación fiscal externa.
- La venta y sus movimientos de stock/cobro deben confirmarse como una operación coherente: si falla una parte, no dejar la venta parcialmente aplicada.

### Devoluciones y caja

- Toda devolución debe referenciar una venta registrada y productos incluidos en esa venta.
- La cantidad devuelta no puede superar la cantidad vendida menos las devoluciones previas de ese mismo detalle.
- La devolución debe registrar fecha, detalle, importe reintegrado y ajuste de caja asociado.
- El reintegro no puede superar el importe efectivamente cobrado por los productos devueltos, considerando devoluciones anteriores.
- Para el impacto de stock, registrar si el producto devuelto vuelve al stock disponible o queda como merma/no vendible. No ofrecer como disponible un producto marcado como dañado.
- La operación de devolución y sus efectos en stock y caja deben confirmarse de forma coherente.

### Definiciones explícitas que debe mantener el sistema

- Usar una definición consistente de ingresos para el reporte: pagos efectivamente registrados, desglosados por fecha, local y medio de pago; mostrar las devoluciones/reintegros como egresos o ajustes separados para que el neto pueda entenderse.
- El margen del reporte es estimado. Calcularlo usando el precio de venta y costo de referencia guardados en cada detalle de venta; descontar devoluciones de forma identificable.
- Las mermas del reporte son cantidades asociadas a bultos rechazados y productos registrados como dañados/no vendibles. Mostrar claramente qué dato está medido y no inferir mermas que el sistema no registró.
- Los límites de fechas de los reportes deben ser claros y consistentes.

## 5. Entidades y datos del dominio

Los nombres son orientativos; Codex puede proponer nombres equivalentes, pero debe conservar responsabilidades y relaciones.

### Ubicación

Representa el CD o un local. Atributos mínimos: identificador, nombre, tipo (CD/local), dirección o descripción, activo.

### Categoría

Identificador y nombre. Una categoría puede agrupar productos.

### Proveedor

Identificador, identificador fiscal único (CUIT u otro elegido), nombre/razón social, datos de contacto y estado activo. No implica implementar compras.

### Producto

Identificador, código único, descripción/nombre, categoría, precio vigente, costo de referencia, nivel mínimo y estado activo. Puede asociarse a uno o más proveedores si el diseño acordado lo requiere; documentar la cardinalidad elegida.

### Existencia / saldo de inventario

Producto, ubicación y cantidades por condición necesaria para distinguir stock disponible verificado de mercadería pendiente de verificación. El modelo puede guardar saldos calculados a partir de movimientos o saldos actualizados transaccionalmente, pero debe evitar que el stock pendiente o rechazado se cuente como vendible.

### Movimiento de inventario

Identificador, producto, ubicación, tipo de movimiento, cantidad, fecha, referencia a operación de origen y observación cuando corresponda. Permite explicar cómo se obtuvo el saldo.

### Orden de reposición

Identificador, CD origen, local destino, fecha, estado y detalles de productos/cantidades. Una orden puede contener varios detalles y empaquetarse en varios bultos.

### Detalle de reposición

Orden, producto, cantidad solicitada y cantidad asignada/embalada si se admite despacho parcial. Codex debe elegir y documentar si el sistema permite despacho parcial; no perder la trazabilidad de lo solicitado frente a lo enviado.

### Remito

Identificador/número único, reposición relacionada, origen, destino, estado agregado, fecha de despacho y datos de recepción. Contiene o agrupa los bultos del envío. En resultados mixtos, refleja Parcialmente rechazado y no habilita por sí mismo ninguna cantidad.

### Bulto / contenedor

Identificador, remito, contenido (producto y cantidad), precinto, fechas relevantes y estado actual. Un remito puede tener uno o más bultos; un bulto pertenece a un remito.

### Historial de estado del bulto

Bulto, estado, fecha/hora, actor local (persona única del sistema, sin gestión de usuarios) y observación. Es un registro de eventos que se agrega, no se edita ni elimina desde la aplicación.

### Venta

Identificador/comprobante, local, fecha/hora, estado y total. Una venta tiene uno o más detalles y uno o más registros de cobro según el flujo de pago que se implemente.

### Detalle de venta

Venta, producto, cantidad, precio unitario aplicado y costo de referencia unitario aplicado. Estos valores quedan congelados para preservar el cálculo histórico.

### Pago

Venta, medio de pago, importe y fecha. La interfaz ofrece efectivo, débito, crédito y transferencia sin solicitar referencia. Los pagos electrónicos cubren el saldo pendiente; el efectivo admite un importe recibido mayor al saldo y muestra el vuelto. La suma de los cobros efectivamente registrados, descontado el vuelto, debe igualar el total de la venta. El vuelto no es ingreso del local. Un importe recibido insuficiente impide confirmar la venta.

### Devolución y detalle de devolución

Devolución vinculada a la venta original, fecha, motivo, total a reintegrar y detalles que referencian el detalle de venta, producto, cantidad, importe y condición de reintegro al inventario (vendible o merma). Debe relacionarse con el movimiento de caja y stock que produce.

### Movimiento de caja

Fecha, local, tipo (cobro o reintegro), importe, medio de pago y referencia a venta/devolución. Permite respaldar el reporte de ingresos y los ajustes.

### Relación resumida

- Una ubicación tiene existencias de muchos productos; un producto tiene existencias en muchas ubicaciones.
- Una categoría agrupa cero o muchos productos; cada producto pertenece a una categoría según el modelo elegido.
- Una orden de reposición tiene un origen (CD), un destino (local) y varios detalles.
- Una orden puede tener uno o varios remitos/bultos según el diseño de despacho parcial; cada bulto tiene un remito y varios renglones de contenido.
- Cada bulto tiene muchos eventos de historial de estado.
- Una venta pertenece a un local, tiene uno o más detalles y sus cobros/comprobante.
- Cada devolución pertenece a una venta y contiene uno o más detalles de devolución vinculados a los renglones originales.
- Los movimientos de inventario y caja referencian la operación que los originó.

## 6. Estados y transiciones del bulto

Estados requeridos por la consigna:

| Estado | Significado | Siguiente estado permitido |
|---|---|---|
| Preparado | Contenido del bulto registrado y listo para precintar | Precintado |
| Precintado | Precinto de seguridad asignado y registrado | En tránsito |
| En tránsito | Despachado desde el CD | Recibido |
| Recibido | Arribó al local y se registró el control del precinto | Verificado o Rechazado |
| Verificado | Remito y contenedor revisados; contenido habilitado para stock disponible | Ninguno |
| Rechazado | Precinto violado/roto; rechazo logístico | Ninguno |

Aplicar las transiciones con el patrón State. Cada transición debe validar el estado actual, validar los datos requeridos para avanzar y agregar el evento al historial inmutable. No permitir saltos de estado ni volver a estados anteriores. Verificado y Rechazado son terminales.

Regla crítica: el inventario disponible del local solo aumenta cuando el bulto está Verificado y el control documental del remito está Verificado. Ni Recibido ni el estado agregado habilitan cantidades. El remito agrega el avance más lento de sus bultos (Preparado, Precintado, En tránsito, Recibido) y, al estar todos en estado terminal, queda Verificado si todos verificaron, Rechazado si todos fueron rechazados o Parcialmente rechazado si hay resultados mixtos. La verificación documental se realiza automáticamente con Verificar en Bultos y libera únicamente el contenido aceptado del bulto procesado, conservando los rechazos como hechos históricos.

### Políticas operativas precisadas tras la auditoría

- Todos los bultos preparados existentes deben tener contenido y estar precintados antes del primer despacho. El manifiesto de los bultos preparados se cierra al despacho, pero el mismo remito puede recibir nuevos bultos mientras existan cantidades pendientes; la suma de contenido no rechazado nunca supera lo solicitado. Los rechazos conservan sus cantidades históricas, pero dejan de ocupar la asignación vigente; la orden se cierra únicamente al alcanzar con stock habilitado la cantidad solicitada de cada producto. Un remito completamente rechazado no se reabre: sus faltantes usan otro remito de la misma reposición.
- El botón Verificar del bulto confirma automáticamente el control documental del remito y libera sólo el contenido del bulto procesado. No exige esperar los estados terminales de sus hermanos. Si todos son rechazados, el control documental finaliza Rechazado automáticamente. Los movimientos únicos por bulto/producto impiden doble liberación; los bultos históricos verificados pero aún pendientes pueden completar su liberación desde el mismo botón sin generar otro evento de estado.
- El CUIT se compara sin separadores ni espacios. Una colisión preexistente detiene la migración y requiere resolución manual, sin borrar ni fusionar proveedores. Las cantidades se validan como enteros positivos en servicio y SQLite; los formularios conservan el signo negativo hasta que la validación lo rechaza.
- Las ventas se atribuyen al día de la venta, las devoluciones al día del reintegro y los movimientos de caja a su propio día. Los límites son inclusivos en la fecha de Argentina (UTC−3); SQLite mantiene instantes UTC. El margen usa los precios y costos guardados en cada detalle: una devolución vendible resta el reintegro y recupera el costo, una dañada resta el reintegro y mantiene el costo perdido.
- El CD es origen documental del abastecimiento; no se implementa una compra completa ni saldo de origen del CD por no figurar como procesos obligatorios detallados en la consigna. El cuarto reporte obligatorio informa bultos rechazados. Una merma logística requiere registro explícito y no se presume de todo rechazo; no hay aún formulario para declararla. Un comprobante es un identificador único y detalle vinculado a la venta, sin integración fiscal externa. El PDF de reportes depende de ReportLab; CSV no.

## 7. Casos de uso

### CU-01 Administrar ubicaciones

Crear, consultar y modificar datos de locales y del CD. Mantener un CD central identificado y varios locales posibles.

### CU-02 Administrar catálogo y proveedores

Crear, consultar y modificar productos, categorías, precios, mínimos y proveedores. Rechazar identificadores duplicados.

### CU-03 Registrar/consultar existencias

Consultar saldo por producto y ubicación, distinguiendo disponible verificado, pendiente de verificación y lo que corresponda a rechazado/merma.

### CU-04 Crear reposición

Seleccionar local destino, consolidar productos y cantidades requeridas en una orden cuyo origen sea el CD.

### CU-05 Preparar bultos y remito

Distribuir los productos/cantidades de la reposición en bultos, asignar identificadores y precintos, generar el remito y registrar Preparado y Precintado.

### CU-06 Despachar bultos

Registrar fecha de despacho y pasar bultos precintados a En tránsito.

### CU-07 Recibir y verificar/rechazar

En el local destino, registrar recepción y control de precinto. Precinto intacto permite verificar remito y contenedor y habilitar el stock; precinto roto/violado rechaza el bulto y no habilita stock.

### CU-08 Registrar venta

Elegir local, cargar uno o más productos/cantidades, comprobar stock disponible verificado, registrar cobros, descontar existencias, registrar caja y emitir comprobante.

### CU-09 Registrar devolución

Buscar la venta original, seleccionar renglones y cantidades aún devolvibles, calcular reintegro, registrar impacto en caja y clasificar el producto devuelto para stock vendible o merma.

### CU-10 Consultar reportes

Elegir período y filtros correspondientes; generar los cuatro reportes definidos en RF-09.

## 8. Casos de aceptación esenciales

1. **Recepción sin verificación:** al registrar un bulto como Recibido, su cantidad no se agrega al stock vendible del local.
2. **Verificación exitosa:** al verificar remito y contenedor con precinto intacto, sus cantidades se agregan al stock disponible del local una sola vez.
3. **Precinto violado:** al recibir un bulto con precinto roto/violado, queda Rechazado, su cantidad no se hace disponible y aparece en el reporte de rechazos; el control se registra para ese bulto, sin afectar el control de otros bultos del mismo remito.
4. **Trazabilidad:** cada cambio de estado permitido agrega una entrada; no se pueden borrar eventos ni realizar saltos o transiciones desde estados terminales.
5. **Embalaje dentro de lo solicitado:** al agregar contenido se rechaza si la suma vigente de bultos no rechazados por línea supera lo solicitado; se permite repartirla entre varios bultos. Tras rechazar un bulto, su contenido histórico permanece, pero esas unidades pueden reembalarse en un remito nuevo.
6. **Avance agregado del remito:** el remito refleja Preparado, Precintado, En tránsito y Recibido según el avance más lento de sus bultos; las cantidades de ninguno quedan disponibles por esos estados.
7. **Remito con resultados mixtos:** con al menos un bulto Verificado y otro Rechazado, el agregado queda Parcialmente rechazado al terminar; el control documental Verificado habilita únicamente el contenido aceptado. Cada bulto aceptado se habilita al pulsar Verificar; el control del remito se registra automáticamente en esa misma operación. Si todos se verifican el agregado queda Verificado; si todos se rechazan queda Rechazado y no se libera nada.
  8. **Venta con stock suficiente:** se registra la venta, los cobros, el comprobante y el descuento de existencias coherentemente.
  9. **Venta sin stock suficiente:** no se permite completar la venta y no quedan cambios parciales en venta, caja o inventario.
  10. **Venta de stock recibido pero no verificado:** se rechaza si esa cantidad es necesaria para completar la venta.
  11. **Identificadores duplicados:** se rechaza crear productos o proveedores con identificadores ya existentes.
  12. **Devolución válida:** una devolución de productos y cantidades de una venta registrada actualiza caja e inventario según la condición de los productos.
  13. **Devolución inválida:** se rechaza una devolución sin venta original, de un producto ajeno a la venta o que supere la cantidad aún devolvible; no hay cambios parciales.
  14. **Reportes:** los filtros por fechas/local/medio de pago afectan los resultados; los totales se pueden reconciliar con ventas, pagos, devoluciones y movimientos registrados.
  15. **Margen estimado:** cambiar el precio/costo actual de un producto no modifica el margen histórico calculado con valores guardados en la venta.

## 9. Patrones requeridos y arquitectura sugerida

La consigna exige aplicar al menos dos patrones de diseño. Aplicar y documentar como mínimo:

- **State:** estados del bulto y control de transiciones válidas.
- **Strategy:** estrategias de exportación de reportes (por ejemplo, CSV y PDF) o una alternativa equivalente vinculada a un comportamiento intercambiable que Codex justifique. Mantener la lógica del reporte independiente del formato elegido.

Los apuntes también cubren el patrón **DAO**. Separar las consultas SQLite en clases DAO/repositorios para mantener persistencia fuera de las entidades y de la interfaz. Codex debe explicar brevemente dónde se aplica cada patrón y qué problema resuelve.

## 10. Indicaciones de trabajo para Codex

1. Leer esta especificación y la consigna `tema3.pdf` antes de modificar archivos.
2. Primero inspeccionar la carpeta y comunicar un plan breve de implementación alineado con estos requisitos.
3. Trabajar por etapas pequeñas: estructura/configuración; modelo y SQLite; catálogo/ubicaciones; inventario y reposición; ciclo del bulto; ventas y devoluciones; reportes; interfaz Tkinter.
4. No omitir requisitos obligatorios ni introducir funcionalidades opcionales como si fueran necesarias.
5. Cuando falte una definición indispensable, proponer la opción más sencilla que respete la consigna, documentar el supuesto y mantenerlo fácil de cambiar.
6. Mantener la interfaz fuera de las reglas del negocio y los DAO fuera de la interfaz.
7. Usar transacciones para operaciones que actualizan varias entidades (por ejemplo, venta con stock/caja/comprobante y devolución con caja/inventario).
8. Al terminar cada etapa, resumir archivos cambiados, requisitos cubiertos y pendientes. No afirmar que un requisito está completo si no se puede demostrar desde el sistema.
9. Antes de dar el sistema por terminado, recorrer los casos de aceptación de este documento y confirmar la cobertura de todos los RF obligatorios, patrones y cuatro reportes.

## Dashboard gerencial y operativo aprobado

El Resumen se organiza en General, Inventario y reposición, y Logística y actividad. Reutiliza Flet 0.28.3 y SQLite, con DashboardView → DashboardService → DashboardDAO. No altera State, la trazabilidad ni la doble verificación que habilita stock. Mantiene los cuatro reportes y Strategy CSV/PDF; añade inventario con sugerencias y rendimiento logístico.

Ventas netas = ventas del período − devoluciones del período, incluso de ventas anteriores. Margen = neto − costo histórico vendido + costo histórico de devoluciones vendibles. Las dañadas no recuperan costo. Caja se informa aparte por fecha del cobro/reintegro. Se usan días de Argentina. Comparación con el intervalo inmediatamente anterior de igual duración; porcentajes no aplicables si el denominador no es positivo.

Stock y pendientes son actuales. Sugerencia = máximo(0, mínimo − disponible − pendiente). Pendiente es solicitado de órdenes activas menos habilitado, incluyendo reemplazos por rechazos, sin sumar nuevamente tránsito ni saldo recibido pendiente. El CD muestra No administrado. La precarga requiere revisión y confirmación; se revalidan saldos/mínimos/pendientes en transacción antes de guardar. No se crean órdenes automáticas.

El tránsito promedio usa bultos recibidos en el período con fechas válidas, una vez por bulto, incluyendo rechazados. Los estados actuales son independientes de las fechas históricas. No se inventa un umbral de demora. El README detalla fórmulas, filtros, excepciones y uso. Esta etapa no requiere migrar ni reemplazar la base del usuario.
