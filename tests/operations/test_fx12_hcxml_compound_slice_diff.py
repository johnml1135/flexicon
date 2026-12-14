#
#   test_fx12_hcxml_compound_slice_diff.py
#
#   Offline calibration of the compound-rule slice of tools/hcxml_slice_diff.py:
#   a projection that says what the grammar says (what HCLoader would load: the
#   boundary always written, a disabled rule absent) compares equal, and every
#   mutation of a projected compound rule below must produce a diff, including a
#   default rule that slipped in (the HCLoader default-compounding mismatch).
#
#   Platform: pure Python
#   Copyright 2026
#

import copy
import os
import sys
import xml.etree.ElementTree as ET

import pytest

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import hc_compound_grammar as cg  # noqa: E402
import hc_rich_grammar as rich  # noqa: E402
import hcxml_slice_diff as sd  # noqa: E402


def projected(root):
    """The projection HCLoader would give: a disabled rule is skipped (cs 254) and the
    boundary '+' is always written between the members (cs 1956, 2017, 2044)."""
    root = copy.deepcopy(root)
    cg.add_null_boundary(root)
    defs = root.find(".//MorphologicalRuleDefinitions")
    for r in list(defs.findall("CompoundingRule")):
        if r.get("isActive") == "no":
            defs.remove(r)
            continue
        for seq in r.iter("PhoneticSequence"):          # HCLoader's null-boundary runs round each member
            cg.wrap_member(seq)
        out = r.find(".//MorphologicalOutput")
        if len(out) == 2:
            out.insert(1, ET.fromstring("<InsertSegments><PhoneticShape>+</PhoneticShape></InsertSegments>"))
    for r in root.iter("MorphologicalRule"):                  # a projection names a rule's gloss
        if r.find("Gloss") is None:
            ET.SubElement(r, "Gloss").text = r.findtext("MorphemeId")
    return rich.add_default_infl_types(root)


def write(tmp_path, root, name):
    p = tmp_path / name
    ET.ElementTree(root).write(p, encoding="utf-8")
    return str(p)


def diff(tmp_path, grammar, projection):
    return sd.diff_compound(write(tmp_path, grammar, "g.xml"), write(tmp_path, projection, "p.xml"))


def test_a_faithful_projection_is_equal(tmp_path):
    g = cg.with_compounds()
    assert diff(tmp_path, g, projected(g)) == []
    assert sd.count_compound(write(tmp_path, g, "g2.xml")) == 5 - 1       # the disabled rule is not loaded
    assert sd.diff_all(write(tmp_path, g, "g3.xml"), write(tmp_path, projected(g), "p3.xml")) == []


def test_a_grammar_without_compound_rules_has_none_in_the_projection(tmp_path):
    g = rich.tree()
    assert diff(tmp_path, g, copy.deepcopy(g)) == []
    assert sd.count_compound(write(tmp_path, g, "g.xml")) == 0


def test_the_disabled_rule_is_not_expected_but_one_the_projection_has_is_reported(tmp_path):
    g = cg.with_compounds()
    p = projected(g)
    p.find(".//MorphologicalRuleDefinitions").append(ET.fromstring(
        cg.rule("crOff", "Off", head="posN", nonhead="posN", boundary=True)))
    assert diff(tmp_path, g, p)


DEFAULT_L = cg.rule("dcL", "Default Left Head Compounding", head_last=False, boundary=True)
DEFAULT_R = cg.rule("dcR", "Default Right Head Compounding", head_last=True, boundary=True)

CR = ".//CompoundingRule[@id='%s']"


def _rule(r, rid):
    return r.find(CR % rid)


def _remove(rid):
    def f(r):
        el = _rule(r, rid)
        next(p for p in r.iter() if el in list(p)).remove(el)
    return f


def _set(rid, **kw):
    def f(r):
        for k, v in kw.items():
            if v is None:
                _rule(r, rid).attrib.pop(k, None)
            else:
                _rule(r, rid).set(k, v)
    return f


def _swap_output(rid):
    def f(r):
        out = _rule(r, rid).find(".//MorphologicalOutput")
        copies = [k for k in out if k.tag == "CopyFromInput"]
        a, b = copies[0].get("index"), copies[1].get("index")
        copies[0].set("index", b)
        copies[1].set("index", a)
    return f


def _swap_attr(a, b, attr):
    def f(r):
        x, y = _rule(r, a), _rule(r, b)
        va, vb = x.get(attr), y.get(attr)
        for el, v in ((x, vb), (y, va)):
            if v is None:
                el.attrib.pop(attr, None)
            else:
                el.set(attr, v)
    return f


def _boundary(text):
    return lambda r: _rule(r, "crLast").find(".//InsertSegments/PhoneticShape").__setattr__("text", text)


def _add_default(r):
    d = r.find(".//MorphologicalRuleDefinitions")
    d.insert(0, ET.fromstring(DEFAULT_L))
    d.insert(1, ET.fromstring(DEFAULT_R))


