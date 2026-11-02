"""Consultas de reportes; devuelven filas de lectura sin lógica de presentación."""


class ReportDAO:
    def __init__(self, connection):
        self.connection = connection

    @staticmethod
    def _dates(start_date, end_date):
        clauses=[]; params=[]
        if start_date:
            clauses.append("date({}, '-3 hours') >= date(?)".format("{date_col}")); params.append(start_date)
        if end_date:
            clauses.append("date({}, '-3 hours') <= date(?)".format("{date_col}")); params.append(end_date)
        return clauses, params

    def revenue(self, start_date=None, end_date=None, location_id=None, method=None):
        clauses, params = self._dates(start_date, end_date)
        clauses=[c.format(date_col="cm.occurred_at") for c in clauses]
        if location_id is not None: clauses.append("cm.location_id=?"); params.append(location_id)
        if method is not None: clauses.append("cm.method=?"); params.append(method)
        where=" WHERE " + " AND ".join(clauses) if clauses else ""
        return list(self.connection.execute(f"""SELECT date(cm.occurred_at, '-3 hours') date,cm.location_id,l.name location,cm.method,
          SUM(CASE WHEN cm.movement_type='COBRO' THEN cm.amount_cents ELSE 0 END) collections_cents,
          SUM(CASE WHEN cm.movement_type='REINTEGRO' THEN cm.amount_cents ELSE 0 END) refunds_cents,
          SUM(CASE WHEN cm.movement_type='COBRO' THEN cm.amount_cents ELSE -cm.amount_cents END) net_cents
          FROM cash_movements cm JOIN locations l ON l.id=cm.location_id {where}
          GROUP BY date(cm.occurred_at, '-3 hours'),cm.location_id,l.name,cm.method ORDER BY date,location,cm.method""",params))

    def product_margin(self, start_date=None, end_date=None, location_id=None):
        clauses=[]; params=[]
        if start_date: clauses.append("date(events.occurred_at, '-3 hours')>=date(?)"); params.append(start_date)
        if end_date: clauses.append("date(events.occurred_at, '-3 hours')<=date(?)"); params.append(end_date)
        if location_id is not None: clauses.append("events.location_id=?"); params.append(location_id)
        where=" WHERE " + " AND ".join(clauses) if clauses else ""
        return list(self.connection.execute(f"""WITH events AS (
          SELECT sl.product_id,s.location_id,s.occurred_at,sl.quantity sold_quantity,
            0 returned_quantity,sl.quantity*sl.unit_price_cents gross_sales_cents,
            0 refunds_cents,sl.quantity*(sl.unit_price_cents-sl.unit_cost_cents) margin_cents
          FROM sale_lines sl JOIN sales s ON s.id=sl.sale_id
          UNION ALL
          SELECT sl.product_id,s.location_id,r.occurred_at,0,rl.quantity,0,rl.amount_cents,
            -rl.amount_cents + CASE WHEN rl.condition='VENDIBLE' THEN rl.quantity*sl.unit_cost_cents ELSE 0 END
          FROM refund_lines rl JOIN refunds r ON r.id=rl.refund_id
          JOIN sale_lines sl ON sl.id=rl.sale_line_id JOIN sales s ON s.id=r.sale_id
        ) SELECT p.id product_id,p.code,p.name,
          SUM(events.sold_quantity) sold_quantity,SUM(events.returned_quantity) returned_quantity,
          SUM(events.sold_quantity-events.returned_quantity) net_quantity,
          SUM(events.gross_sales_cents) gross_sales_cents,SUM(events.refunds_cents) refunds_cents,
          SUM(events.margin_cents) estimated_margin_cents
          FROM events JOIN products p ON p.id=events.product_id {where}
          GROUP BY p.id,p.code,p.name ORDER BY net_quantity DESC,p.name""",params))

    def stock_levels(self, location_id=None):
        where=" WHERE l.location_type='LOCAL'"; params=[]
        if location_id is not None: where += " AND l.id=?"; params.append(location_id)
        return list(self.connection.execute(f"""SELECT l.id location_id,l.name location,p.id product_id,p.code,p.name product,
          COALESCE(b.available_quantity,0) available_quantity,COALESCE(b.pending_quantity,0) pending_quantity,
          p.minimum_stock,CASE WHEN COALESCE(b.available_quantity,0)<=p.minimum_stock THEN 1 ELSE 0 END at_minimum
          FROM locations l CROSS JOIN products p LEFT JOIN inventory_balances b ON b.location_id=l.id AND b.product_id=p.id
          {where} ORDER BY l.name,p.name""",params))

    def rejected_packages(self, start_date=None, end_date=None, location_id=None):
        clauses=["p.status='Rechazado'", "p.seal_check='VIOLADO'"]; params=[]
        if start_date: clauses.append("date(p.received_at, '-3 hours')>=date(?)"); params.append(start_date)
        if end_date: clauses.append("date(p.received_at, '-3 hours')<=date(?)"); params.append(end_date)
        if location_id is not None: clauses.append("dn.destination_location_id=?"); params.append(location_id)
        where=" AND ".join(clauses)
        return list(self.connection.execute(f"""SELECT dn.number delivery_note,p.identifier package,l.name location,
          date(p.received_at, '-3 hours') received_date,pr.code,pr.name product,pl.quantity rejected_quantity,
          COALESCE((SELECT SUM(im.quantity) FROM inventory_movements im
                    WHERE im.operation_type='RECHAZO_LOGISTICO' AND im.operation_id=p.id
                      AND im.condition='MERMA' AND im.product_id=pr.id),0) recorded_merma_quantity
          FROM packages p JOIN delivery_notes dn ON dn.id=p.delivery_note_id
          JOIN locations l ON l.id=dn.destination_location_id JOIN package_lines pl ON pl.package_id=p.id
          JOIN replenishment_lines rl ON rl.id=pl.replenishment_line_id JOIN products pr ON pr.id=rl.product_id
          WHERE {where} ORDER BY received_date,dn.number,p.identifier,pr.name""",params))
