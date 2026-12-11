#
#   test_parser_parameters.py
#
#   Offline tests for flexicon/code/Shared/parser_parameters.py: the pure
#   XML read/merge/validate layer behind project.ParserParameters. No project
#   is opened, so no `requires_live_project` marker. Field names, defaults and
#   bounds are those of FieldWorks' ParserParametersDlg.cs and HCLoader.cs
#   (cited in the module); a live round trip is in test_create_project_live.py.
#
#   Platform: Python.NET
#             FieldWorks Version 9+
#
#   Copyright 2026
#

import xml.etree.ElementTree as ET

import pytest

from flexicon.code.exceptions import FP_ParameterError
from flexicon.code.Shared import parser_parameters as pp


class TestDefaults:
    def test_default_xml_is_the_template_and_reads_every_hc_default(self):
        parsed = pp.parse_parameters(pp.default_xml())
        assert parsed["HC"] == {
            "DelReapps": 0,
            "NoDefaultCompounding": False,
            "MaxRoots": 2,
            "MaxAlternatives": 0,
            "NotOnClitics": True,
            "AcceptUnspecifiedGraphemes": False,
            "GuessRoots": True,
            "MergeAnalyses": True,
            "MergeMSAs": True,
            "MakePartialsFinal": False,
            "Strata": "",
        }
        # The XAmple block is FieldWorks' template's (NewLangProj.fwdata 4420-4429).
        assert parsed["XAmple"] == {
            "MaxPrefixes": 5,
            "MaxInfixes": 1,
            "MaxSuffixes": 5,
            "MaxInterfixes": 0,
            "MaxNulls": 1,
            "MaxAnalysesToReturn": 10,
        }
        assert "<HC" not in pp.default_xml()
        assert parsed["CompoundRules"] == {}
        assert parsed["ActiveParser"] is None

    def test_null_and_blank_xml_read_as_defaults(self):
        assert pp.parse_parameters(None)["HC"]["MaxRoots"] == 2
        assert pp.parse_parameters("  ")["HC"]["NotOnClitics"] is True

    def test_minimal_hc_element_reads_defaults_for_the_rest(self):
        parsed = pp.parse_parameters("<ParserParameters><HC /></ParserParameters>")
        assert parsed["HC"]["GuessRoots"] is True


class TestApply:
    def test_set_hc_values_round_trip_typed(self):
        xml = pp.apply_parameters(
            None,
            hc={"MaxRoots": 3, "NoDefaultCompounding": True, "Strata": "r1 r2"},
        )
        hc = pp.parse_parameters(xml)["HC"]
        assert hc["MaxRoots"] == 3
        assert hc["NoDefaultCompounding"] is True
        assert hc["Strata"] == "r1 r2"
        # HCLoader reads bools through XElement's (bool?) cast: lowercase.
        assert "<NoDefaultCompounding>true</NoDefaultCompounding>" in xml

    def test_unnamed_values_and_unknown_elements_survive(self):
        original = (
            "<ParserParameters><ActiveParser>XAmple</ActiveParser>"
            "<HC><MaxRoots>4</MaxRoots></HC><Custom><x>1</x></Custom>"
            "</ParserParameters>"
        )
        xml = pp.apply_parameters(original, hc={"DelReapps": 2})
        parsed = pp.parse_parameters(xml)
        assert parsed["HC"]["MaxRoots"] == 4
        assert parsed["HC"]["DelReapps"] == 2
        assert parsed["ActiveParser"] == "XAmple"
        assert ET.fromstring(xml).find("Custom/x").text == "1"

    def test_set_does_not_duplicate_existing_elements(self):
        xml = pp.apply_parameters(None, hc={"MaxRoots": 3})
        xml = pp.apply_parameters(xml, hc={"MaxRoots": 5})
        assert len(ET.fromstring(xml).findall("HC/MaxRoots")) == 1
        assert pp.parse_parameters(xml)["HC"]["MaxRoots"] == 5

    def test_xample_values_written_and_read(self):
        xml = pp.apply_parameters(
            None, xample={"MaxNulls": 1, "MaxAnalysesToReturn": 10}
        )
        assert pp.parse_parameters(xml)["XAmple"] == {
            "MaxNulls": 1,
            "MaxAnalysesToReturn": 10,
        }

    def test_compound_rule_max_apps_updated_by_guid_case_insensitively(self):
        guid = "11111111-2222-3333-4444-555555555555"
        xml = pp.apply_parameters(None, compound_rules={guid: 2})
        xml = pp.apply_parameters(xml, compound_rules={guid.upper(): 4})
        assert pp.parse_parameters(xml)["CompoundRules"] == {guid: 4}

    def test_active_parser_set(self):
        xml = pp.apply_parameters(None, active_parser="HC")
        assert pp.parse_parameters(xml)["ActiveParser"] == "HC"


class TestValidation:
    @pytest.mark.parametrize(
        "kwargs",
        [
            {"hc": {"Bogus": 1}},
            {"hc": {"MaxRoots": 0}},  # HC MaxRoots is 1..10
            {"hc": {"MaxRoots": 11}},
            {"hc": {"MaxRoots": "3"}},
            {"hc": {"MaxRoots": True}},
            {"hc": {"NotOnClitics": 1}},
            {"hc": {"Strata": 5}},
            {"hc": {"DelReapps": 11}},
            {"xample": {"MaxInfixes": 8}},
            {"xample": {"MaxAnalysesToReturn": -2}},
            {"xample": {"Nope": 1}},
            {"compound_rules": {"g": -1}},
            {"active_parser": "Other"},
        ],
    )
    def test_bad_values_raise_parameter_error(self, kwargs):
        with pytest.raises(FP_ParameterError):
            pp.apply_parameters(None, **kwargs)

    def test_malformed_existing_xml_raises(self):
        with pytest.raises(FP_ParameterError):
            pp.apply_parameters("<ParserParameters><HC>", hc={})

    def test_wrong_root_raises(self):
        with pytest.raises(FP_ParameterError):
            pp.apply_parameters("<Other/>", hc={})

    def test_bounds_match_fieldworks_dialog(self):
        # ParserParametersDlg.ValidateValues, lines 225-240.
        assert pp.HC_BOUNDS["MaxRoots"] == (1, 10)
        assert pp.XAMPLE_BOUNDS["MaxPrefixes"] == (0, 25)
        assert pp.XAMPLE_BOUNDS["MaxAnalysesToReturn"] == (-1, 10000)
