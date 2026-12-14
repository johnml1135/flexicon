#
#   test_fx11_hcxml_head_slice_diff.py
#
#   Offline calibration of the head-feature / stem-name slice of
#   tools/hcxml_slice_diff.py: a projection that says what the grammar says,
#   owner by owner, compares equal, and a projection that moves a feature
#   structure or a stem name to the wrong owner, swaps two owners' structures,
#   or changes a feature, symbol, region or reference is reported. Every
#   mutation below must produce a diff.
#
#   Platform: pure Python
#   Copyright 2026
#

import copy
import os
import sys
import unicodedata
import xml.etree.ElementTree as ET

import pytest

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import hc_head_grammar as hg  # noqa: E402
import hc_rich_grammar as rich  # noqa: E402
import hcxml_slice_diff as sd  # noqa: E402

SECOND_ENTRY = """<LexicalEntry id="eOther" partOfSpeech="posN">
  <Allomorphs><Allomorph id="aO1"><PhoneticShape>tab</PhoneticShape></Allomorph></Allomorphs>
  <AssignedHeadFeatures>%s</AssignedHeadFeatures>
  <MorphemeId>OTHER</MorphemeId><Gloss>other</Gloss>
</LexicalEntry>""" % hg.fv("hfNum", "hsSg")


def grammar():
    def extra(r):
        r.find(".//LexicalEntries").append(ET.fromstring(SECOND_ENTRY))
    return hg.with_head(extra)


def as_projection(g):
    """What HCLoader would write for the same project: the same content, its own "Any"
    class, a Gloss on every rule and entry (the importer authors one from the MorphemeId
    or id) and "+" on affix shapes."""
    p = copy.deepcopy(g)
    ncs = p.find(".//NaturalClasses")
    own = ET.Element("FeatureNaturalClass", {"id": "hcAny"})
    ET.SubElement(own, "Name").text = "Any"
    ncs.insert(0, own)
    for el in list(p.iter("MorphologicalRule")) + list(p.iter("LexicalEntry")):
        if el.find("Gloss") is None:
            ET.SubElement(el, "Gloss").text = el.findtext("MorphemeId") or el.get("id")
    return rich.add_default_infl_types(p)


def files(tmp_path, mutate=None):
    g = grammar()
    p = as_projection(g)
    if mutate:
        mutate(p)
    return rich.write(tmp_path, g, "g.xml"), rich.write(tmp_path, p, "p.xml")


def test_equal_when_the_projection_says_what_the_grammar_says(tmp_path):
    g, p = files(tmp_path)
    assert sd.count_head(g) >= 15
    assert sd.diff_head(g, p) == []
    assert sd.diff_all(g, p) == []


def parent_of(root, el):
    return next(x for x in root.iter() if el in list(x))


def move(root, tag, src, dst):
    """Move the ``tag`` child of ``src`` to ``dst`` (the wrong owner)."""
    s, d = root.find(src), root.find(dst)
    el = s.find(tag)
    s.remove(el)
    d.append(el)


def drop(root, xpath):
    parent_of(root, root.find(xpath)).remove(root.find(xpath))


DER = ".//MorphologicalRule[@id='mrDer']"
SUF = ".//MorphologicalRule[@id='mrSuf']"
PRE = ".//MorphologicalRule[@id='mrPre']"
E1 = ".//LexicalEntry[@id='eRoot']"
E2 = ".//LexicalEntry[@id='eOther']"


def swap_entry_structures(p):
    a, b = p.find(E1 + "/AssignedHeadFeatures"), p.find(E2 + "/AssignedHeadFeatures")
    ca, cb = copy.deepcopy(list(a)), copy.deepcopy(list(b))
    for c in list(a):
        a.remove(c)
    for c in list(b):
        b.remove(c)
    a.extend(cb)
    b.extend(ca)


