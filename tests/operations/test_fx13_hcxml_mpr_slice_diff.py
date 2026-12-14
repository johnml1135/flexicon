#
#   test_fx13_hcxml_mpr_slice_diff.py
#
#   Offline calibration of the MPR slice of tools/hcxml_slice_diff.py: a projection
#   that says what the grammar says (what HCLoader would load: every feature named by
#   its short name, grouped as HCLoader groups, the default inflectional variant types
#   present when the grammar lists none) compares equal, and every mutation of the
#   projected groups or use sites below must produce a diff.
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

FEATS = ".//MorphologicalPhonologicalRuleFeatures"


def grammar():
    """The rich grammar with classes, a variant type, use sites of every kind, a compound
    rule with an output class."""
    root = cg.with_compounds()
    c = root.find(FEATS)
    for g in c.findall("MorphologicalPhonologicalRuleFeatureGroup"):
        c.remove(g)
    for ident, text in (("clsA", "ClassA"), ("clsB", "ClassB"), ("typI", "Irregular")):
        ET.SubElement(c, "MorphologicalPhonologicalRuleFeature", {"id": ident}).text = text
    for name, match, feats in (("inflClasses", "any", "clsA clsB"),
                               ("exceptionFeatures", "all", "mprA mprB"),
                               ("lexEntryInflTypes", "all", "typI")):
        g = ET.SubElement(c, "MorphologicalPhonologicalRuleFeatureGroup",
                          {"matchType": match, "features": feats})
        ET.SubElement(g, "Name").text = name
    root.find(".//LexicalEntry[@id='eRoot']").set("ruleFeatures", "mprA clsA")
    root.find(".//MorphologicalSubrule[@id='subSuf']/MorphologicalInput").set(
        "requiredMPRFeatures", "mprB clsA clsB")
    root.find(".//MorphologicalSubrule[@id='subDer']/MorphologicalInput").set(
        "requiredMPRFeatures", "clsB")
    root.find(".//MorphologicalSubrule[@id='subDer']/MorphologicalOutput").set("MPRFeatures", "mprA clsA")
    root.find(".//PhonologicalSubrule").set("requiredMPRFeatures", "clsA")
    root.find(".//CompoundingRule[@id='crLast']//MorphologicalOutput").set("MPRFeatures", "clsB")
    return root


def projected(root):
    """HCLoader's view: ids are unrelated (renumbered), features appear by name, a project
    always has its three default variant types unless the grammar lists the group."""
    root = copy.deepcopy(root)
    defs = root.find(".//MorphologicalRuleDefinitions")
    for r in list(defs.findall("CompoundingRule")):          # a disabled rule is not loaded (cs 254)
        if r.get("isActive") == "no":
            defs.remove(r)
    for r in root.iter("MorphologicalRule"):                  # a projection names a rule's gloss
        if r.find("Gloss") is None:
            ET.SubElement(r, "Gloss").text = r.findtext("MorphemeId")
    ids = {}
    for i, m in enumerate(root.iter("MorphologicalPhonologicalRuleFeature")):
        ids[m.get("id")] = "mpr%d" % (i + 1)
        m.set("id", ids[m.get("id")])
    for el in root.iter():
        for a in ("features", "ruleFeatures", "requiredMPRFeatures", "excludedMPRFeatures", "MPRFeatures",
                  "headProdRestrictionsMprFeatures", "nonHeadProdRestrictionsMprFeatures"):
            if el.get(a):
                el.set(a, " ".join(ids[x] for x in el.get(a).split()))
    return root


def write(tmp_path, root, name):
    p = tmp_path / name
    ET.ElementTree(root).write(p, encoding="utf-8")
    return str(p)


def diff(tmp_path, g, p):
    return sd.diff_mpr(write(tmp_path, g, "g.xml"), write(tmp_path, p, "p.xml"))


def test_a_faithful_projection_is_equal(tmp_path):
    g = grammar()
    assert diff(tmp_path, g, projected(g)) == []
    assert sd.count_mpr(write(tmp_path, g, "g2.xml")) == 5


def test_a_grammar_without_the_type_group_expects_the_default_types(tmp_path):
    g = rich.tree()
    p = projected(g)
    c = p.find(FEATS)
    names = ["Irregular Inflectional Variant", "Past Variant", "Plural Variant"]
    for i, n in enumerate(names):
        ET.SubElement(c, "MorphologicalPhonologicalRuleFeature", {"id": "d%d" % i}).text = n
    gr = ET.SubElement(c, "MorphologicalPhonologicalRuleFeatureGroup",
                       {"matchType": "all", "features": "d0 d1 d2"})
    ET.SubElement(gr, "Name").text = "lexEntryInflTypes"
    assert diff(tmp_path, g, p) == []
    c.remove(gr)                                  # the projection lost the defaults: a diff
    assert diff(tmp_path, g, p)


def _with(path, **attrs):
    def f(r):
        el = r.find(path)
        for k, v in attrs.items():
            if v is None:
                el.attrib.pop(k, None)
            else:
                el.set(k, v)
    return f


GROUP = ".//MorphologicalPhonologicalRuleFeatureGroup[Name='%s']"


def _drop_feature(r):
    c = r.find(FEATS)
    c.remove(c.findall("MorphologicalPhonologicalRuleFeature")[0])


def _add_default_group(r):
    c = r.find(FEATS)
    ET.SubElement(c, "MorphologicalPhonologicalRuleFeature", {"id": "zz"}).text = "Extra"
    r.find(GROUP % "exceptionFeatures").set("features", r.find(GROUP % "exceptionFeatures").get("features") + " zz")


def _rename_group(r):
    r.find(GROUP % "inflClasses").find("Name").text = "inflClassesX"


