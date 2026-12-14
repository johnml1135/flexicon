#
#   test_fx09_hermitcrab_refusals_offline.py
#
#   Offline tests (no LCM) that every construct the HermitCrab importer
#   cannot represent is refused by named element path, and that no attribute
#   the DTD allows is silently dropped: each attribute of every covered
#   element is changed in turn and must either be refused or change the
#   parsed model.
#
#   Platform: pure Python
#   Copyright 2026
#

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import hc_rich_grammar as rich  # noqa: E402

from flexicon.importers.hermitcrab_parse import (  # noqa: E402
    HermitCrabImportRefusal, parse_grammar)

BASE = rich.tree()


def refusal_of(tmp_path, root):
    with pytest.raises(HermitCrabImportRefusal) as e:
        parse_grammar(rich.write(tmp_path, root))
    return str(e.value)


def test_the_rich_grammar_itself_parses(tmp_path):
    m = parse_grammar(rich.write(tmp_path, BASE))
    assert len(m.morph_rules) == 3 and len(m.templates) == 1 and m.unmapped == []


# (xpath, attribute, new value or None to delete, text the refusal must contain)
ATTRIBUTE_REFUSALS = [
    (".//AffixTemplate", "final", "false", "AffixTemplate[nounTemplate]/@final"),
    (".//Stratum", "phonologicalRuleOrder", "simultaneous", "Stratum[Main]/@phonologicalRuleOrder"),
    (".//MorphologicalRule[@id='mrPre']", "blockable", "false", "MorphologicalRule[mrPre]/@blockable"),
    (".//Stratum", "cyclicity", "cyclic", "@cyclicity"),
    (".//MorphologicalRule[@id='mrPre']", "partial", "true", "@partial"),
    (".//MorphologicalRule[@id='mrPre']", "isCliticRule", "true", "@isCliticRule"),
    (".//MorphologicalRule[@id='mrPre']", "multipleApplication", "2", "@multipleApplication"),
    (".//MorphologicalRule[@id='mrPre']", "requiredStemName", "x", "@requiredStemName"),
    (".//MorphologicalRule[@id='mrPre']", "requiredSubcategorizedRules", "x", "syntactic"),
    (".//MorphologicalRule[@id='mrPre']", "outputSubcategorization", "x", "syntactic"),
    (".//MorphologicalRule[@id='mrPre']", "outputObligatoryFeatures", "x", "obligatory"),
    (".//AffixTemplate", "requiredSubcategorizedRules", "x", "requiredSubcategorizedRules"),
    (".//SymbolicFeature", "defaultSymbol", "vcPlus", "defaultSymbol"),
    (".//MorphologicalPhonologicalRuleFeatureGroup", "matchType", "any", "matchType"),
    (".//MorphologicalPhonologicalRuleFeatureGroup", "outputType", "append", "outputType"),
    (".//PhonologicalRule", "multipleApplicationOrder", "upsideDown", "multipleApplicationOrder"),
    (".//MorphologicalInput[@requiredMPRFeatures]", "excludedMPRFeatures", "mprB", "excludedMPRFeatures"),
    (".//MorphologicalOutput[@redupMorphType]", "redupMorphType", "suffix", "redupMorphType"),
    (".//MorphologicalOutput[@redupMorphType]", "MPRFeatures", "mprA", "MPRFeatures"),
    (".//LexicalEntry", "partial", "true", "partial"),
    (".//LexicalEntry", "family", "x", "family"),
    (".//LexicalEntry", "subcategorizations", "x", "subcategorizations"),
    (".//LexicalEntry", "obligatoryHeadFeatures", "x", "obligatoryHeadFeatures"),
    (".//LexicalEntry", "obligatoryFootFeatures", "x", "obligatoryFootFeatures"),
    (".//LexicalEntry", "morphologicalRules", "mrPre", "morphologicalRules"),
    (".//Allomorph[@id='aR1']", "isBound", "true", "isBound"),
    (".//Allomorph[@id='aR1']", "stemName", "x", "stemName"),
    (".//MorphemeCoOccurrenceRule", "type", "require", "type"),
    (".//AllomorphCoOccurrenceRule", "type", "require", "type"),
    (".//MorphemeCoOccurrenceRule", "adjacency", "sideways", "adjacency"),
    (".//AllomorphCoOccurrenceRule", "adjacency", "sideways", "adjacency"),
    (".//MorphemeCoOccurrenceRule", "primaryMorpheme", "nope", "unknown id"),
    (".//AllomorphCoOccurrenceRule", "otherAllomorphs", "nope", "unknown id"),
    (".//Stratum", "characterDefinitionTable", "nope", "characterDefinitionTable"),
]


