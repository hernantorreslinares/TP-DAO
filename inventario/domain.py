"""Tipos del dominio independientes de SQLite y de la interfaz."""

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum


@dataclass(frozen=True)
class SaleLineInput:
    product_id: int
    quantity: int


@dataclass(frozen=True)
class PaymentInput:
    method: str
    amount_cents: int
    reference: str = ""


@dataclass(frozen=True)
class RefundLineInput:
    sale_line_id: int
    quantity: int
    condition: str


class LocationType(str, Enum):
    DISTRIBUTION_CENTER = "CD"
    STORE = "LOCAL"


class PackageStatus(str, Enum):
    PREPARED = "Preparado"
    SEALED = "Precintado"
    IN_TRANSIT = "En tránsito"
    RECEIVED = "Recibido"
    VERIFIED = "Verificado"
    REJECTED = "Rechazado"


class DeliveryNoteStatus(str, Enum):
    PREPARED = "Preparado"
    SEALED = "Precintado"
    IN_TRANSIT = "En tránsito"
    RECEIVED = "Recibido"
    VERIFIED = "Verificado"
    PARTIALLY_REJECTED = "Parcialmente rechazado"
    REJECTED = "Rechazado"


class PackageState:
    """State pattern: cada estado define únicamente sus siguientes estados."""

    status: PackageStatus
    next_states: tuple[PackageStatus, ...] = ()

    def transition(self, target: PackageStatus) -> "PackageState":
        if target not in self.next_states:
            raise ValueError(f"Transición inválida: {self.status.value} → {target.value}")
        return state_for(target)


class PreparedState(PackageState):
    status = PackageStatus.PREPARED
    next_states = (PackageStatus.SEALED,)


class SealedState(PackageState):
    status = PackageStatus.SEALED
    next_states = (PackageStatus.IN_TRANSIT,)


class InTransitState(PackageState):
    status = PackageStatus.IN_TRANSIT
    next_states = (PackageStatus.RECEIVED,)


class ReceivedState(PackageState):
    status = PackageStatus.RECEIVED
    next_states = (PackageStatus.VERIFIED, PackageStatus.REJECTED)


class VerifiedState(PackageState):
    status = PackageStatus.VERIFIED


class RejectedState(PackageState):
    status = PackageStatus.REJECTED


_STATE_TYPES = {
    PackageStatus.PREPARED: PreparedState,
    PackageStatus.SEALED: SealedState,
    PackageStatus.IN_TRANSIT: InTransitState,
    PackageStatus.RECEIVED: ReceivedState,
    PackageStatus.VERIFIED: VerifiedState,
    PackageStatus.REJECTED: RejectedState,
}


def state_for(status: PackageStatus) -> PackageState:
    """Crea el objeto State correspondiente a un estado persistido."""
    try:
        return _STATE_TYPES[status]()
    except KeyError as exc:
        raise ValueError(f"Estado de bulto desconocido: {status}") from exc


@dataclass(frozen=True)
class Location:
    id: int | None
    name: str
    location_type: LocationType
    description: str = ""
    active: bool = True


@dataclass(frozen=True)
class Category:
    id: int | None
    name: str


@dataclass(frozen=True)
class Supplier:
    id: int | None
    tax_id: str
    name: str
    contact: str = ""
    active: bool = True


@dataclass(frozen=True)
class Product:
    id: int | None
    code: str
    name: str
    category_id: int
    price: Decimal
    reference_cost: Decimal
    minimum_stock: int
    active: bool = True


@dataclass(frozen=True)
class ReplenishmentLine:
    product_id: int
    requested_quantity: int
    allocated_quantity: int = 0


@dataclass(frozen=True)
class InventoryMovement:
    id: int | None
    product_id: int
    location_id: int
    quantity: int
    condition: str
    operation_type: str
    operation_id: int
    note: str = ""
