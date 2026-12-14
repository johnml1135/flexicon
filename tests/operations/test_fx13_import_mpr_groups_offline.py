#
#   test_fx13_import_mpr_groups_offline.py
#
#   Offline tests (no LCM) for the HermitCrab importer's MPR feature groups (fx-13):
#   each group names the FieldWorks object HCLoader derives its features from
#   (HCLoader.cs 181-205), the parse model for each use site, the calls the importer
#   makes (recorded on a fake project), and a named refusal for every group or use that
#   HCLoader could not read back.
#
#   Platform: pure Python
#   Copyright 2026
#

import os
import sys
import types
import xml.etree.ElementTree as ET

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import hc_rich_grammar as rich  # noqa: E402

from flexicon.importers.hermitcrab_parse import (  # noqa: E402
    HermitCrabImportRefusal, parse_grammar)

FEATS = ".//MorphologicalPhonologicalRuleFeatures"


def with_groups(extra_features="", groups=None):
    """The rich grammar with class features clsA clsB (inflClasses, Any), exception features
    mprA mprB, and the type feature typI (lexEntryInflTypes) unless ``groups`` says otherwise."""
    root = rich.tree()
    c = root.find(FEATS)
    for g in c.findall("MorphologicalPhonologicalRuleFeatureGroup"):
        c.remove(g)
    for ident, text in (("clsA", "ClassA"), ("clsB", "ClassB"), ("typI", "Irregular")):
        el = ET.SubElement(c, "MorphologicalPhonologicalRuleFeature", {"id": ident})
        el.text = text
    for name, match, feats in groups or (
            ("inflClasses", "any", "clsA clsB"), ("exceptionFeatures", "all", "mprA mprB"),
            ("lexEntryInflTypes", "all", "typI")):
        g = ET.SubElement(c, "MorphologicalPhonologicalRuleFeatureGroup",
                          {"matchType": match, "features": feats})
        ET.SubElement(g, "Name").text = name
    return root


def parse(tmp_path, root):
    return parse_grammar(rich.write(tmp_path, root))


def refusal(tmp_path, root):
    with pytest.raises(HermitCrabImportRefusal) as e:
        parse(tmp_path, root)
    return str(e.value)


def _set(root, xpath, **attrs):
    for k, v in attrs.items():
        root.find(xpath).set(k, v)
    return root


ENTRY = ".//LexicalEntry[@id='eRoot']"
SUF_IN = ".//MorphologicalSubrule[@id='subSuf']/MorphologicalInput"
PRE_IN = ".//MorphologicalSubrule[@id='subPre']/MorphologicalInput"
DER_IN = ".//MorphologicalSubrule[@id='subDer']/MorphologicalInput"
DER_OUT = ".//MorphologicalSubrule[@id='subDer']/MorphologicalOutput"
PHON = ".//PhonologicalSubrule"


# ------------------------------------------------------------------ groups

def test_each_group_gives_its_features_a_kind(tmp_path):
    m = parse(tmp_path, with_groups())
    assert m.mpr_kind == {"mprA": "exception", "mprB": "exception", "clsA": "class",
                          "clsB": "class", "typI": "infltype"}


def test_the_matchtype_default_is_any(tmp_path):
    root = with_groups()
    del root.find(".//MorphologicalPhonologicalRuleFeatureGroup").attrib["matchType"]
    assert parse(tmp_path, root).mpr_kind["clsA"] == "class"       # the DTD default
    root = with_groups(groups=(("exceptionFeatures", "any", "mprA mprB clsA clsB typI"),))
    assert "builds it as ALL" in refusal(tmp_path, root)


@pytest.mark.parametrize("groups,expect", [
    ((("inflClasses", "all", "clsA clsB"), ("exceptionFeatures", "all", "mprA mprB"),
      ("lexEntryInflTypes", "all", "typI")), "builds it as ANY"),
    ((("inflClasses", "any", "clsA clsB"), ("exceptionFeatures", "any", "mprA mprB"),
      ("lexEntryInflTypes", "all", "typI")), "builds it as ALL"),
    ((("inflClasses", "any", "clsA clsB"), ("exceptionFeatures", "all", "mprA mprB"),
      ("lexEntryInflTypes", "any", "typI")), "builds it as ALL"),
    ((("inflClasses", "any", "clsA clsB"), ("exceptionFeatures", "all", "mprA mprB"),
      ("lexEntryInflTypes", "all", "typI"), ("lexEntryInflTypes", "all", "typI")), "appears twice"),
    ((("inflClasses", "any", "clsA clsB"), ("exceptionFeatures_ns", "all", "mprA mprB"),
      ("lexEntryInflTypes", "all", "typI")), "is not importable"),
    ((("inflClasses", "any", "clsA clsB"), ("exceptionFeatures", "all", "mprA mprB")),
     'MPR feature "typI" is in no group'),
    ((("inflClasses", "any", "clsA clsB mprA"), ("exceptionFeatures", "all", "mprA mprB"),
      ("lexEntryInflTypes", "all", "typI")), "already in group"),
])
def test_a_group_hcloader_does_not_build_is_refused_by_name(tmp_path, groups, expect):
    assert expect in refusal(tmp_path, with_groups(groups=groups))


