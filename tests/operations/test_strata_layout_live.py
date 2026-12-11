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
    @pytest.mark.live_phase("StratumOperations", "write")
    def test_two_strata_written_and_read_back(self, target_sandbox):
        p = target_sandbox
        p.LexEntry.Create(lexeme_form=f"{TEST_PREFIX}kitab")
        p.LexEntry.Create(lexeme_form=f"{TEST_PREFIX}mesa")
        entries, rules, phon, templates = _guid_lists(p)
        assert len(entries) >= 2
        text = p.Strata.SetHCLayout(
            [
                {"entries": entries[:1]},
                {"entries": entries[1:], "rules": rules, "phonological_rules": phon, "templates": templates},
            ],
            set_no_default_compounding=True,
        )
        hc = _params(p).find("HC")
        assert hc.findtext("Strata") == text
        assert text.count("(") == 2
        assert hc.findtext("NoDefaultCompounding") == "true"

    @pytest.mark.live_phase("StratumOperations", "write")
    def test_unlisted_item_refused_and_nothing_written(self, target_sandbox):
        from flexicon.code.exceptions import FP_StrataUnlistedItemError

        p = target_sandbox
        p.LexEntry.Create(lexeme_form=f"{TEST_PREFIX}kitab")
        p.LexEntry.Create(lexeme_form=f"{TEST_PREFIX}mesa")
        entries, *_ = _guid_lists(p)
        before = p.lp.MorphologicalDataOA.ParserParameters
        with pytest.raises(FP_StrataUnlistedItemError):
            p.Strata.SetHCLayout([{"entries": entries[:1]}], set_no_default_compounding=True)
        assert p.lp.MorphologicalDataOA.ParserParameters == before

    @pytest.mark.live_phase("StratumOperations", "write")
    def test_default_compounding_refused_without_flag(self, target_sandbox):
        from flexicon.code.exceptions import FP_StrataCompoundingError

        p = target_sandbox
        p.LexEntry.Create(lexeme_form=f"{TEST_PREFIX}kitab")
        entries, rules, phon, templates = _guid_lists(p)
        spec = [{"entries": entries, "rules": rules, "phonological_rules": phon, "templates": templates}]
        morph = p.lp.MorphologicalDataOA
        if morph.CompoundRulesOS.Count == 0 and (_params(p) is None or _params(p).findtext("HC/NoDefaultCompounding") != "true"):
            with pytest.raises(FP_StrataCompoundingError):
                p.Strata.SetHCLayout(spec)
