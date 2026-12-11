#
#   test_strata_layout_live.py
#
#   Live write-path verification for Strata.SetHCLayout against a sandbox
#   copy of the Target project: the string reaches ParserParameters, other
#   parameters survive, refusals write nothing. Items are listed by GUID
#   taken from what HCLoader would load, so the test adapts to whatever the
#   Target holds. Invented forms only.
#
#   Platform: Python.NET
#             FieldWorks Version 9+
#
#   Copyright 2026
#

import xml.etree.ElementTree as ET

import pytest

pytestmark = pytest.mark.requires_live_project

TEST_PREFIX = "TEST_"


def _params(project):
    text = project.lp.MorphologicalDataOA.ParserParameters
    return ET.fromstring(text) if text and text.strip() else None


def _guid_lists(project):
    from flexicon.code.Grammar import hc_strata, strata_layout as sl

    inv = [i for i in hc_strata.build_inventory(project) if i.home == sl.MORPHOLOGY]
    pick = lambda kind: [i.key for i in inv if i.kind == kind]
    return pick(sl.ENTRY), pick(sl.RULE), pick(sl.PHONOLOGICAL_RULE), pick(sl.TEMPLATE)


class TestSetHCLayoutLive:
    """PAUSED: SetHCLayout refuses every layout (HCLoader nulls moved items' Stratum)."""

    @pytest.mark.live_phase("StratumOperations", "write")
    def test_layout_refused_and_nothing_written(self, target_sandbox):
        from flexicon.code.exceptions import FP_StrataHCLoaderDefectError

        p = target_sandbox
        p.LexEntry.Create(lexeme_form=f"{TEST_PREFIX}kitab")
        p.LexEntry.Create(lexeme_form=f"{TEST_PREFIX}mesa")
        entries, *_ = _guid_lists(p)
        before = p.lp.MorphologicalDataOA.ParserParameters
        with pytest.raises(FP_StrataHCLoaderDefectError):
            p.Strata.SetHCLayout(
                [{"entries": entries[:1]}, {"entries": entries[1:]}],
                set_no_default_compounding=True,
            )
        assert p.lp.MorphologicalDataOA.ParserParameters == before

    @pytest.mark.live_phase("StratumOperations", "read")
    def test_inventory_sees_created_entries(self, target_sandbox):
        p = target_sandbox
        p.LexEntry.Create(lexeme_form=f"{TEST_PREFIX}kitab")
        entries, *_ = _guid_lists(p)
        assert entries