# ------------------------------------------------------------------ entries

def test_an_entry_class_is_the_stem_msa_class_and_the_pos_owns_it(tmp_path):
    root = _set(with_groups(), ENTRY, ruleFeatures="mprA clsB")
    m = parse(tmp_path, root)
    e = m.entries[0]
    assert (e.mpr_ids, e.infl_class) == (["mprA"], "clsB")
    assert m.class_pos == {"clsA": "posN", "clsB": "posN"}      # clsA: no owner seen, first POS (n)
    # a class no entry carries goes to the first part of speech; one entry's wins
    root = _set(with_groups(), ".//PartOfSpeech[@id='posV']", id="posV")
    assert parse(tmp_path, with_groups()).class_pos["clsA"] == "posN"


def test_two_classes_on_one_entry_are_refused(tmp_path):
    msg = refusal(tmp_path, _set(with_groups(), ENTRY, ruleFeatures="clsA clsB"))
    assert "2 inflection classes" in msg and "InflectionClassRA" in msg


def test_a_class_on_entries_of_two_parts_of_speech_is_refused(tmp_path):
    root = _set(with_groups(), ENTRY, ruleFeatures="clsA")
    lex = root.find(".//LexicalEntries")
    other = ET.fromstring(
        '<LexicalEntry id="eV" partOfSpeech="posV" ruleFeatures="clsA"><Allomorphs>'
        '<Allomorph id="aV"><PhoneticShape>pa</PhoneticShape></Allomorph></Allomorphs></LexicalEntry>')
    lex.append(other)
    assert "belongs to one part of speech" in refusal(tmp_path, root)


def _rename_class_b(root, text):
    root.find(".//MorphologicalPhonologicalRuleFeature[@id='clsB']").text = text
    return root


def test_two_classes_with_one_name_on_one_pos_are_refused_by_name(tmp_path):
    """InflectionClassCreate rejects a sibling of the same name, case-folded, with a raw
    FP_ParameterError mid-import; the parse must refuse it by name first (review P2-1)."""
    # both unused: both default to the first part of speech
    msg = refusal(tmp_path, _rename_class_b(with_groups(), "classa"))
    assert "same name" in msg and "ClassA" in msg and "classa" in msg
    # both carried by entries of one part of speech
    root = _rename_class_b(_set(with_groups(), ENTRY, ruleFeatures="clsA"), "CLASSA")
    root.find(".//LexicalEntries").append(ET.fromstring(
        '<LexicalEntry id="eN2" partOfSpeech="posN" ruleFeatures="clsB"><Allomorphs>'
        '<Allomorph id="aN2"><PhoneticShape>pa</PhoneticShape></Allomorph></Allomorphs></LexicalEntry>'))
    assert "same name" in refusal(tmp_path, root)


def test_classes_of_one_name_on_two_parts_of_speech_import(tmp_path):
    root = _rename_class_b(_set(with_groups(), ENTRY, ruleFeatures="clsA"), "classa")
    root.find(".//LexicalEntries").append(ET.fromstring(
        '<LexicalEntry id="eV" partOfSpeech="posV" ruleFeatures="clsB"><Allomorphs>'
        '<Allomorph id="aV"><PhoneticShape>pa</PhoneticShape></Allomorph></Allomorphs></LexicalEntry>'))
    assert parse(tmp_path, root).class_pos == {"clsA": "posN", "clsB": "posV"}


def test_a_variant_type_on_an_entry_is_refused_with_the_hcloader_reason(tmp_path):
    msg = refusal(tmp_path, _set(with_groups(), ENTRY, ruleFeatures="typI"))
    assert "an inflectional variant type" in msg and "782-795" in msg


# ------------------------------------------------------------------ rules

