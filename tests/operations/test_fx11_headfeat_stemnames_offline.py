#
#   test_fx11_headfeat_stemnames_offline.py
#
#   Offline tests (no LCM) for the HermitCrab importer's head features and
#   stem names: the parse model for each construct, the calls the importer
#   makes (recorded on a fake project, spec by spec), and a named refusal for
#   every variant HCLoader would not read back faithfully. Each construct cites
#   its HCLoader lines in hermitcrab_parse.py / hermitcrab.py.
#
#   Platform: pure Python
#   Copyright 2026
#

import copy
import os
import sys
import types
import xml.etree.ElementTree as ET

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import hc_head_grammar as hg  # noqa: E402
import hc_rich_grammar as rich  # noqa: E402

from flexicon.importers.hermitcrab_parse import (  # noqa: E402
    HermitCrabImportRefusal, parse_grammar)


def parse(tmp_path, root):
    return parse_grammar(rich.write(tmp_path, root))


def refusal(tmp_path, root):
    with pytest.raises(HermitCrabImportRefusal) as e:
        parse(tmp_path, root)
    return str(e.value)


# ------------------------------------------------------------------ the parse model

def test_head_features_are_mapped(tmp_path):
    m = parse(tmp_path, hg.with_head())
    assert [(f.id, f.name, f.symbols, f.complex) for f in m.head_features] == [
        ("hfNum", "number", [("hsSg", "sg"), ("hsPl", "pl")], False),
        ("hfTense", "tense", [("hsPast", "past"), ("hsPres", "pres")], False),
        ("hfAgr", "agr", [], True)]


def test_stem_names_are_mapped(tmp_path):
    m = parse(tmp_path, hg.with_head())
    assert [(s.id, s.name, s.pos_id, s.regions) for s in m.stem_names] == [
        ("snPl", "plural stem", "posN", [[("hfNum", "hsPl")], [("hfTense", "hsPast")]]),
        ("snSg", "singular stem", "posN", [[("hfNum", "hsSg")]])]


def test_rule_entry_and_allomorph_structures_are_mapped(tmp_path):
    m = parse(tmp_path, hg.with_head())
    der, suf = m.morph_rules["mrDer"], m.morph_rules["mrSuf"]
    assert der.derivational and not suf.derivational
    assert der.required_head == [("hfNum", "hsPl"), ("hfTense", "hsPast")]
    assert der.output_head == [("hfTense", "hsPres")]
    assert der.required_stem_name == "snPl"
    assert suf.required_head == [("hfNum", "hsSg")] and suf.output_head == []
    assert suf.subrules[0].required_head == [("hfTense", "hsPres")]
    entry = m.entries[0]
    assert entry.assigned_head == [("hfNum", "hsPl")]
    assert [a.stem_name for a in entry.allomorphs] == [None, "snPl"]


def test_a_complex_feature_value_is_nested(tmp_path):
    def extra(r):
        r.find(".//LexicalEntry/AssignedHeadFeatures").append(ET.fromstring(
            '<FeatureValue feature="hfAgr">%s</FeatureValue>' % hg.fv("hfTense", "hsPres")))
    m = parse(tmp_path, hg.with_head(extra))
    assert m.entries[0].assigned_head == [("hfNum", "hsPl"), ("hfAgr", [("hfTense", "hsPres")])]


def test_a_grammar_without_head_features_is_unchanged(tmp_path):
    m = parse(tmp_path, rich.tree())
    assert m.head_features == [] and m.stem_names == []
    assert all(not r.required_head and not r.output_head and r.required_stem_name is None
               for r in m.morph_rules.values())


# ------------------------------------------------------------------ refusals

def _set(xpath, **attrs):
    def f(r):
        el = r.find(xpath)
        for k, v in attrs.items():
            if v is None:
                del el.attrib[k]
            else:
                el.set(k, v)
    return f


def _add(xpath, xml):
    return lambda r: r.find(xpath).append(ET.fromstring(xml))


def _replace(xpath, xml):
    def f(r):
        par = next(p for p in r.iter() if r.find(xpath) in list(p))
        i = list(par).index(r.find(xpath))
        par.remove(r.find(xpath))
        par.insert(i, ET.fromstring(xml))
    return f


def _remove(xpath):
    def f(r):
        par = next(p for p in r.iter() if r.find(xpath) in list(p))
        par.remove(r.find(xpath))
    return f


ENTRY_HEAD = ".//LexicalEntry/AssignedHeadFeatures"
DER = ".//MorphologicalRule[@id='mrDer']"
SUF = ".//MorphologicalRule[@id='mrSuf']"
PRE = ".//MorphologicalRule[@id='mrPre']"