@pytest.mark.parametrize("xpath,attr,value,expect", ATTRIBUTE_REFUSALS)
def test_attribute_is_refused_by_named_path(tmp_path, xpath, attr, value, expect):
    msg = refusal_of(tmp_path, rich.mutated(BASE, xpath, attr, value))
    assert expect in msg
    assert msg.startswith("HermitCrabInput/Language/")


# Every element carrying isActive: "no" is refused (an object is kept or deleted, there
# is no inactive flag HCLoader reads) except a co-occurrence rule, which maps to Disabled.
INACTIVE_PATHS = [
    ".//Language", ".//PhonologicalFeatureSystem", ".//SymbolicFeature",
    ".//SegmentDefinition[@id='cP']/FeatureValue", ".//MorphologicalPhonologicalRuleFeature[@id='mprA']",
    ".//MorphologicalPhonologicalRuleFeatureGroup", ".//CharacterDefinitionTable",
    ".//SegmentDefinition[@id='cP']", ".//BoundaryDefinition[@id='bPlus']",
    ".//SegmentNaturalClass", ".//FeatureNaturalClass[@id='ncVoiced']",
    ".//PhonologicalRule", ".//PhonologicalSubrule", ".//Stratum", ".//AffixTemplate",
    ".//Slot[@optional='true']", ".//LexicalEntry", ".//Allomorph[@id='aR1']",
    ".//MorphologicalRule[@id='mrPre']", ".//MorphologicalSubrule[@id='subPre']",
]


@pytest.mark.parametrize("xpath", INACTIVE_PATHS)
def test_inactive_element_is_refused(tmp_path, xpath):
    msg = refusal_of(tmp_path, rich.mutated(BASE, xpath, "isActive", "no"))
    assert "isActive" in msg


@pytest.mark.parametrize("tag", ["MorphemeCoOccurrenceRule", "AllomorphCoOccurrenceRule"])
def test_inactive_cooccurrence_is_mapped_and_noted(tmp_path, tag):
    m = parse_grammar(rich.write(tmp_path, rich.mutated(BASE, ".//" + tag, "isActive", "no")))
    assert any(tag in note and "Disabled" in note for note in m.unmapped)


# Structural refusals: (description, mutator(root) -> root, expected text).
def _remove(xpath):
    return lambda r: rich.mutated(r, xpath, remove=True)


def _set(xpath, attr, value):
    return lambda r: rich.mutated(r, xpath, attr, value)


def _rename(xpath, tag):
    def f(r):
        import copy
        r = copy.deepcopy(r)
        r.find(xpath).tag = tag
        return r
    return f


def _add(parent_xpath, xml):
    def f(r):
        import copy
        import xml.etree.ElementTree as ET
        r = copy.deepcopy(r)
        r.find(parent_xpath).append(ET.fromstring(xml))
        return r
    return f


