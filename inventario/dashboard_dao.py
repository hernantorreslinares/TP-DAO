"""Lecturas agregadas del tablero. No modifica saldos ni hechos históricos."""

from .dao import BaseDAO
from .report_dao import FINANCIAL_EVENTS


class DashboardDAO(BaseDAO):
    def _rows(self, sql, parameters=()):
        return [dict(row) for row in self.connection.execute(sql, parameters)]

    def finance(self, start_utc, end_utc, location_id, grouping="total"):
        groups = {
            "total": ("", ""),
            "day": ("date(e.occurred_at, '-3 hours') date,", "GROUP BY date ORDER BY date"),
            "location": ("e.location_id, l.name location,", "GROUP BY e.location_id ORDER BY net_cents DESC, e.location_id"),
            "product": ("e.product_id, p.code, p.name product,", "GROUP BY e.product_id ORDER BY net_quantity DESC, net_cents DESC, e.product_id"),
        }
        columns, group = groups[grouping]
        return self._rows(f"""WITH events AS ({FINANCIAL_EVENTS})
            SELECT {columns} COALESCE(SUM(e.gross),0) gross_sales_cents,
              COALESCE(SUM(e.refund),0) refunds_cents,
              COALESCE(SUM(e.gross-e.refund),0) net_cents,
              COALESCE(SUM(e.cost),0) cost_cents,
              COALESCE(SUM(e.gross-e.refund-e.cost),0) estimated_margin_cents,
              COALESCE(SUM(e.quantity),0) net_quantity
            FROM events e JOIN locations l ON l.id=e.location_id
            JOIN products p ON p.id=e.product_id
            WHERE e.occurred_at>=? AND e.occurred_at<? AND (? IS NULL OR e.location_id=?)
            {group}""", (start_utc, end_utc, location_id, location_id))

    def inventory(self, location_id=None):
        return self._rows("""WITH released AS (
            SELECT pl.replenishment_line_id, SUM(im.quantity) quantity
            FROM inventory_movements im JOIN packages b ON b.id=im.operation_id
            JOIN package_lines pl ON pl.package_id=b.id
            JOIN replenishment_lines rl ON rl.id=pl.replenishment_line_id AND rl.product_id=im.product_id
            WHERE im.operation_type='RECEPCION_VERIFICADA' GROUP BY pl.replenishment_line_id
        ), outstanding AS (
            SELECT r.destination_location_id location_id, rl.product_id,
                   SUM(MAX(0,rl.requested_quantity-COALESCE(x.quantity,0))) outstanding_quantity
            FROM replenishment_lines rl JOIN replenishments r ON r.id=rl.replenishment_id
            LEFT JOIN released x ON x.replenishment_line_id=rl.id
            WHERE r.status NOT IN ('CERRADA','CANCELADA') GROUP BY r.destination_location_id,rl.product_id
        ), packed AS (
            SELECT dn.destination_location_id location_id,rl.product_id,
              SUM(CASE WHEN b.status IN ('Preparado','Precintado') THEN pl.quantity ELSE 0 END) preparing_quantity,
              SUM(CASE WHEN b.status='En tránsito' THEN pl.quantity ELSE 0 END) transit_quantity,
              SUM(CASE WHEN b.status IN ('Recibido','Verificado') THEN pl.quantity ELSE 0 END) verification_quantity
            FROM package_lines pl JOIN packages b ON b.id=pl.package_id
            JOIN delivery_notes dn ON dn.id=b.delivery_note_id
            JOIN replenishments r ON r.id=dn.replenishment_id
            JOIN replenishment_lines rl ON rl.id=pl.replenishment_line_id
            WHERE r.status NOT IN ('CERRADA','CANCELADA') AND b.status<>'Rechazado'
              AND NOT EXISTS(SELECT 1 FROM inventory_movements im WHERE im.operation_type='RECEPCION_VERIFICADA'
                             AND im.operation_id=b.id AND im.product_id=rl.product_id)
            GROUP BY dn.destination_location_id,rl.product_id
        ) SELECT l.id location_id,l.name location,p.id product_id,p.code,p.name product,p.minimum_stock,
            COALESCE(b.available_quantity,0) available_quantity,COALESCE(b.pending_quantity,0) pending_quantity,
            COALESCE(o.outstanding_quantity,0) outstanding_quantity,
            COALESCE(k.preparing_quantity,0) preparing_quantity,COALESCE(k.transit_quantity,0) transit_quantity,
            COALESCE(k.verification_quantity,0) verification_quantity
          FROM locations l CROSS JOIN products p
          LEFT JOIN inventory_balances b ON b.location_id=l.id AND b.product_id=p.id
          LEFT JOIN outstanding o ON o.location_id=l.id AND o.product_id=p.id
          LEFT JOIN packed k ON k.location_id=l.id AND k.product_id=p.id
          WHERE l.location_type='LOCAL' AND l.active=1 AND p.active=1 AND (? IS NULL OR l.id=?)
          ORDER BY l.id,p.id""", (location_id, location_id))

    def package_states(self, location_id=None):
        return self._rows("""SELECT p.status,COUNT(*) quantity FROM packages p
            JOIN delivery_notes dn ON dn.id=p.delivery_note_id
            WHERE (? IS NULL OR dn.destination_location_id=?) GROUP BY p.status""", (location_id, location_id))

    def waiting_packages(self, location_id=None):
        return self._rows("""SELECT p.id,p.identifier,p.status,dn.number delivery_note,l.name location,
            p.dispatched_at,p.received_at
            FROM packages p JOIN delivery_notes dn ON dn.id=p.delivery_note_id
            JOIN locations l ON l.id=dn.destination_location_id
            WHERE (? IS NULL OR l.id=?) AND (p.status IN ('En tránsito','Recibido') OR
              (p.status='Verificado' AND EXISTS(SELECT 1 FROM package_lines pl
                JOIN replenishment_lines rl ON rl.id=pl.replenishment_line_id WHERE pl.package_id=p.id
                AND NOT EXISTS(SELECT 1 FROM inventory_movements im WHERE im.operation_type='RECEPCION_VERIFICADA'
                  AND im.operation_id=p.id AND im.product_id=rl.product_id))))
            ORDER BY p.dispatched_at,p.id""", (location_id, location_id))

    def unresolved_rejections(self, location_id=None):
        return self._rows("""SELECT p.id,p.identifier,dn.number delivery_note,l.name location,r.id replenishment_id
            FROM packages p JOIN delivery_notes dn ON dn.id=p.delivery_note_id
            JOIN locations l ON l.id=dn.destination_location_id JOIN replenishments r ON r.id=dn.replenishment_id
            WHERE p.status='Rechazado' AND p.seal_check='VIOLADO' AND r.status NOT IN ('CERRADA','CANCELADA')
            AND (? IS NULL OR l.id=?) ORDER BY p.id DESC""", (location_id, location_id))

    def logistics(self, start_utc, end_utc, location_id=None):
        return self._rows("""SELECT l.id location_id,l.name location,
            SUM(CASE WHEN p.dispatched_at>=? AND p.dispatched_at<? THEN 1 ELSE 0 END) dispatched_count,
            SUM(CASE WHEN p.received_at>=? AND p.received_at<? THEN 1 ELSE 0 END) received_count,
            SUM(CASE WHEN h.occurred_at>=? AND h.occurred_at<? AND p.seal_check='VIOLADO' THEN 1 ELSE 0 END) rejected_count,
            COUNT(CASE WHEN p.received_at>=? AND p.received_at<? AND p.dispatched_at<=p.received_at
                  THEN 1 END) timed_count,
            AVG(CASE WHEN p.received_at>=? AND p.received_at<? AND p.dispatched_at<=p.received_at
                THEN (julianday(p.received_at)-julianday(p.dispatched_at))*24 END) transit_hours
            FROM packages p JOIN delivery_notes dn ON dn.id=p.delivery_note_id
            JOIN locations l ON l.id=dn.destination_location_id
            LEFT JOIN (SELECT package_id,MIN(occurred_at) occurred_at FROM package_status_history
                       WHERE status='Rechazado' GROUP BY package_id) h ON h.package_id=p.id
            WHERE (? IS NULL OR l.id=?) GROUP BY l.id
            HAVING dispatched_count>0 OR received_count>0 OR rejected_count>0 ORDER BY l.id""",
            (start_utc, end_utc)*5 + (location_id, location_id))

    def activity(self, start_utc, end_utc, location_id=None):
        return self._rows("""WITH activity AS (
            SELECT s.occurred_at,s.location_id,'Venta' kind,rc.number description,'sales' section,s.id target_id,
                   'sale-'||s.id event_key FROM sales s JOIN receipts rc ON rc.sale_id=s.id
            UNION ALL
            SELECT r.occurred_at,s.location_id,'Devolución',rc.number,'refunds',r.id,'refund-'||r.id
              FROM refunds r JOIN sales s ON s.id=r.sale_id JOIN receipts rc ON rc.sale_id=s.id
            UNION ALL
            SELECT h.occurred_at,dn.destination_location_id,h.status,p.identifier||' · '||dn.number,
                   'packages',p.id,'package-'||h.id FROM package_status_history h
              JOIN packages p ON p.id=h.package_id JOIN delivery_notes dn ON dn.id=p.delivery_note_id
              WHERE h.status IN ('En tránsito','Recibido','Rechazado')
                AND NOT (h.status='Recibido' AND p.seal_check='VIOLADO')
            UNION ALL
            SELECT im.occurred_at,im.location_id,'Stock habilitado',p.name||' · '||im.quantity||' unidades',
                   'packages',im.operation_id,'movement-'||im.id
              FROM inventory_movements im JOIN products p ON p.id=im.product_id
              WHERE im.operation_type='RECEPCION_VERIFICADA'
        ) SELECT a.*,l.name location FROM activity a JOIN locations l ON l.id=a.location_id
          WHERE a.occurred_at>=? AND a.occurred_at<? AND (? IS NULL OR a.location_id=?)
          ORDER BY a.occurred_at DESC,a.event_key DESC LIMIT 30""", (start_utc,end_utc,location_id,location_id))
