#
#   test_fx09_hcxml_norm_diff.py
#
#   Offline tests (no FieldWorks) for tools/hcxml_norm_diff.py, the
#   instrument that compares an imported project's HCLoader projection
#   with an fpc witness. Every id reference must resolve to a content key,
#   so a mis-wired reference is a diff and a pure renumbering is not.
#
#   Platform: pure Python
#   Copyright 2026
#

import copy
import os
import sys
import xml.etree.ElementTree as ET

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import hcxml_norm_diff as nd  # noqa: E402

BASE = """<?xml version="1.0" encoding="utf-8"?>
<HermitCrabInput><Language><Name>x</Name>
<PartsOfSpeech><PartOfSpeech id="pos1"><Name>N</Name></PartOfSpeech>
<PartOfSpeech id="pos2"><Name>V</Name></PartOfSpeech></PartsOfSpeech>
<PhonologicalFeatureSystem>
<SymbolicFeature id="feat1"><Name>voice</Name><Symbols><Symbol id="sym1">plus</Symbol><Symbol id="sym2">minus</Symbol></Symbols></SymbolicFeature>
</PhonologicalFeatureSystem>
<MorphologicalPhonologicalRuleFeatures>
<MorphologicalPhonologicalRuleFeature id="mpr1">Irregular</MorphologicalPhonologicalRuleFeature>
<MorphologicalPhonologicalRuleFeature id="mpr2">Variant</MorphologicalPhonologicalRuleFeature>
</MorphologicalPhonologicalRuleFeatures>
<CharacterDefinitionTable id="table1"><Name>t</Name><SegmentDefinitions>
<SegmentDefinition id="char1"><Representations><Representation>a</Representation></Representations></SegmentDefinition>
<SegmentDefinition id="char2"><Representations><Representation>b</Representation></Representations></SegmentDefinition>
</SegmentDefinitions></CharacterDefinitionTable>
<NaturalClasses>
<SegmentNaturalClass id="nc1"><Name>Vowels</Name><Segment segment="char1" /></SegmentNaturalClass>
<SegmentNaturalClass id="nc2"><Name>Cons</Name><Segment segment="char2" /></SegmentNaturalClass>
</NaturalClasses>
<PhonologicalRuleDefinitions>
<PhonologicalRule id="prule1"><Name>r1</Name><PhoneticInput /><PhonologicalSubrules>
<PhonologicalSubrule requiredMPRFeatures="@MPR@"><PhoneticOutput /><Environment><LeftEnvironment><PhoneticTemplate><PhoneticSequence><SimpleContext naturalClass="@NC@" /></PhoneticSequence></PhoneticTemplate></LeftEnvironment></Environment></PhonologicalSubrule>
</PhonologicalSubrules></PhonologicalRule>
</PhonologicalRuleDefinitions>
<Strata><Stratum characterDefinitionTable="table1" phonologicalRules="prule1" morphologicalRules="@STRATUM@">
<Name>S</Name>
<MorphologicalRuleDefinitions>
<MorphologicalRule id="mrule1" requiredPartsOfSpeech="pos1"><Name>one</Name><MorphologicalSubrules><MorphologicalSubrule id="msubrule1"><MorphologicalInput><PhoneticSequence id="msubrule1_stem" /></MorphologicalInput><MorphologicalOutput><CopyFromInput index="msubrule1_stem" /></MorphologicalOutput></MorphologicalSubrule></MorphologicalSubrules></MorphologicalRule>
<MorphologicalRule id="mrule2" requiredPartsOfSpeech="pos1"><Name>two</Name><MorphologicalSubrules><MorphologicalSubrule id="msubrule2"><MorphologicalInput><PhoneticSequence id="msubrule2_stem" /></MorphologicalInput><MorphologicalOutput><CopyFromInput index="msubrule2_stem" /></MorphologicalOutput></MorphologicalSubrule></MorphologicalSubrules></MorphologicalRule>
<MorphologicalRule id="mrule3" requiredPartsOfSpeech="pos1"><Name>three</Name><MorphologicalSubrules><MorphologicalSubrule id="msubrule3"><MorphologicalInput><PhoneticSequence id="msubrule3_stem" /></MorphologicalInput><MorphologicalOutput><CopyFromInput index="msubrule3_stem" /></MorphologicalOutput></MorphologicalSubrule></MorphologicalSubrules></MorphologicalRule>
</MorphologicalRuleDefinitions>
<AffixTemplates><AffixTemplate requiredPartsOfSpeech="pos1"><Name>T</Name>
@SLOTS@
</AffixTemplate></AffixTemplates>
<LexicalEntries>
<LexicalEntry id="entry1" partOfSpeech="pos1"><Allomorphs><Allomorph id="allo1"><PhoneticShape>ka</PhoneticShape></Allomorph><Allomorph id="allo2"><PhoneticShape>ke</PhoneticShape></Allomorph></Allomorphs><Gloss>K</Gloss></LexicalEntry>
<LexicalEntry id="entry2" partOfSpeech="pos1"><Allomorphs><Allomorph id="allo3"><PhoneticShape>ma</PhoneticShape></Allomorph></Allomorphs><Gloss>M</Gloss></LexicalEntry>
<LexicalEntry id="entry3" partOfSpeech="pos1"><Allomorphs><Allomorph id="allo4"><PhoneticShape>na</PhoneticShape></Allomorph></Allomorphs><Gloss>N</Gloss></LexicalEntry>
</LexicalEntries></Stratum></Strata>
<MorphemeCoOccurrenceRules><MorphemeCoOccurrenceRule primaryMorpheme="@MPRIM@" otherMorphemes="@MOTHER@" adjacency="anywhere" /></MorphemeCoOccurrenceRules>
<AllomorphCoOccurrenceRules><AllomorphCoOccurrenceRule primaryAllomorph="@APRIM@" otherAllomorphs="@AOTHER@" adjacency="anywhere" /></AllomorphCoOccurrenceRules>
</Language></HermitCrabInput>
"""