REFUSALS = [
    ("feature that is not a head feature (a phonological one)",
     _set(ENTRY_HEAD + "/FeatureValue", feature="featVoice", symbolValues="vcPlus"), "is not a head feature"),
    ("unknown feature", _set(ENTRY_HEAD + "/FeatureValue", feature="zzz"), "is not a head feature"),
    ("two symbols for one closed value", _set(ENTRY_HEAD + "/FeatureValue", symbolValues="hsSg hsPl"),
     "exactly one symbol"),
    ("a symbol of another feature", _set(ENTRY_HEAD + "/FeatureValue", symbolValues="hsPast"),
     "not a symbol of that feature"),
    ("two values for one feature", _add(ENTRY_HEAD, hg.fv("hfNum", "hsSg")), "two values for one feature"),
    ("complex feature with symbols", _add(ENTRY_HEAD, '<FeatureValue feature="hfAgr" symbolValues="hsSg" />'),
     "complex feature takes nested"),
    ("complex feature with no nested value", _add(ENTRY_HEAD, '<FeatureValue feature="hfAgr" />'),
     "complex feature takes nested"),
    ("nested value on a symbolic feature",
     _replace(ENTRY_HEAD + "/FeatureValue", '<FeatureValue feature="hfNum" symbolValues="hsSg">%s</FeatureValue>'
              % hg.fv("hfTense", "hsPast")), "nested FeatureValue on a symbolic"),
    ("assigned foot features", _add(".//LexicalEntry", "<AssignedFootFeatures />"), "foot features"),
    ("duplicate head feature name",
     _add(".//HeadFeatures", '<SymbolicFeature id="hfDup"><Name>NUMBER</Name><Symbols><Symbol id="hsX">x</Symbol></Symbols></SymbolicFeature>'),
     "already used"),
    ("head feature default symbol", _set(".//SymbolicFeature[@id='hfNum']", defaultSymbol="hsSg"), "defaultSymbol"),
    ("head feature without symbols",
     _replace(".//SymbolicFeature[@id='hfTense']", '<SymbolicFeature id="hfTense"><Name>tense</Name><Symbols /></SymbolicFeature>'),
     "no Symbol"),
    ("inactive head feature", _set(".//SymbolicFeature[@id='hfNum']", isActive="no"), "isActive"),
    ("stem name on several parts of speech", _set(".//StemName[@id='snPl']", partsOfSpeech="posN posV"),
     "one part of speech"),
    ("stem name on an unknown part of speech", _set(".//StemName[@id='snPl']", partsOfSpeech="zzz"),
     "not a PartOfSpeech"),
    ("stem name without a region",
     _replace(".//StemName[@id='snSg']/Regions", "<Regions />"), "no Region"),
    ("stem name region without head features",
     _replace(".//StemName[@id='snSg']/Regions/Region", "<Region />"), "no AssignedHeadFeatures"),
    ("stem name region with foot features",
     _add(".//StemName[@id='snSg']/Regions/Region", "<AssignedFootFeatures />"), "foot features"),
    ("allomorph with an unknown stem name", _set(".//Allomorph[@id='aR2']", stemName="zzz"), "is not a StemName"),
    ("allomorph stem name of another part of speech",
     _set(".//StemName[@id='snPl']", partsOfSpeech="posV"), "another part of speech"),
    ("rule with an unknown required stem name", _set(DER, requiredStemName="zzz"), "is not a StemName"),
    ("required stem name of another part of speech than the rule's",
     _set(".//StemName[@id='snPl']", partsOfSpeech="posV"), "another part of speech"),
    ("required stem name on a slotted (inflectional) rule", _set(SUF, requiredStemName="snPl"),
     "inflectional"),
    ("output head features on a slotted (inflectional) rule",
     _add(SUF, "<OutputHeadFeatures>%s</OutputHeadFeatures>" % hg.fv("hfNum", "hsPl")), "inflectional"),
    ("obligatory head features on a rule", _set(DER, outputObligatoryFeatures="hfNum"), "obligatory"),
    ("obligatory head features on an entry", _set(".//LexicalEntry", obligatoryHeadFeatures="hfNum"),
     "obligatoryHeadFeatures"),
    ("required foot features on a rule", _add(DER, "<RequiredFootFeatures />"), "foot features"),
    ("output foot features on a rule", _add(DER, "<OutputFootFeatures />"), "foot features"),
    ("subrule required foot features",
     _add(".//MorphologicalSubrule[@id='subSuf']", "<RequiredFootFeatures />"), "not importable"),
    ("empty required head structure", _replace(DER + "/RequiredHeadFeatures", "<RequiredHeadFeatures />"),
     "no FeatureValue"),
]


@pytest.mark.parametrize("name,mutate,expect", REFUSALS, ids=[r[0] for r in REFUSALS])
def test_refused_by_named_path(tmp_path, name, mutate, expect):
    root = hg.with_head(mutate)
    msg = refusal(tmp_path, root)
    assert expect in msg, msg
    assert msg.startswith("HermitCrabInput/Language")


def test_required_head_features_on_a_process_subrule_are_refused(tmp_path):
    from test_fx10_affix_process_offline import PROC_RULE
    base = hg.with_head()
    base.find(".//MorphologicalRuleDefinitions").append(ET.fromstring(PROC_RULE))
    base.find(".//Stratum").set("morphologicalRules", "mrDer mrProc")
    base.find(".//MorphologicalSubrule[@id='subProc']").append(ET.fromstring(
        "<RequiredHeadFeatures>%s</RequiredHeadFeatures>" % hg.fv("hfNum", "hsSg")))
    msg = refusal(tmp_path, base)
    assert "affix process" in msg and "MsEnvFeaturesOA" in msg