MUTATIONS = [
    ("group matchType any to all", _with(GROUP % "inflClasses", matchType="all")),
    ("group matchType all to any", _with(GROUP % "exceptionFeatures", matchType="any")),
    ("group renamed", _rename_group),
    ("class moved to the exception group",
     lambda r: (r.find(GROUP % "inflClasses").set("features", "mpr3"),
                r.find(GROUP % "exceptionFeatures").set("features", "mpr1 mpr2 mpr4"))),
    ("exception feature moved to the type group",
     lambda r: (r.find(GROUP % "exceptionFeatures").set("features", "mpr1"),
                r.find(GROUP % "lexEntryInflTypes").set("features", "mpr5 mpr2"))),
    ("a feature dropped from its group", _with(GROUP % "inflClasses", features="mpr3")),
    ("a feature added to a group", _add_default_group),
    ("a feature renamed", lambda r: setattr(r.findall(".//MorphologicalPhonologicalRuleFeature")[2], "text", "Renamed")),
    ("a feature dropped", _drop_feature),
    ("entry loses its class", _with(".//LexicalEntry[@id='eRoot']", ruleFeatures="mpr1")),
    ("entry class changed", _with(".//LexicalEntry[@id='eRoot']", ruleFeatures="mpr1 mpr4")),
    ("entry loses its exception feature", _with(".//LexicalEntry[@id='eRoot']", ruleFeatures="mpr3")),
    ("entry gains a type", _with(".//LexicalEntry[@id='eRoot']", ruleFeatures="mpr1 mpr3 mpr5")),
    ("affix required class dropped",
     _with(".//MorphologicalSubrule[@id='subSuf']/MorphologicalInput", requiredMPRFeatures="mpr2 mpr3")),
    ("affix required class swapped",
     _with(".//MorphologicalSubrule[@id='subSuf']/MorphologicalInput", requiredMPRFeatures="mpr2 mpr3 mpr3")),
    ("affix required exception feature dropped",
     _with(".//MorphologicalSubrule[@id='subSuf']/MorphologicalInput", requiredMPRFeatures="mpr3 mpr4")),
    ("affix gains an excluded feature",
     _with(".//MorphologicalSubrule[@id='subSuf']/MorphologicalInput", excludedMPRFeatures="mpr1")),
    ("required moved to another subrule",
     lambda r: (r.find(".//MorphologicalSubrule[@id='subSuf']/MorphologicalInput").attrib.pop("requiredMPRFeatures"),
                r.find(".//MorphologicalSubrule[@id='subPre']/MorphologicalInput").set(
                    "requiredMPRFeatures", "mpr2 mpr3 mpr4"))),
    ("derivational from class dropped",
     lambda r: r.find(".//MorphologicalSubrule[@id='subDer']/MorphologicalInput").attrib.pop("requiredMPRFeatures")),
    ("derivational output class dropped",
     _with(".//MorphologicalSubrule[@id='subDer']/MorphologicalOutput", MPRFeatures="mpr1")),
    ("derivational output exception dropped",
     _with(".//MorphologicalSubrule[@id='subDer']/MorphologicalOutput", MPRFeatures="mpr4")),
    ("derivational output gains a feature",
     _with(".//MorphologicalSubrule[@id='subDer']/MorphologicalOutput", MPRFeatures="mpr1 mpr2 mpr4")),
    ("phonological required class dropped", lambda r: r.find(".//PhonologicalSubrule").attrib.pop("requiredMPRFeatures")),
    ("phonological required class swapped", _with(".//PhonologicalSubrule", requiredMPRFeatures="mpr4")),
    ("phonological class excluded instead of required",
     lambda r: (r.find(".//PhonologicalSubrule").attrib.pop("requiredMPRFeatures"),
                r.find(".//PhonologicalSubrule").set("excludedMPRFeatures", "mpr4"))),
    ("compound output class dropped",
     lambda r: r.find(".//CompoundingRule[@id='crLast']//MorphologicalOutput").attrib.pop("MPRFeatures")),
    ("compound output class changed",
     _with(".//CompoundingRule[@id='crLast']//MorphologicalOutput", MPRFeatures="mpr3")),
    ("compound head restriction dropped",
     lambda r: r.find(".//CompoundingRule[@id='crLast']").attrib.pop("headProdRestrictionsMprFeatures")),
    ("compound non-head restriction changed",
     _with(".//CompoundingRule[@id='crLast']", nonHeadProdRestrictionsMprFeatures="mpr3")),
]


@pytest.mark.parametrize("name,mutate", MUTATIONS, ids=[m[0] for m in MUTATIONS])
def test_every_calibration_mutation_is_a_diff(tmp_path, name, mutate):
    g = grammar()
    p = projected(g)
    # the projection's ids are mpr1..mpr5 in declaration order: mprA mprB clsA clsB typI is the
    # grammar's order only after the rich grammar's own two (mprA mprB), then clsA clsB typI
    mutate(p)
    assert diff(tmp_path, g, p), name


def test_a_grammar_side_mutation_is_a_diff_too(tmp_path):
    g = grammar()
    p = projected(g)
    g.find(".//LexicalEntry[@id='eRoot']").set("ruleFeatures", "mprA")
    assert diff(tmp_path, g, p)


def test_the_slice_ignores_what_it_does_not_claim(tmp_path):
    g = grammar()
    p = projected(g)
    p.find(GROUP % "inflClasses").set("outputType", "overwrite")
    for e in p.iter("MorphologicalPhonologicalRuleFeatureGroup"):          # order of members
        e.set("features", " ".join(reversed(e.get("features").split())))
    assert diff(tmp_path, g, p) == []