DEFAULTS = {
    "MPR": "mpr1", "NC": "nc1", "STRATUM": "mrule1 mrule2 mrule3",
    "SLOTS": ('<Slot optional="true" morphologicalRules="mrule1 mrule2"><Name>s1</Name></Slot>'
              '<Slot optional="true" morphologicalRules="mrule3"><Name>s2</Name></Slot>'),
    "MPRIM": "entry1", "MOTHER": "entry2", "APRIM": "allo1", "AOTHER": "allo3",
}


def build(**kw):
    text = BASE
    for k, v in dict(DEFAULTS, **kw).items():
        text = text.replace("@%s@" % k, v)
    return ET.fromstring(text)


def lines(root):
    return nd.canon_tree(root)


def diff_of(**kw):
    return nd.diff_lines(lines(build()), lines(build(**kw)))


class TestMisWiringsAreDiffs:
    def test_identical_documents_have_no_diff(self):
        assert diff_of() == []

    def test_different_mpr_feature_is_a_diff(self):
        assert diff_of(MPR="mpr2")

    def test_different_natural_class_is_a_diff(self):
        assert diff_of(NC="nc2")

    def test_allomorph_cooccurrence_naming_different_allomorphs_is_a_diff(self):
        assert diff_of(AOTHER="allo4")
        assert diff_of(APRIM="allo2")

    def test_morpheme_cooccurrence_naming_different_morphemes_is_a_diff(self):
        assert diff_of(MOTHER="entry3")

    def test_reversed_direction_is_a_diff(self):
        assert diff_of(MPRIM="entry2", MOTHER="entry1")

    def test_wrong_rule_in_a_slot_is_a_diff(self):
        slots = ('<Slot optional="true" morphologicalRules="mrule1 mrule3"><Name>s1</Name></Slot>'
                 '<Slot optional="true" morphologicalRules="mrule3"><Name>s2</Name></Slot>')
        assert diff_of(SLOTS=slots)

    def test_rule_order_within_a_slot_is_not_a_diff(self):
        # IMoInflAffixSlot.Affixes is an LCM reference collection: its order is creation
        # order, so it cannot be compared (which rules it holds still can, above).
        slots = ('<Slot optional="true" morphologicalRules="mrule2 mrule1"><Name>s1</Name></Slot>'
                 '<Slot optional="true" morphologicalRules="mrule3"><Name>s2</Name></Slot>')
        assert diff_of(SLOTS=slots) == []

    def test_reordered_slot_is_a_diff(self):
        slots = ('<Slot optional="true" morphologicalRules="mrule3"><Name>s2</Name></Slot>'
                 '<Slot optional="true" morphologicalRules="mrule1 mrule2"><Name>s1</Name></Slot>')
        assert diff_of(SLOTS=slots)

    def test_stratum_rule_order_is_a_diff(self):
        assert diff_of(STRATUM="mrule2 mrule1 mrule3")


class TestRenumberingIsNotADiff:
    def test_generated_ids_renamed_consistently_do_not_differ(self):
        text = BASE
        for k, v in DEFAULTS.items():
            text = text.replace("@%s@" % k, v)
        for old, new in (("mrule1", "mrule77"), ("allo1", "allo9"), ("entry2", "entry5"),
                         ("nc1", "nc8"), ("mpr1", "mpr6"), ("msubrule1", "msubrule40")):
            text = text.replace(old, new)
        assert nd.diff_lines(lines(build()), lines(ET.fromstring(text))) == []

    def test_unordered_collections_may_be_reordered(self):
        root = build()
        entries = root.find(".//LexicalEntries")
        entries[:] = list(reversed(list(entries)))
        rules = root.find(".//MorphologicalRuleDefinitions")
        rules[:] = list(reversed(list(rules)))
        assert nd.diff_lines(lines(build()), lines(root)) == []

    def test_content_change_is_still_a_diff(self):
        root = build()
        root.find(".//LexicalEntry/Gloss").text = "OTHER"
        assert nd.diff_lines(lines(build()), lines(root))