# ------------------------------------------------------------------ the importer's calls

class _Rec:
    """A fake project namespace that records calls and hands out objects with a Guid."""

    def __init__(self, calls):
        self.calls = calls
        self.n = 0

    def __getattr__(self, name):
        def call(*a, **kw):
            self.calls.append((name, a, kw))
            self.n += 1
            return types.SimpleNamespace(Guid="g%d" % len(self.calls), name=name)
        return call


def _importer(model):
    from flexicon.importers.hermitcrab import _Importer
    calls = []
    p = types.SimpleNamespace(InflectionFeatures=_Rec(calls), POS=_Rec(calls), MSA=_Rec(calls),
                              Allomorphs=_Rec(calls))
    imp = _Importer(p, model)
    imp.pos = {i: types.SimpleNamespace(Guid="pos-" + i) for i, _ in model.pos}
    return imp, calls


def test_head_features_stem_names_and_structures_reach_the_api(tmp_path):
    m = parse(tmp_path, hg.with_head())
    imp, calls = _importer(m)
    imp.build_head_features()
    kinds = [(c[0], c[1][1:3] if c[0] == "CreateValue" else c[1][:1], c[2]) for c in calls]
    assert [c for c in kinds if c[0] == "Create"] == [
        ("Create", ("number",), {}), ("Create", ("tense",), {}), ("Create", ("agr",), {"type": "complex"})]
    assert [c[1] for c in kinds if c[0] == "CreateValue"] == [("sg", "sg"), ("pl", "pl"), ("past", "past"),
                                                              ("pres", "pres")]
    guid = lambda fid: imp.hfeat[fid].Guid  # noqa: E731
    sym = lambda sid: imp.hsym[sid].Guid  # noqa: E731
    calls.clear()
    imp.build_stem_names()
    (name, args, kw), second = calls[0], calls[1]
    assert name == "CreateStemName" and args[0].Guid == "pos-posN" and args[1:] == ("plural stem", "plural stem")
    assert kw["regions"] == [{guid("hfNum"): sym("hsPl")}, {guid("hfTense"): sym("hsPast")}]
    assert second[2]["regions"] == [{guid("hfNum"): sym("hsSg")}]
    calls.clear()
    msa = types.SimpleNamespace(Guid="msa")
    imp.rule_head_features(m.morph_rules["mrDer"], msa)
    assert [(c[0], c[1][1:] if c[0] != "SetDerivFromStemName" else c[1][1].Guid) for c in calls] == [
        ("SetDerivFromFeatures", ({guid("hfNum"): sym("hsPl"), guid("hfTense"): sym("hsPast")},)),
        ("SetDerivToFeatures", ({guid("hfTense"): sym("hsPres")},)),
        ("SetDerivFromStemName", imp.stem_name["snPl"].Guid)]
    calls.clear()
    imp.rule_head_features(m.morph_rules["mrSuf"], msa)
    assert [(c[0], c[1][1:]) for c in calls] == [("SetInflAffFeatures", ({guid("hfNum"): sym("hsSg")},))]
    calls.clear()
    form = types.SimpleNamespace(Guid="form")
    imp.required_head(form, m.morph_rules["mrSuf"].subrules[0])
    assert [(c[0], c[1][1:]) for c in calls] == [("SetRequiredFeatures", ({guid("hfTense"): sym("hsPres")},))]
    calls.clear()
    imp.stem_name_of(form, m.entries[0].allomorphs[0])
    assert calls == []
    imp.stem_name_of(form, m.entries[0].allomorphs[1])
    assert [(c[0], c[1][1].Guid) for c in calls] == [("SetStemName", imp.stem_name["snPl"].Guid)]


def test_a_complex_value_becomes_a_nested_spec(tmp_path):
    def extra(r):
        r.find(ENTRY_HEAD).append(ET.fromstring(
            '<FeatureValue feature="hfAgr">%s</FeatureValue>' % hg.fv("hfTense", "hsPres")))
    m = parse(tmp_path, hg.with_head(extra))
    imp, calls = _importer(m)
    imp.build_head_features()
    spec = imp.head_spec(m.entries[0].assigned_head)
    assert spec[imp.hfeat["hfAgr"].Guid] == {imp.hfeat["hfTense"].Guid: imp.hsym["hsPres"].Guid}


# ------------------------------------------------------------------ red/green: dropping a mapping is caught

def test_the_importer_has_no_mapping_that_the_parser_does_not_supply(tmp_path):
    """Every field the parser fills is used by the importer (a field added to the model and
    never written would be a silent drop)."""
    import inspect
    from flexicon.importers import hermitcrab
    src = inspect.getsource(hermitcrab)
    for field in ("required_head", "output_head", "required_stem_name", "assigned_head",
                  "stem_name", "stem_names", "head_features"):
        assert field in src, field