def test_an_inflectional_affix_takes_its_classes_per_allomorph(tmp_path):
    root = _set(with_groups(), SUF_IN, requiredMPRFeatures="mprA clsA clsB")
    m = parse(tmp_path, root)
    (sub,) = m.morph_rules["mrSuf"].subrules
    assert (sub.required_mpr, sub.required_classes) == (["mprA"], ["clsA", "clsB"])


def test_a_derivational_affix_takes_one_from_class_and_its_output_features(tmp_path):
    root = _set(with_groups(), DER_IN, requiredMPRFeatures="mprA clsA")
    _set(root, DER_OUT, MPRFeatures="mprB clsB")
    m = parse(tmp_path, root)
    (sub,) = m.morph_rules["mrDer"].subrules
    assert (sub.required_mpr, sub.required_classes, sub.out_mpr) == (["mprA"], ["clsA"], ["mprB", "clsB"])


def test_a_derivational_affix_with_two_from_classes_is_refused(tmp_path):
    msg = refusal(tmp_path, _set(with_groups(), DER_IN, requiredMPRFeatures="clsA clsB"))
    assert "2 inflection classes" in msg and "FromInflectionClassRA" in msg


def test_two_output_classes_on_a_derivational_affix_are_refused(tmp_path):
    msg = refusal(tmp_path, _set(with_groups(), DER_OUT, MPRFeatures="clsA clsB"))
    assert "2 inflection classes" in msg and "ToInflectionClassRA" in msg


def test_an_inflectional_affix_with_output_features_is_refused(tmp_path):
    root = _set(with_groups(), ".//MorphologicalSubrule[@id='subSuf']/MorphologicalOutput", MPRFeatures="mprB")
    assert "inflectional rule" in refusal(tmp_path, root)


@pytest.mark.parametrize("where,kind_id", [(SUF_IN, "typI"), (PRE_IN, "typI"), (DER_IN, "typI")])
def test_a_variant_type_required_by_an_affix_is_refused(tmp_path, where, kind_id):
    msg = refusal(tmp_path, _set(with_groups(), where, requiredMPRFeatures=kind_id))
    assert "an inflectional variant type" in msg and "1751-1832" in msg


@pytest.mark.parametrize("feature", ["mprA", "clsA", "typI"])
def test_excluded_features_on_an_affix_are_refused_whatever_the_kind(tmp_path, feature):
    msg = refusal(tmp_path, _set(with_groups(), SUF_IN, excludedMPRFeatures=feature))
    assert "excludedMPRFeatures" in msg


# ------------------------------------------------------------------ phonological and compound rules

def test_a_phonological_rule_takes_classes_and_exception_features(tmp_path):
    root = _set(with_groups(), PHON, requiredMPRFeatures="clsA mprA", excludedMPRFeatures="clsB")
    sub = parse(tmp_path, root).phon_rules[0].subrules[0]
    assert (sub.required_mpr, sub.excluded_mpr) == (["clsA", "mprA"], ["clsB"])


@pytest.mark.parametrize("attr", ["requiredMPRFeatures", "excludedMPRFeatures"])
def test_a_variant_type_in_a_phonological_rule_is_dropped_by_hcloader_so_refused(tmp_path, attr):
    msg = refusal(tmp_path, _set(with_groups(), PHON, **{attr: "typI"}))
    assert "2659-2670" in msg


import hc_compound_grammar as cg  # noqa: E402


def _compound(out_mpr=None, **restr):
    root = cg.with_compounds()
    c = root.find(FEATS)
    for g in c.findall("MorphologicalPhonologicalRuleFeatureGroup"):
        c.remove(g)
    for ident, text in (("clsA", "ClassA"), ("typI", "Irregular")):
        ET.SubElement(c, "MorphologicalPhonologicalRuleFeature", {"id": ident}).text = text
    for name, match, feats in (("inflClasses", "any", "clsA"), ("exceptionFeatures", "all", "mprA mprB"),
                               ("lexEntryInflTypes", "all", "typI")):
        g = ET.SubElement(c, "MorphologicalPhonologicalRuleFeatureGroup", {"matchType": match, "features": feats})
        ET.SubElement(g, "Name").text = name
    if out_mpr:
        root.find(".//CompoundingRule[@id='crLast']//MorphologicalOutput").set("MPRFeatures", out_mpr)
    for k, v in restr.items():
        root.find(".//CompoundingRule[@id='crLast']").set(k, v)
    return root