STRUCTURAL = [
    ("metathesis", _rename(".//PhonologicalRule", "MetathesisRule"), "metathesis"),
    ("compounding rule without a subrule", _add(".//MorphologicalRuleDefinitions", '<CompoundingRule id="cr"/>'),
     "0 CompoundingSubrule"),
    ("realizational rule", _add(".//MorphologicalRuleDefinitions", '<RealizationalRule id="rr"/>'),
     "realizational rules are not yet"),
    ("second stratum", _add(".//Strata", '<Stratum characterDefinitionTable="tbl"><Name>S2</Name></Stratum>'),
     "strata"),
    ("head feature without a name", _add(".//Language", '<HeadFeatures><SymbolicFeature id="h"/></HeadFeatures>'),
     "empty Name"),
    ("foot features", _add(".//Language", '<FootFeatures><SymbolicFeature id="f"/></FootFeatures>'),
     "foot features"),
    ("stem name without a name", _add(".//Language", '<StemNames><StemName id="s"/></StemNames>'), "empty Name"),
    ("families", _add(".//Language", '<Families><Family id="fa">x</Family></Families>'), "families"),
    ("syntactic rules", _add(".//Language", '<SyntacticRules><SyntacticRule id="sr">x</SyntacticRule></SyntacticRules>'),
     "syntactic rules"),
    ("second language", lambda r: _dup_language(r), "exactly 1 Language"),
    ("no parts of speech", _remove(".//PartsOfSpeech"), "no PartsOfSpeech"),
    ("complex feature", _add(".//PhonologicalFeatureSystem", '<ComplexFeature id="cf"><Name>c</Name></ComplexFeature>'),
     "SymbolicFeature"),
    ("feature without symbols", _remove(".//Symbols"), "no Symbol"),
    ("MPR group with another name", (lambda r: _text_of(r, ".//MorphologicalPhonologicalRuleFeatureGroup/Name", "inflClasses")),
     "is not importable"),
    ("MPR group with a subset", _set(".//MorphologicalPhonologicalRuleFeatureGroup", "features", "mprA"),
     "lists 1 of the 2"),
    ("MPR group names unknown feature", _set(".//MorphologicalPhonologicalRuleFeatureGroup", "features", "mprA zzz"),
     "unknown feature"),
    ("segment without representation", _remove(".//SegmentDefinition[@id='cA']/Representations"),
     "no Representation"),
    ("two values for one feature",
     _add(".//SegmentDefinition[@id='cP']", '<FeatureValue feature="featVoice" symbolValues="vcPlus"/>'),
     "two values"),
    ("two symbols in one value", _set(".//SegmentDefinition[@id='cP']/FeatureValue", "symbolValues", "vcPlus vcMinus"),
     "exactly one symbol"),
    ("odd boundary", _add(".//BoundaryDefinitions",
                          '<BoundaryDefinition id="bx"><Representations><Representation>=</Representation></Representations></BoundaryDefinition>'),
     "not \"+\" or \"#\""),
    ("optional context in a rule",
     _add(".//PhoneticInput/PhoneticSequence", '<OptionalSegmentSequence min="0" max="1"><Segment segment="cA"/></OptionalSegmentSequence>'),
     "optional or iterated"),
    ("word boundary node in a rule", _set(".//BoundaryMarker", "boundary", "bHash"), "word boundary node"),
    ("unknown segment in a rule", _set(".//LeftEnvironment//Segment", "segment", "nope"), "does not name a SegmentDefinition"),
    ("unknown natural class in a rule", _set(".//PhoneticOutput//SimpleContext", "naturalClass", "nope"), "not declared"),
    ("variable not declared", _set(".//AlphaVariable", "variableFeature", "nope"), "not declared by the rule"),
    ("previous word context", _add(".//PhonologicalSubrule", '<PreviousWord id="pw"/>'), "word context"),
    ("rule defined but not listed", _set(".//Stratum", "phonologicalRules", ""), "not listed"),
    ("rule listed but not defined", _set(".//Stratum", "phonologicalRules", "prVoice zzz"), "not a defined"),
    ("rule listed twice", _set(".//Stratum", "phonologicalRules", "prVoice prVoice"), "twice"),
    ("subrule with unknown POS", _set(".//PhonologicalSubrule", "requiredPartsOfSpeech", "zzz"), "not a PartOfSpeech"),
    ("subrule with unknown MPR", _set(".//PhonologicalSubrule", "requiredMPRFeatures", "zzz"), "not declared"),
    ("two variables on one feature",
     _add(".//VariableFeatures", '<VariableFeature id="v2" name="&#946;" phonologicalFeature="featVoice"/>'),
     "two variables"),
    ("affix rule with unknown POS", _set(".//MorphologicalRule[@id='mrPre']", "requiredPartsOfSpeech", "zzz"),
     "not a PartOfSpeech"),
    ("affix rule without subrule", _remove(".//MorphologicalRule[@id='mrSuf']/MorphologicalSubrules/MorphologicalSubrule"),
     "no MorphologicalSubrule"),
    ("affix rule with an empty head structure", _add(".//MorphologicalRule[@id='mrPre']", "<OutputHeadFeatures/>"),
     "no FeatureValue"),
    ("subrule excluded environments",
     _add(".//MorphologicalSubrule[@id='subPre']", "<ExcludedEnvironments/>"), "not importable"),
    ("subrule variable features",
     _add(".//MorphologicalSubrule[@id='subPre']", "<VariableFeatures/>"), "not importable"),
    ("affix process input (two sequences)",
     _add(".//MorphologicalSubrule[@id='subPre']/MorphologicalInput", '<PhoneticSequence id="x2"/>'),
     "affix process"),
    ("circumfix output",
     _add(".//MorphologicalSubrule[@id='subPre']/MorphologicalOutput", "<InsertSegments><PhoneticShape>x</PhoneticShape></InsertSegments>"),
     "circumfix"),
    ("output with no copy of the input is an affix process, which carries no environment",
     _remove(".//MorphologicalSubrule[@id='subPre']//CopyFromInput"), "an affix process"),
    ("inserted shape with inner boundary",
     lambda r: _text_of(r, ".//MorphologicalSubrule[@id='subPre']//PhoneticShape", "t+a+"), "one affix form"),
    ("unknown requiredMPRFeatures on input",
     _set(".//MorphologicalInput[@requiredMPRFeatures]", "requiredMPRFeatures", "zzz"), "unknown feature"),
    ("slot without rules", _set(".//Slot[@optional='true']", "morphologicalRules", ""), "no morphologicalRules"),
    ("slot naming unknown rule", _set(".//Slot[@optional='true']", "morphologicalRules", "zzz"), "unknown MorphologicalRule"),
    ("slot mixing prefix and suffix", _set(".//Slot[@optional='true']", "morphologicalRules", "mrPre mrSuf"),
     "mixes prefix and suffix"),
    ("template without POS", lambda r: rich.mutated(r, ".//AffixTemplate", "requiredPartsOfSpeech", None),
     "requiredPartsOfSpeech must name exactly one"),
    ("template with two POS", _set(".//AffixTemplate", "requiredPartsOfSpeech", "posN posV"),
     "requiredPartsOfSpeech must name exactly one"),
    ("derivational rule unlisted", _set(".//Stratum", "morphologicalRules", ""), "in no template slot"),
    ("derivational rule in linear stratum", _set(".//Stratum", "morphologicalRuleOrder", "linear"),
     "morphologicalRuleOrder"),
    ("derivational rule without input POS",
     lambda r: rich.mutated(r, ".//MorphologicalRule[@id='mrDer']", "requiredPartsOfSpeech", None),
     "no requiredPartsOfSpeech"),
    ("inflectional rule that changes category", _set(".//MorphologicalRule[@id='mrPre']", "outputPartOfSpeech", "posV"),
     "cannot change the category"),
    ("entry with unknown POS", _set(".//LexicalEntry", "partOfSpeech", "zzz"), "not a PartOfSpeech"),
    ("entry with unknown MPR", _set(".//LexicalEntry", "ruleFeatures", "zzz"), "unknown feature"),
    ("entry without allomorphs", _remove(".//Allomorphs"), "no Allomorph"),
    ("entry with an empty head structure", _add(".//LexicalEntry", "<AssignedHeadFeatures/>"), "no FeatureValue"),
    ("allomorph excluded environments", _add(".//Allomorph[@id='aR1']", "<ExcludedEnvironments/>"), "not importable"),
    ("allomorph properties", _add(".//Allomorph[@id='aR1']", "<Properties/>"), "not importable"),
    ("duplicate id", _set(".//LexicalEntry", "id", "mrPre"), "used by both"),
]