MUTATIONS = [
    ("head side flipped", _swap_output("crLast")),
    ("head side flipped on a head-first rule", _swap_output("crFirst")),
    ("head part of speech changed", _set("crLast", headPartsOfSpeech="posV")),
    ("head part of speech dropped", _set("crLast", headPartsOfSpeech=None)),
    ("non-head part of speech changed", _set("crFirst", nonHeadPartsOfSpeech="posV")),
    ("head and non-head parts of speech swapped", lambda r: (_rule(r, "crLast").set("headPartsOfSpeech", "posV"),
                                                       _rule(r, "crLast").set("nonHeadPartsOfSpeech", "posN"))),
    ("output part of speech changed", _set("crLast", outputPartOfSpeech="posN")),
    ("output part of speech added", _set("crFirst", outputPartOfSpeech="posN")),
    ("output part of speech dropped", _set("crXR", outputPartOfSpeech=None)),
    ("head restriction changed", _set("crLast", headProdRestrictionsMprFeatures="mprB")),
    ("head restriction dropped", _set("crLast", headProdRestrictionsMprFeatures=None)),
    ("non-head restriction added", _set("crFirst", nonHeadProdRestrictionsMprFeatures="mprA")),
    ("restrictions swapped between sides", lambda r: (_rule(r, "crLast").set("headProdRestrictionsMprFeatures", "mprB"),
                                                  _rule(r, "crLast").set("nonHeadProdRestrictionsMprFeatures", "mprA"))),
    ("part of speech moved to another rule", _swap_attr("crLast", "crFirst", "headPartsOfSpeech")),
    ("restriction moved to another rule", _swap_attr("crLast", "crXR", "headProdRestrictionsMprFeatures")),
    ("repeat limit changed", _set("crLast", multipleApplication="2")),
    ("repeat limit dropped", _set("crLast", multipleApplication=None)),
    ("repeat limit added", _set("crFirst", multipleApplication="4")),
    ("rule renamed", lambda r: _rule(r, "crFirst").find("Name").__setattr__("text", "Renamed")),
    ("rule dropped", _remove("crFirst")),
    ("one half of an exocentric rule dropped", _remove("crXL")),
    ("a rule duplicated", lambda r: r.find(".//MorphologicalRuleDefinitions").append(
        ET.fromstring(ET.tostring(_rule(r, "crFirst")).replace(b'id="crFirst"', b'id="crDup"')))),
    ("the two HCLoader default rules slipped in", _add_default),
    ("one default rule slipped in", lambda r: r.find(".//MorphologicalRuleDefinitions").insert(
        0, ET.fromstring(DEFAULT_L))),
    ("boundary text changed", _boundary("~")),
    ("boundary dropped", lambda r: (lambda out: out.remove(out.find("InsertSegments")))(
        _rule(r, "crLast").find(".//MorphologicalOutput"))),
    ("member made optional", lambda r: _rule(r, "crLast").find(
        ".//HeadMorphologicalInput//SimpleContext/..").set("min", "0")),
    ("member narrowed to a feature class", lambda r: _rule(r, "crLast").find(
        ".//NonHeadMorphologicalInput//SimpleContext").set("naturalClass", "ncVoiced")),
    ("output MPR feature written", lambda r: _rule(r, "crLast").find(
        ".//MorphologicalOutput").set("MPRFeatures", "mprA")),
    ("an extra null-boundary run after the member", lambda r: _rule(r, "crLast").find(
        ".//HeadMorphologicalInput/PhoneticSequence").append(ET.fromstring(cg.NULL_RUN_AFTER % "bNull"))),
    ("a second null-boundary run before the member", lambda r: _rule(r, "crLast").find(
        ".//HeadMorphologicalInput/PhoneticSequence").insert(0, ET.fromstring(cg.NULL_RUN_BEFORE % "bNull"))),
    ("a null-boundary run of the wrong order", lambda r: _rule(r, "crLast").find(
        ".//HeadMorphologicalInput/PhoneticSequence")[0].append(
        _rule(r, "crLast").find(".//HeadMorphologicalInput/PhoneticSequence")[0][0])),
    ("a boundary run of the word boundary", lambda r: _rule(r, "crLast").find(
        ".//HeadMorphologicalInput/PhoneticSequence")[0][0].set("boundary", "bHash")),
    ("a null-boundary run in the middle of a member", lambda r: _rule(r, "crLast").find(
        ".//NonHeadMorphologicalInput/PhoneticSequence").insert(2, ET.fromstring(cg.NULL_RUN_BEFORE % "bNull"))),
    ("a null-boundary run made required", lambda r: _rule(r, "crLast").find(
        ".//HeadMorphologicalInput/PhoneticSequence")[0].set("min", "1")),
    ("an extra subrule", lambda r: _rule(r, "crFirst").find("CompoundingSubrules").append(
        ET.fromstring(ET.tostring(_rule(r, "crFirst").find(".//CompoundingSubrule"))))),
]


@pytest.mark.parametrize("name,mutate", MUTATIONS, ids=[m[0] for m in MUTATIONS])
def test_every_calibration_mutation_is_a_difference(tmp_path, name, mutate):
    g = cg.with_compounds()
    p = projected(g)
    mutate(p)
    d = diff(tmp_path, g, p)
    assert d, "%s: the compound slice did not notice" % name


def test_the_calibration_set_is_not_vacuous():
    assert len(MUTATIONS) >= 25
    assert len({m[0] for m in MUTATIONS}) == len(MUTATIONS)


def test_a_grammar_side_mutation_is_also_a_difference(tmp_path):
    """The same facts, the other way round: the projection is right and the grammar changed."""
    g = cg.with_compounds()
    p = projected(g)
    _set("crLast", multipleApplication="5")(g)
    assert diff(tmp_path, g, p)


def test_the_slice_ignores_what_it_does_not_claim(tmp_path):
    """The grammar's own '+', the rule ids, the rule order and the stratum list are not compared
    (documented in the tool header and docs/HERMITCRAB_IMPORT.md)."""
    g = cg.with_compounds()
    p = projected(g)
    defs = p.find(".//MorphologicalRuleDefinitions")
    rules = defs.findall("CompoundingRule")
    for r in rules:
        defs.remove(r)
    for i, r in enumerate(reversed(rules)):
        r.set("id", r.get("id") + "x")
        defs.insert(i, r)
    assert diff(tmp_path, g, p) == []