def test_a_compound_output_class_is_the_output_msa_class(tmp_path):
    c = {r.id: r for r in parse(tmp_path, _compound("clsA")).compound_rules}["crLast"]
    assert c.out_class == "clsA" and c.result_pos == "posV"


def test_a_compound_without_an_output_class_has_none(tmp_path):
    assert all(r.out_class is None for r in parse(tmp_path, _compound()).compound_rules)


@pytest.mark.parametrize("value,expect", [("mprA", "never an exception feature"),
                                          ("typI", "variant type"),
                                          ("clsA mprA", "never an exception feature")])
def test_a_compound_output_that_is_not_one_class_is_refused(tmp_path, value, expect):
    assert expect in refusal(tmp_path, _compound(value))


def test_a_compound_member_restriction_must_be_an_exception_feature(tmp_path):
    msg = refusal(tmp_path, _compound(headProdRestrictionsMprFeatures="clsA"))
    assert "never inflection classes" in msg
    assert "variant type" in refusal(tmp_path, _compound(nonHeadProdRestrictionsMprFeatures="typI"))


def test_the_importer_writes_the_compound_output_class(tmp_path):
    from flexicon.importers.hermitcrab import _Importer
    m = parse(tmp_path, _compound("clsA"))
    calls = []

    class Rec:
        def __getattr__(self, name):
            def call(*a, **kw):
                calls.append((name, a, kw))
                return types.SimpleNamespace(Guid="g%d" % len(calls))
            return call

    imp = _Importer(types.SimpleNamespace(MorphRules=Rec(), ParserParameters=Rec()), m)
    imp.pos = {i: types.SimpleNamespace(Guid="pos-" + i) for i, _ in m.pos}
    imp.mpr = {i: types.SimpleNamespace(Guid="mpr-" + i) for i, _ in m.mpr}
    imp.build_compound_rules()
    (c,) = [c for c in calls if c[0] == "SetCompoundMsa"]
    assert c[1][1] == "result" and c[2]["inflection_class"].Guid == "mpr-clsA"


def test_the_importer_authors_each_kind_as_its_fieldworks_object(tmp_path):
    from flexicon.importers.hermitcrab import _Importer
    m = parse(tmp_path, _set(with_groups(), ENTRY, ruleFeatures="mprA clsB"))
    calls = []

    class Rec:
        def __init__(self, prefix):
            self.prefix = prefix

        def __getattr__(self, name):
            def call(*a, **kw):
                calls.append((self.prefix + name, a, kw))
                if name == "GetAllTypes":
                    return [types.SimpleNamespace(ClassName="LexEntryInflType", n=n) for n in
                            ("Irregular Inflectional Variant", "Past Variant", "Plural Variant")]
                if name == "GetTypeName":
                    return a[0].n
                return types.SimpleNamespace(Guid="g%d" % len(calls), name=a[0] if a else name)
            return call

    p = types.SimpleNamespace(POS=Rec("POS."), PhonFeatures=Rec("PF."),
                              InflectionFeatures=Rec("IF."), Variants=Rec("V."))
    imp = _Importer(p, m)
    imp.build_pos_and_features()
    names = [c[0] for c in calls]
    assert names.count("IF.ExceptionFeatureCreate") == 2
    cls = [c for c in calls if c[0] == "IF.InflectionClassCreate"]
    assert [c[1][0] for c in cls] == ["ClassA", "ClassB"]
    assert all(c[2]["pos"].name == "n" for c in cls)           # owned by the first part of speech
    # the group has one type, "Irregular": the three defaults are deleted, the type created
    assert names.count("V.DeleteType") == 3 and names.count("V.CreateInflType") == 1


def test_a_grammar_without_the_type_group_keeps_the_default_variant_types(tmp_path):
    from flexicon.importers.hermitcrab import _Importer
    m = parse(tmp_path, rich.tree())
    calls = []
    p = types.SimpleNamespace(
        POS=types.SimpleNamespace(Create=lambda *a: types.SimpleNamespace(Guid="p")),
        PhonFeatures=types.SimpleNamespace(
            Create=lambda *a: types.SimpleNamespace(Guid="f"),
            CreateValue=lambda *a: types.SimpleNamespace(Guid="v")),
        InflectionFeatures=types.SimpleNamespace(ExceptionFeatureCreate=lambda t: types.SimpleNamespace(Guid="e")),
        Variants=types.SimpleNamespace(DeleteType=lambda t: calls.append("del"),
                                       CreateInflType=lambda n: calls.append("create")))
    _Importer(p, m).build_pos_and_features()
    assert calls == []
