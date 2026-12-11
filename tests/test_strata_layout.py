#
#   test_strata_layout.py
#
#   Pure-logic tests for the HC/Strata planner (flexicon/code/Grammar/
#   strata_layout.py). No FieldWorks, no LCM: the module is loaded by path
#   under stub parent packages, so `import flexicon` (which needs
#   FieldWorks) never runs. Forms are invented.
#
#   Platform: Python.NET / FieldWorks 9+ (live half: tests/operations/
#   test_strata_layout_live.py)
#
#   Copyright 2026
#

import importlib.util
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1] / "flexicon" / "code"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def sl():
    saved = {k: sys.modules.get(k) for k in ("flexicon", "flexicon.code", "flexicon.code.Grammar")}
    for key, sub in (("flexicon", ""), ("flexicon.code", "code"), ("flexicon.code.Grammar", "code/Grammar")):
        pkg = types.ModuleType(key)
        pkg.__path__ = [str(ROOT.parent / sub)] if sub else [str(ROOT.parent)]
        sys.modules[key] = pkg
    saved_exc = sys.modules.get("flexicon.code.exceptions")
    _load("flexicon.code.exceptions", ROOT / "exceptions.py")
    module = _load("flexicon.code.Grammar.strata_layout", ROOT / "Grammar" / "strata_layout.py")
    exc = sys.modules["flexicon.code.exceptions"]
    yield module, exc
    for key, value in saved.items():
        if value is None:
            sys.modules.pop(key, None)
        else:
            sys.modules[key] = value
    sys.modules.pop("flexicon.code.Grammar.strata_layout", None)
    if saved_exc is None:
        sys.modules.pop("flexicon.code.exceptions", None)


def item(sl, kind, key, name, home=None):
    m, _ = sl
    return m.InventoryItem(kind, key, name, name, home or m.MORPHOLOGY)


def req(sl, items, label="s", order="unordered", cyclic=False, table=None):
    m, _ = sl
    return m.StratumRequest(label, order, cyclic, table, items)


def base(sl):
    m, _ = sl
    return [
        item(sl, m.ENTRY, "e1", "kitab"),
        item(sl, m.ENTRY, "e2", "mesa"),
        item(sl, m.RULE, "r1", "-an"),
        item(sl, m.PHONOLOGICAL_RULE, "p1", "Assim"),
        item(sl, m.TEMPLATE, "t1", "Verb"),
    ]


class TestPlan:
    def test_two_strata_groups_by_name_in_order(self, sl):
        m, _ = sl
        groups = m.plan_strata(
            [req(sl, [(m.ENTRY, "e1"), (m.RULE, "r1")]),
             req(sl, [(m.ENTRY, "e2"), (m.PHONOLOGICAL_RULE, "p1"), (m.TEMPLATE, "t1")])],
            base(sl),
        )
        assert groups == [["kitab", "-an"], ["mesa", "Assim", "Verb"]]
        assert m.to_strata_string(groups) == "(kitab, -an), (mesa, Assim, Verb)"

    def test_clitics_marker_last_is_accepted_and_not_written(self, sl):
        m, _ = sl
        inv = base(sl) + [item(sl, m.ENTRY, "c1", "ku", m.CLITICS)]
        groups = m.plan_strata(
            [req(sl, [(m.ENTRY, k) for k in ("e1", "e2")] + [(m.RULE, "r1"), (m.PHONOLOGICAL_RULE, "p1"), (m.TEMPLATE, "t1")]),
             req(sl, [], label="Clitics")],
            inv,
        )
        assert len(groups) == 1

    def test_slotted_rule_is_in_no_stratum_and_needs_no_listing(self, sl):
        m, _ = sl
        inv = base(sl) + [item(sl, m.RULE, "sl", "-ta", m.SLOTTED)]
        groups = m.plan_strata([req(sl, [(m.ENTRY, "e1"), (m.ENTRY, "e2"), (m.RULE, "r1"), (m.PHONOLOGICAL_RULE, "p1"), (m.TEMPLATE, "t1")])], inv)
        assert groups == [["kitab", "mesa", "-an", "Assim", "Verb"]]

    def test_same_name_twice_in_one_stratum_collapses(self, sl):
        m, _ = sl
        inv = [item(sl, m.ENTRY, "e1", "pa"), item(sl, m.RULE, "r1", "pa")]
        assert m.plan_strata([req(sl, [(m.ENTRY, "e1"), (m.RULE, "r1")])], inv) == [["pa"]]


