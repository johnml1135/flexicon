#
#   test_fx09_hermitcrab_import_offline.py
#
#   Offline tests (no LCM) for the HermitCrab grammar.xml parser and the
#   named refusals of flexicon.importers.hermitcrab_parse.
#
#   Platform: pure Python
#   Copyright 2026
#

import pytest

from flexicon.importers.hermitcrab_parse import (
    HermitCrabImportRefusal, affix_form, env_abbreviation, parse_grammar)

GRAMMAR = """<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE HermitCrabInput SYSTEM "HermitCrabInput.dtd">
<HermitCrabInput>
  <Language>
    <Name>T</Name>
    <PartsOfSpeech><PartOfSpeech id="posN"><Name>N</Name></PartOfSpeech></PartsOfSpeech>
    <CharacterDefinitionTable id="tbl"><Name>Main</Name><SegmentDefinitions>
<SegmentDefinition id="sp"><Representations><Representation>p</Representation></Representations></SegmentDefinition><SegmentDefinition id="st"><Representations><Representation>t</Representation></Representations></SegmentDefinition>
    </SegmentDefinitions></CharacterDefinitionTable>
    <PhonologicalRuleDefinitions>
      <PhonologicalRule id="prDelP"><Name>delP</Name>
        <PhoneticInput><PhoneticSequence><Segment segment="sp" /></PhoneticSequence></PhoneticInput>
        <PhonologicalSubrules><PhonologicalSubrule><PhoneticOutput /></PhonologicalSubrule></PhonologicalSubrules>
      </PhonologicalRule>
      @@EXTRA_RULE@@
    </PhonologicalRuleDefinitions>
    <Strata>
      <Stratum characterDefinitionTable="tbl" phonologicalRules="prDelP" morphologicalRuleOrder="unordered" isActive="yes"><Name>S1</Name>
        <LexicalEntries>
          <LexicalEntry id="e1" partOfSpeech="posN"><Allomorphs><Allomorph id="a1"><PhoneticShape>ptt</PhoneticShape></Allomorph></Allomorphs><MorphemeId>R</MorphemeId></LexicalEntry>
        </LexicalEntries>
      </Stratum>
      @@EXTRA_STRATUM@@
    </Strata>
  </Language>
</HermitCrabInput>
"""


def _write(tmp_path, extra_rule="", extra_stratum=""):
    p = tmp_path / "grammar.xml"
    p.write_text(GRAMMAR.replace("@@EXTRA_RULE@@", extra_rule)
                 .replace("@@EXTRA_STRATUM@@", extra_stratum), encoding="utf-8")
    return str(p)


class TestParse:
    def test_minimal_grammar_parses_to_model(self, tmp_path):
        m = parse_grammar(_write(tmp_path))
        assert [p.representations[0] for p in m.phonemes] == ["p", "t"]
        assert len(m.phon_rules) == 1
        assert m.entries[0].allomorphs[0].shape == "ptt"

    def test_missing_file_raises(self, tmp_path):
        with pytest.raises(Exception):
            parse_grammar(str(tmp_path / "nope.xml"))


class TestRefusals:
    def test_metathesis_rule_is_refused_with_element_path(self, tmp_path):
        rule = ('<MetathesisRule id="mt"><Name>swap</Name><PhoneticInput>'
                '<PhoneticSequence><Segment segment="sp" /><Segment segment="st" />'
                '</PhoneticSequence></PhoneticInput></MetathesisRule>')
        with pytest.raises(HermitCrabImportRefusal) as e:
            parse_grammar(_write(tmp_path, extra_rule=rule))
        assert "MetathesisRule[mt]" in str(e.value)
        assert "unsupported" in str(e.value)

    def test_second_stratum_is_refused(self, tmp_path):
        stratum = ('<Stratum characterDefinitionTable="tbl" morphologicalRuleOrder='
                   '"unordered" isActive="yes"><Name>S2</Name></Stratum>')
        with pytest.raises(HermitCrabImportRefusal) as e:
            parse_grammar(_write(tmp_path, extra_stratum=stratum))
        assert "strata" in str(e.value)

    def test_refusal_names_a_path_under_the_root(self, tmp_path):
        rule = ('<MetathesisRule id="mt"><Name>x</Name></MetathesisRule>')
        with pytest.raises(HermitCrabImportRefusal) as e:
            parse_grammar(_write(tmp_path, extra_rule=rule))
        assert str(e.value).startswith("HermitCrabInput/Language/")


class TestHelpers:
    def test_affix_form_strips_attaching_boundary(self):
        assert affix_form("ta+", True) == "ta"
        assert affix_form("+ed", False) == "ed"

    def test_env_abbreviation_replaces_reserved_characters(self):
        assert "[" not in env_abbreviation("C[a](b)_#")