class TestUnresolvedReferencesAreErrors:
    @pytest.mark.parametrize("kw", [
        {"NC": "nc99"}, {"MPR": "mprX"}, {"MOTHER": "entry99"}, {"AOTHER": "allo99"},
        {"STRATUM": "mrule1 mrule99"},
    ])
    def test_unknown_id_raises(self, kw):
        with pytest.raises(ValueError, match="unresolved reference"):
            lines(build(**kw))

    def test_duplicate_id_raises(self):
        root = build()
        root.find(".//PartOfSpeech[@id='pos2']").set("id", "pos1")
        with pytest.raises(ValueError, match="duplicate id"):
            lines(root)


class TestSets:
    def test_feature_values_of_a_segment_are_a_set(self):
        a = ET.fromstring(
            '<R><SegmentDefinition id="c1"><Representations><Representation>a</Representation>'
            '</Representations><FeatureValue feature="f1" symbolValues="s1" />'
            '<FeatureValue feature="f2" symbolValues="s2" /></SegmentDefinition>'
            '<SymbolicFeature id="f1"><Name>x</Name><Symbols><Symbol id="s1">p</Symbol></Symbols></SymbolicFeature>'
            '<SymbolicFeature id="f2"><Name>y</Name><Symbols><Symbol id="s2">q</Symbol></Symbols></SymbolicFeature></R>')
        b = copy.deepcopy(a)
        seg = b.find("SegmentDefinition")
        seg[:] = [seg[0], seg[2], seg[1]]
        assert nd.diff_lines(nd.canon_tree(a), nd.canon_tree(b)) == []


TWINS = """<R>
<PartOfSpeech id="pos1"><Name>N</Name></PartOfSpeech>
<MorphologicalRule id="mrule1" requiredPartsOfSpeech="pos1"><Name>d</Name><MorphologicalSubrules>
<MorphologicalSubrule id="ms1"><MorphologicalOutput><InsertSegments><PhoneticShape>+d</PhoneticShape></InsertSegments></MorphologicalOutput></MorphologicalSubrule>
<MorphologicalSubrule id="ms2"><MorphologicalOutput><InsertSegments><PhoneticShape>+d</PhoneticShape></InsertSegments></MorphologicalOutput></MorphologicalSubrule>
</MorphologicalSubrules></MorphologicalRule>
<LexicalEntries>
<LexicalEntry id="e1" partOfSpeech="pos1"><Allomorphs><Allomorph id="a1"><PhoneticShape>sag</PhoneticShape></Allomorph></Allomorphs></LexicalEntry>
<LexicalEntry id="e2" partOfSpeech="pos1"><Allomorphs><Allomorph id="a2"><PhoneticShape>tag</PhoneticShape></Allomorph></Allomorphs></LexicalEntry>
</LexicalEntries>
<AllomorphCoOccurrenceRules>
<AllomorphCoOccurrenceRule primaryAllomorph="a1" otherAllomorphs="@X@" />
<AllomorphCoOccurrenceRule primaryAllomorph="a2" otherAllomorphs="@Y@" />
</AllomorphCoOccurrenceRules></R>"""


def twins(x, y, swap=False):
    root = ET.fromstring(TWINS.replace("@X@", x).replace("@Y@", y))
    if swap:
        subs = root.find(".//MorphologicalSubrules")
        subs[:] = list(reversed(list(subs)))
    return nd.canon_tree(root)


class TestInterchangeableTwins:
    def test_swapping_identical_subrules_with_their_referrers_is_not_a_diff(self):
        # sag excludes the first twin, tag the second; the same grammar listed the other
        # way round (and so labelled the other way round) is the same grammar.
        assert nd.diff_lines(twins("ms1", "ms2"), twins("ms2", "ms1", swap=True)) == []

    def test_pointing_both_prohibitions_at_one_twin_is_a_diff(self):
        assert nd.diff_lines(twins("ms1", "ms2"), twins("ms1", "ms1"))

    def test_stratum_rule_list_is_a_set_only_when_unordered(self):
        def stratum(order, rules):
            return nd.canon_tree(ET.fromstring(
                '<R><MorphologicalRule id="r1"><Name>a</Name></MorphologicalRule>'
                '<MorphologicalRule id="r2"><Name>b</Name></MorphologicalRule>'
                '<Stratum morphologicalRuleOrder="%s" morphologicalRules="%s"/></R>' % (order, rules)))
        assert nd.diff_lines(stratum("unordered", "r1 r2"), stratum("unordered", "r2 r1")) == []
        assert nd.diff_lines(stratum("linear", "r1 r2"), stratum("linear", "r2 r1"))