MUTATIONS = {
    # -- the right structure on the wrong owner
    "required structure moved to another rule": lambda p: move(p, "RequiredHeadFeatures", DER, PRE),
    "output structure moved to another rule": lambda p: move(p, "OutputHeadFeatures", DER, SUF),
    "entry structure moved to another entry": lambda p: (
        drop(p, E2 + "/AssignedHeadFeatures"), move(p, "AssignedHeadFeatures", E1, E2)),
    "two entries' structures swapped": swap_entry_structures,
    "subrule structure moved to another rule's subrule": lambda p: move(
        p, "RequiredHeadFeatures", SUF + "//MorphologicalSubrule", PRE + "//MorphologicalSubrule"),
    "stem name on the wrong allomorph": lambda p: p.find(".//Allomorph[@id='aR1']").set("stemName", "snPl") or
    p.find(".//Allomorph[@id='aR2']").attrib.pop("stemName"),
    "stem name on another entry's allomorph": lambda p: (
        p.find(".//Allomorph[@id='aR2']").attrib.pop("stemName"),
        p.find(".//Allomorph[@id='aO1']").set("stemName", "snPl")),
    "required stem name moved to another rule": lambda p: (
        p.find(DER).attrib.pop("requiredStemName"), p.find(PRE).set("requiredStemName", "snPl")),
    # -- the right owner with the wrong content
    "a rule's required value changed": lambda p: p.find(DER + "/RequiredHeadFeatures/FeatureValue").set("symbolValues", "hsSg"),
    "a rule's output value changed": lambda p: p.find(DER + "/OutputHeadFeatures/FeatureValue").set("symbolValues", "hsPast"),
    "a rule's output dropped": lambda p: drop(p, DER + "/OutputHeadFeatures"),
    "an inflectional rule gained a structure": lambda p: p.find(PRE).append(ET.fromstring(
        "<RequiredHeadFeatures>%s</RequiredHeadFeatures>" % hg.fv("hfNum", "hsSg"))),
    "an entry's value changed": lambda p: p.find(E1 + "/AssignedHeadFeatures/FeatureValue").set("symbolValues", "hsSg"),
    "an entry's structure dropped": lambda p: drop(p, E1 + "/AssignedHeadFeatures"),
    "an allomorph's stem name dropped": lambda p: p.find(".//Allomorph[@id='aR2']").attrib.pop("stemName"),
    "an allomorph's stem name changed": lambda p: p.find(".//Allomorph[@id='aR2']").set("stemName", "snSg"),
    "a rule's required stem name changed": lambda p: p.find(DER).set("requiredStemName", "snSg"),
    "a rule's required stem name dropped": lambda p: p.find(DER).attrib.pop("requiredStemName"),
    "a subrule's required value changed": lambda p: p.find(
        SUF + "//MorphologicalSubrule/RequiredHeadFeatures/FeatureValue").set("symbolValues", "hsPast"),
    # -- stem name definitions and the feature system
    "stem name region value changed": lambda p: p.find(
        ".//StemName[@id='snPl']/Regions/Region/AssignedHeadFeatures/FeatureValue").set("symbolValues", "hsSg"),
    "stem name region dropped": lambda p: drop(p, ".//StemName[@id='snPl']/Regions/Region"),
    "stem name region added": lambda p: p.find(".//StemName[@id='snSg']/Regions").append(ET.fromstring(
        "<Region><AssignedHeadFeatures>%s</AssignedHeadFeatures></Region>" % hg.fv("hfTense", "hsPres"))),
    "stem name renamed": lambda p: p.find(".//StemName[@id='snSg']/Name").__setattr__("text", "other"),
    "stem name on another part of speech": lambda p: p.find(".//StemName[@id='snSg']").set("partsOfSpeech", "posV"),
    "stem name missing": lambda p: drop(p, ".//StemName[@id='snSg']"),
    "head feature symbol changed": lambda p: p.find(".//Symbol[@id='hsPl']").__setattr__("text", "plur"),
    "head feature symbol added": lambda p: p.find(".//SymbolicFeature[@id='hfNum']/Symbols").append(
        ET.fromstring('<Symbol id="hsDu">du</Symbol>')),
    "head feature missing": lambda p: drop(p, ".//SymbolicFeature[@id='hfTense']") or None,
    "complex feature turned symbolic": lambda p: p.find(".//ComplexFeature[@id='hfAgr']").__setattr__("tag", "SymbolicFeature"),
}


UNRESOLVED = {"stem name missing", "head feature missing"}   # leave a dangling reference


@pytest.mark.parametrize("what", sorted(MUTATIONS))
def test_a_difference_in_what_the_slice_checks_is_reported(tmp_path, what):
    g, p = files(tmp_path, MUTATIONS[what])
    try:
        d = sd.diff_head(g, p)
    except ValueError:
        assert what in UNRESOLVED, what    # an unresolved reference is an error, also a report
        return
    assert d, what


def test_a_projection_with_structures_where_the_grammar_has_none_is_reported(tmp_path):
    g = hg.rich.tree()
    p = as_projection(hg.with_head())
    rich.write(tmp_path, g, "g.xml")
    assert sd.diff_head(str(tmp_path / "g.xml"), rich.write(tmp_path, p, "p.xml"))


def test_grammar_without_head_constructs_compares_equal_to_its_projection(tmp_path):
    g = rich.tree()
    p = as_projection(g)
    gp, pp = rich.write(tmp_path, g, "g.xml"), rich.write(tmp_path, p, "p.xml")
    assert sd.count_head(gp) == 0 and sd.diff_head(gp, pp) == []


def test_composed_and_decomposed_text_compare_equal(tmp_path):
    """FieldWorks stores text decomposed; a composed form in grammar.xml must still match."""
    def decompose(p):
        for n in p.iter("PhoneticShape"):
            n.text = unicodedata.normalize("NFD", (n.text or "").replace("a", "\u00e1"))
    g = grammar()
    for n in g.iter("PhoneticShape"):
        n.text = (n.text or "").replace("a", "\u00e1")          # composed
    p = as_projection(g)
    decompose(p)
    assert sd.diff_head(rich.write(tmp_path, g, "g.xml"), rich.write(tmp_path, p, "p.xml")) == []