def _dup_language(r):
    import copy
    r = copy.deepcopy(r)
    r.append(copy.deepcopy(r.find("Language")))
    return r


def _text_of(r, xpath, text):
    import copy
    r = copy.deepcopy(r)
    r.find(xpath).text = text
    return r



@pytest.mark.parametrize("name,mutate,expect", STRUCTURAL, ids=[s[0] for s in STRUCTURAL])
def test_structural_refusal_names_the_construct(tmp_path, name, mutate, expect):
    msg = refusal_of(tmp_path, mutate(BASE))
    assert expect in msg
    assert msg.startswith("HermitCrabInput")  # a path under the root, then the reason


# Attributes of covered elements, each changed to another value that is valid XML. Either
# the parse refuses or the parsed model changes: nothing is silently dropped. A few are
# listed in NO_EFFECT_OK with the reason the value is legitimately ignored.
ALL_ATTRIBUTES = [
    (".//SymbolicFeature", "isActive", "no"),
    (".//SymbolicFeature", "defaultSymbol", "vcMinus"),
    (".//SegmentDefinition[@id='cB']/FeatureValue", "symbolValues", "vcMinus"),
    (".//FeatureNaturalClass[@id='ncVoiced']/FeatureValue", "symbolValues", "vcMinus"),
    (".//MorphologicalPhonologicalRuleFeatureGroup", "features", "mprA"),
    (".//Stratum", "characterDefinitionTable", "zzz"),
    (".//Stratum", "cyclicity", "cyclic"),
    (".//Stratum", "phonologicalRuleOrder", "simultaneous"),
    (".//Stratum", "morphologicalRuleOrder", "linear"),
    (".//Stratum", "phonologicalRules", ""),
    (".//Stratum", "morphologicalRules", ""),
    (".//PhonologicalRule", "multipleApplicationOrder", "simultaneous"),
    (".//PhonologicalSubrule", "requiredPartsOfSpeech", "posV"),
    (".//PhonologicalSubrule", "requiredMPRFeatures", "mprB"),
    (".//PhonologicalSubrule", "excludedMPRFeatures", "mprA"),
    (".//VariableFeature", "name", "β"),
    (".//VariableFeature", "phonologicalFeature", "zzz"),
    (".//AlphaVariable", "polarity", "minus"),
    (".//AlphaVariable", "variableFeature", "zzz"),
    (".//PhoneticInput//SimpleContext", "naturalClass", "ncVoiced"),
    (".//LeftEnvironment//Segment", "segment", "cP"),
    (".//PhonologicalSubrule//BoundaryMarker", "boundary", "bHash"),
    (".//PhonologicalSubrule//LeftEnvironment/PhoneticTemplate", "initialBoundaryCondition", "false"),
    (".//PhonologicalSubrule//RightEnvironment/PhoneticTemplate", "finalBoundaryCondition", "false"),
    (".//AffixTemplate", "final", "false"),
    (".//AffixTemplate", "requiredPartsOfSpeech", "posV"),
    (".//Slot[@optional='true']", "optional", "false"),
    (".//Slot[@optional='true']", "morphologicalRules", "mrSuf"),
    (".//MorphologicalRule[@id='mrPre']", "blockable", "false"),
    (".//MorphologicalRule[@id='mrPre']", "multipleApplication", "2"),
    (".//MorphologicalRule[@id='mrPre']", "requiredPartsOfSpeech", "posV"),
    (".//MorphologicalRule[@id='mrPre']", "outputPartOfSpeech", "posV"),
    (".//MorphologicalInput[@requiredMPRFeatures]", "requiredMPRFeatures", "mprB"),
    (".//MorphologicalSubrule[@id='subPre']//CopyFromInput", "index", "stemSuf"),
    (".//MorphologicalSubrule[@id='subPre']/MorphologicalInput//SimpleContext", "naturalClass", "ncC"),
    (".//MorphologicalSubrule[@id='subPre']//OptionalSegmentSequence", "min", "0"),
    (".//MorphologicalSubrule[@id='subPre']//OptionalSegmentSequence", "max", "3"),
    (".//MorphologicalSubrule[@id='subPre']//InsertSegments", "characterDefinitionTable", "zzz"),
    (".//LexicalEntry", "partOfSpeech", "posV"),
    (".//LexicalEntry", "ruleFeatures", "mprB"),
    (".//Allomorph[@id='aR1']", "isBound", "true"),
    (".//MorphemeCoOccurrenceRule", "primaryMorpheme", "mrSuf"),
    (".//MorphemeCoOccurrenceRule", "otherMorphemes", "mrPre"),
    (".//MorphemeCoOccurrenceRule", "adjacency", "adjacentToLeft"),
    (".//AllomorphCoOccurrenceRule", "primaryAllomorph", "aR2"),
    (".//AllomorphCoOccurrenceRule", "otherAllomorphs", "subPre"),
    (".//AllomorphCoOccurrenceRule", "adjacency", "anywhere"),
    (".//SegmentNaturalClass/Segment[@segment='cB']", "segment", "cA"),
]


@pytest.mark.parametrize("xpath,attr,value", ALL_ATTRIBUTES)
def test_no_attribute_is_silently_dropped(tmp_path, xpath, attr, value):
    base = parse_grammar(rich.write(tmp_path, BASE, "base.xml"))
    try:
        changed = parse_grammar(rich.write(tmp_path, rich.mutated(BASE, xpath, attr, value)))
    except HermitCrabImportRefusal:
        return
    assert changed != base, "%s@%s=%s changed nothing in the model and was not refused" % (
        xpath, attr, value)
