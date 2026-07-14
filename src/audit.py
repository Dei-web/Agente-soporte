"""State-map audit — domain types, maps and use case."""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING

from app_logging import get_logger

if TYPE_CHECKING:
    from collections.abc import Mapping

    from clients.freshservice import FreshserviceClient, StatusChoice

logger = get_logger(__name__)

# ─────────────────────── M1 — Routing (Switch agent_1) ───────────────────────
_M1_ROUTING: Mapping[int, str] = MappingProxyType(
    {
        2: "Open",
        3: "Pending",
        4: "Resolved",
        5: "Closed",
        6: "Agendado",
        7: "En Proceso",
        8: "Esperando Respuesta",
        9: "Solicitud Finalizada",
        10: "Escalado a Fabrica",
        11: "Reabierto",
    }
)

# ─────────────────────── M2 — Reporte largo ─────────────────────────────────
_M2_REPORTE_LARGO: Mapping[int, str] = MappingProxyType(
    {
        2: "Open",
        3: "Pending",
        4: "Resolved",
        5: "Closed",
        6: "Agendado",
        7: "En Proceso",
        8: "Esperando Respuesta",
        9: "Solicitud Finalizada",
        10: "Escalado a Fabrica",
        11: "Reabierto",
    }
)

# ─────────────────────── M3 — Reporte corto ─────────────────────────────────
_M3_REPORTE_CORTO: Mapping[int, str] = MappingProxyType(
    {
        2: "Open",
        3: "Pending",
        4: "Resolved",
        5: "Closed",
        6: "Agendado",
        7: "En Proceso",
        8: "Esperando Respuesta",
        9: "Solicitud Finalizada",
        10: "Escalado a Fabrica",
        11: "Reabierto",
    }
)

# ─────────────────────── M4 — id_estado DB ──────────────────────────────────
_M4_ID_ESTADO_DB: Mapping[int, str] = MappingProxyType(
    {
        1: "documentado",
        2: "no_documentado",
        3: "atrasado",
        4: "atrasado_agendado",
    }
)


@dataclass(frozen=True)
class StateDiff:
    only_in_left: frozenset[int]
    only_in_right: frozenset[int]
    label_mismatches: tuple[tuple[int, str, str], ...]

    @property
    def is_empty(self) -> bool:
        return not self.only_in_left and not self.only_in_right and not self.label_mismatches


@dataclass(frozen=True)
class StateMap:
    name: str
    mapping: Mapping[int, str] = field(repr=False)

    def lookup(self, status: int) -> str | None:
        return self.mapping.get(status)

    def label_or_unknown(self, status: int) -> str:
        return self.mapping.get(status, f"Desconocido ({status})")

    def ids(self) -> frozenset[int]:
        return frozenset(self.mapping.keys())

    def diff(self, other: StateMap) -> StateDiff:
        left_ids = self.ids()
        right_ids = other.ids()
        only_left = left_ids - right_ids
        only_right = right_ids - left_ids
        mismatches: list[tuple[int, str, str]] = []
        for sid in sorted(left_ids & right_ids):
            left_label = self.mapping[sid]
            right_label = other.mapping[sid]
            if left_label != right_label:
                mismatches.append((sid, left_label, right_label))
        return StateDiff(
            only_in_left=frozenset(only_left),
            only_in_right=frozenset(only_right),
            label_mismatches=tuple(mismatches),
        )


def m1_routing() -> StateMap:
    return StateMap(name="M1 — Routing (Switch agent_1)", mapping=_M1_ROUTING)


def m2_reporte() -> StateMap:
    return StateMap(name="M2 — Reporte largo (STATUS_MAP)", mapping=_M2_REPORTE_LARGO)


def m3_corto() -> StateMap:
    return StateMap(name="M3 — Reporte corto (estado_ticket)", mapping=_M3_REPORTE_CORTO)


def m4_db() -> StateMap:
    return StateMap(name="M4 — id_estado DB", mapping=_M4_ID_ESTADO_DB)


def all_status_maps() -> tuple[StateMap, ...]:
    return (m1_routing(), m2_reporte(), m3_corto(), m4_db())


def all_freshservice_maps() -> tuple[StateMap, ...]:
    return (m1_routing(), m2_reporte(), m3_corto())


@dataclass(frozen=True)
class FreshserviceStatusChoice:
    status_id: int
    label: str
    display_label: str = ""
    is_default: bool = False


@dataclass(frozen=True)
class MapAudit:
    map_name: str
    diff: StateDiff

    @property
    def missing_in_our_map(self) -> frozenset[int]:
        return self.diff.only_in_right

    @property
    def extra_in_our_map(self) -> frozenset[int]:
        return self.diff.only_in_left

    @property
    def label_mismatches(self) -> tuple[tuple[int, str, str], ...]:
        return self.diff.label_mismatches


@dataclass(frozen=True)
class AuditReport:
    freshservice_choices: tuple[FreshserviceStatusChoice, ...]
    audits: tuple[MapAudit, ...]
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def has_issues(self) -> bool:
        return any(not a.diff.is_empty for a in self.audits) or bool(self.warnings)


class AuditStates:
    def __init__(self, freshservice: FreshserviceClient) -> None:
        self._fs = freshservice

    def run(self) -> AuditReport:
        choices = self._fs.get_status_choices()
        warnings: list[str] = []
        if not choices:
            warnings.append(
                "No se pudieron obtener choices del status en /ticket_form_fields. "
                "El reporte sólo mostrará las inconsistencias internas entre maps."
            )
        fs_map = _choices_to_state_map(choices)
        audits = tuple(
            MapAudit(map_name=m.name, diff=m.diff(fs_map)) for m in all_freshservice_maps()
        )
        return AuditReport(
            freshservice_choices=tuple(
                FreshserviceStatusChoice(
                    status_id=c.status_id,
                    label=c.label,
                    display_label=c.display_label,
                    is_default=c.is_default,
                )
                for c in choices
            ),
            audits=audits,
            warnings=tuple(warnings),
        )


def _choices_to_state_map(choices: list[StatusChoice]) -> StateMap:
    mapping = {c.status_id: c.label for c in choices}
    return StateMap(name="Freshservice (live)", mapping=mapping)
