# Sistema local de ventas e inventario

Aplicación de escritorio en Python para gestión de ventas, logística e inventario multi-sucursal, desarrollada como trabajo práctico universitario.

## Stack

Python · Flet (UI de escritorio) · SQLite · ReportLab (exportación a PDF)

## Ejecutar

```powershell
python -m pip install -r requirements.txt
python main.py
```

El comando crea `data/inventario.sqlite3` y abre la ventana de la aplicación (sin navegador, sin servidor remoto).

Para probar con datos de ejemplo (supermercado de 5 sucursales, 90 días de actividad simulada):

```powershell
python scripts/seed_comercial.py
python main.py --demo
```

## Tests

```powershell
python -m unittest discover -s tests -v
```

Suite de pruebas automatizadas cubriendo ventas, devoluciones, logística y reportes.

## Decisiones técnicas destacadas

- **Arquitectura en capas:** DAO (`dao.py`) → servicios (`sales_service.py`, `reporting.py`) → UI (`ui_flet.py`), sin SQL en la capa de presentación.
- **Integridad de dinero:** los importes se guardan como centavos enteros (no floats) para evitar errores de redondeo; la UI los muestra en pesos.
- **Flujo logístico completo:** reposición → remito → bultos (con precinto) → recepción → verificación/rechazo, con liberación de stock parcial por bulto dentro de una única transacción.
- **Reportes exportables (CSV/PDF)** mediante patrón Strategy (`CSVExportStrategy` / `PDFExportStrategy`).
- **Trazabilidad:** historial de estados inmutable (altas y bajas de stock, rechazos, devoluciones) con reglas de negocio validadas en SQLite (triggers, claves foráneas, cantidades).

## Estructura

- `main.py` — entrada de la aplicación.
- `inventario/` — dominio, DAO, servicios de ventas/reportes y UI Flet.
- `tests/` — pruebas automáticas.
- `documentacion/` — diagramas UML del dominio de negocio.

## Documentación extendida

El detalle funcional completo (reglas de negocio, flujos de UI, decisiones de diseño) está en [`PLAN_TP_PARA_CODEX.md`](PLAN_TP_PARA_CODEX.md).
