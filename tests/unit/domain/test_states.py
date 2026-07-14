"""Unit tests for domain.states — StateMap.diff and the documented maps."""

from __future__ import annotations

from types import MappingProxyType

from audit import (
    StateMap,
    all_freshservice_maps,
    all_status_maps,
    m1_routing,
    m2_reporte,
    m3_corto,
    m4_db,
)


def _map(name: str, m: dict[int, str]) -> StateMap:
    return StateMap(name=name, mapping=MappingProxyType(m))


# ─────────────────────────── StateMap.diff ───────────────────────────


class TestStateMapDiff:
    def test_identical_maps_have_empty_diff(self) -> None:
        a = _map("a", {1: "x", 2: "y"})
        b = _map("b", {1: "x", 2: "y"})
        diff = a.diff(b)
        assert diff.is_empty

    def test_detects_ids_only_in_left(self) -> None:
        a = _map("a", {1: "x", 2: "y", 3: "z"})
        b = _map("b", {1: "x"})
        diff = a.diff(b)
        assert diff.only_in_left == frozenset({2, 3})
        assert diff.only_in_right == frozenset()

    def test_detects_ids_only_in_right(self) -> None:
        a = _map("a", {1: "x"})
        b = _map("b", {1: "x", 5: "w"})
        diff = a.diff(b)
        assert diff.only_in_left == frozenset()
        assert diff.only_in_right == frozenset({5})

    def test_detects_label_mismatches_sorted_by_id(self) -> None:
        a = _map("a", {1: "X", 2: "Y", 3: "Z"})
        b = _map("b", {1: "X", 2: "yy", 3: "ZZ"})
        diff = a.diff(b)
        assert diff.label_mismatches == ((2, "Y", "yy"), (3, "Z", "ZZ"))

    def test_is_empty_false_when_mismatch_present(self) -> None:
        a = _map("a", {1: "X"})
        b = _map("b", {1: "Y"})
        assert not a.diff(b).is_empty

    def test_diff_is_symmetric_in_size(self) -> None:
        a = _map("a", {1: "X", 2: "Y"})
        b = _map("b", {2: "Y", 3: "Z"})
        d_ab = a.diff(b)
        d_ba = b.diff(a)
        assert d_ab.only_in_left == d_ba.only_in_right
        assert d_ab.only_in_right == d_ba.only_in_left


# ─────────────────────────── lookup / label_or_unknown ───────────────


class TestStateMapLookup:
    def test_lookup_returns_label_when_present(self) -> None:
        sm = _map("m", {2: "Open"})
        assert sm.lookup(2) == "Open"

    def test_lookup_returns_none_when_missing(self) -> None:
        sm = _map("m", {2: "Open"})
        assert sm.lookup(99) is None

    def test_label_or_unknown_returns_fallback_string(self) -> None:
        sm = _map("m", {2: "Open"})
        assert sm.label_or_unknown(99) == "Desconocido (99)"


# ─────────────────────────── documented maps ─────────────────────────


class TestDocumentedMaps:
    """Sanity checks: the maps we ship match the Freshservice live catalogue."""

    _EXPECTED_IDS = frozenset(range(2, 12))

    def test_m1_routing_covers_all_freshservice_ids(self) -> None:
        assert m1_routing().ids() == self._EXPECTED_IDS

    def test_m2_covers_all_freshservice_ids(self) -> None:
        assert m2_reporte().ids() == self._EXPECTED_IDS

    def test_m3_covers_all_freshservice_ids(self) -> None:
        assert m3_corto().ids() == self._EXPECTED_IDS

    def test_m3_separates_resolved_from_closed(self) -> None:
        m3 = m3_corto()
        assert m3.lookup(4) == "Resolved"
        assert m3.lookup(5) == "Closed"
        assert m3.lookup(4) != m3.lookup(5)

    def test_m1_m2_m3_have_identical_labels(self) -> None:
        """After correction they all use Freshservice canonical labels."""
        m1, m2, m3 = m1_routing(), m2_reporte(), m3_corto()
        assert m1.diff(m2).is_empty
        assert m2.diff(m3).is_empty

    def test_m4_has_internal_db_classification_only(self) -> None:
        assert m4_db().ids() == frozenset({1, 2, 3, 4})

    def test_all_status_maps_returns_four(self) -> None:
        assert len(all_status_maps()) == 4

    def test_all_freshservice_maps_excludes_m4(self) -> None:
        names = {m.name for m in all_freshservice_maps()}
        assert "M4 — id_estado DB" not in names
        assert len(all_freshservice_maps()) == 3