class TestRefusals:
    def run(self, sl, requests, inv=None):
        return sl[0].plan_strata(requests, inv if inv is not None else base(sl))

    def full(self, sl):
        m, _ = sl
        return [(m.ENTRY, "e1"), (m.ENTRY, "e2"), (m.RULE, "r1"), (m.PHONOLOGICAL_RULE, "p1"), (m.TEMPLATE, "t1")]

    def test_linear_order(self, sl):
        with pytest.raises(sl[1].FP_StrataOrderError, match="linear"):
            self.run(sl, [req(sl, self.full(sl), order="linear")])

    def test_cyclic(self, sl):
        with pytest.raises(sl[1].FP_StrataOrderError, match="cyclic"):
            self.run(sl, [req(sl, self.full(sl), cyclic=True)])

    def test_other_table(self, sl):
        with pytest.raises(sl[1].FP_StrataTableError):
            self.run(sl, [req(sl, self.full(sl), table="alt")])

    def test_clitics_not_last(self, sl):
        with pytest.raises(sl[1].FP_StrataCliticsNotLastError):
            self.run(sl, [req(sl, [], label="Clitics"), req(sl, self.full(sl))])

    def test_clitic_item_listed(self, sl):
        m, e = sl
        inv = base(sl) + [item(sl, m.ENTRY, "c1", "ku", m.CLITICS)]
        with pytest.raises(e.FP_StrataCliticItemError):
            self.run(sl, [req(sl, self.full(sl) + [(m.ENTRY, "c1")])], inv)

    def test_slotted_rule_listed(self, sl):
        m, e = sl
        inv = base(sl) + [item(sl, m.RULE, "sl", "-ta", m.SLOTTED)]
        with pytest.raises(e.FP_StrataSlottedRuleError):
            self.run(sl, [req(sl, self.full(sl) + [(m.RULE, "sl")])], inv)

    def test_unlisted_item(self, sl):
        m, e = sl
        with pytest.raises(e.FP_StrataUnlistedItemError, match="mesa"):
            self.run(sl, [req(sl, [(m.ENTRY, "e1"), (m.RULE, "r1"), (m.PHONOLOGICAL_RULE, "p1"), (m.TEMPLATE, "t1")])])

    def test_doubly_listed_item(self, sl):
        m, e = sl
        with pytest.raises(e.FP_StrataDuplicateItemError):
            self.run(sl, [req(sl, self.full(sl)), req(sl, [(m.RULE, "r1")])])

    def test_unknown_item(self, sl):
        m, e = sl
        with pytest.raises(e.FP_StrataItemKindError):
            self.run(sl, [req(sl, self.full(sl) + [(m.RULE, "nope")])])

    def test_name_clash_across_strata(self, sl):
        m, e = sl
        inv = [item(sl, m.ENTRY, "e1", "pa"), item(sl, m.RULE, "r1", "pa")]
        with pytest.raises(e.FP_StrataNameClashError, match='"pa"'):
            self.run(sl, [req(sl, [(m.ENTRY, "e1")]), req(sl, [(m.RULE, "r1")])], inv)

    def test_name_clash_with_clitics(self, sl):
        m, e = sl
        inv = [item(sl, m.ENTRY, "e1", "pa"), item(sl, m.RULE, "c1", "pa", m.CLITICS)]
        with pytest.raises(e.FP_StrataNameClashError, match="Clitics"):
            self.run(sl, [req(sl, [(m.ENTRY, "e1")])], inv)

    def test_slotted_name_does_not_clash(self, sl):
        m, _ = sl
        inv = [item(sl, m.ENTRY, "e1", "pa"), item(sl, m.RULE, "s1", "pa", m.SLOTTED)]
        assert m.plan_strata([req(sl, [(m.ENTRY, "e1")])], inv) == [["pa"]]

    @pytest.mark.parametrize("name", ["", " pa", "pa ", "p,a", "p(a", "p)a", "Morphology", "Clitics"])
    def test_unusable_names(self, sl, name):
        m, e = sl
        with pytest.raises(e.FP_StrataNameError):
            m.plan_strata([req(sl, [(m.ENTRY, "e1")])], [item(sl, m.ENTRY, "e1", name)])

    def test_no_strata_and_empty_stratum(self, sl):
        m, e = sl
        with pytest.raises(e.FP_StrataEmptyError):
            self.run(sl, [])
        with pytest.raises(e.FP_StrataEmptyError):
            self.run(sl, [req(sl, self.full(sl)), req(sl, [])])

    def test_every_refusal_is_a_parameter_error(self, sl):
        _, e = sl
        for name in dir(e):
            if name.startswith("FP_Strata") and name != "FP_StrataLayoutError":
                assert issubclass(getattr(e, name), e.FP_StrataLayoutError)
                assert getattr(e, name).reason != "strata-layout"
        assert issubclass(e.FP_StrataLayoutError, e.FP_ParameterError)


class TestHCLoaderDefectRefusal:
    def test_any_layout_is_refused_before_anything_is_read(self, sl):
        m, e = sl
        with pytest.raises(e.FP_StrataHCLoaderDefectError, match="Remove before Add") as info:
            m.refuse_hcloader_defect([{"entries": []}, {"entries": []}])
        assert "MoveMatchingItems" in str(info.value)
        assert "Nothing was written" in str(info.value)

    def test_single_stratum_and_malformed_input_are_refused_too(self, sl):
        m, e = sl
        for spec in ([{"entries": []}], [], None):
            with pytest.raises(e.FP_StrataHCLoaderDefectError):
                m.refuse_hcloader_defect(spec)

    def test_defect_error_is_a_layout_error_with_its_own_reason(self, sl):
        _, e = sl
        assert issubclass(e.FP_StrataHCLoaderDefectError, e.FP_StrataLayoutError)
        assert e.FP_StrataHCLoaderDefectError.reason == "hcloader-defect"
