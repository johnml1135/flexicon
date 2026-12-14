#
#   test_fx10_hcxml_slice_diff.py
#
#   Offline calibration of tools/hcxml_slice_diff.py: a projection that holds
#   the grammar's process subrules compares equal, and a projection that
#   differs in any one of the things the slice claims to check (an input
#   part's natural class, a repetition bound, the inserted text, which part a
#   copy names, the action order, a missing subrule) is reported.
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
import hc_rich_grammar as rich  # noqa: E402
import hcxml_slice_diff as sd  # noqa: E402
from test_fx10_affix_process_offline import with_process  # noqa: E402


def two_rules(root):
    """A second process rule with the same part-of-speech pair as the first and different
    inserted text, and a second process subrule in the first rule."""
    from test_fx10_affix_process_offline import PROC_RULE
    other = ET.fromstring(PROC_RULE.replace("mrProc", "mrProc2").replace("subProc", "subProc2")
                          .replace("<Name>proc</Name>", "<Name>proc2</Name>")
                          .replace("PROC", "PROC2").replace("ab+", "cd+"))
    for e in other.iter():
        if e.get("id") and e.tag == "PhoneticSequence":
            e.set("id", e.get("id") + "x")
    for e in other.iter():
        if e.get("index"):
            e.set("index", e.get("index") + "x")
    root.find(".//MorphologicalRuleDefinitions").append(other)
    root.find(".//Stratum").set("morphologicalRules", "mrDer mrProc mrProc2")
    first = root.find(".//MorphologicalRule[@id='mrProc']/MorphologicalSubrules")
    twin = copy.deepcopy(first.find("MorphologicalSubrule"))
    twin.set("id", "subProcB")
    for e in twin.iter():
        if e.tag == "PhoneticSequence":
            e.set("id", e.get("id") + "b")
        if e.get("index"):
            e.set("index", e.get("index") + "b")
    twin.find(".//PhoneticShape").text = "ef+"
    first.append(twin)


def hcloader_wrap_variables(p):
    """Write each variable (min 0 max -1 of the featureless class) the way HCLoader loads it,
    AnyStar (cs 2306-2312): null run, the class "Any", null run."""
    table = p.find(".//CharacterDefinitionTable")
    defs = table.find("BoundaryDefinitions")
    if defs is None:
        defs = ET.SubElement(table, "BoundaryDefinitions")
    have = {tuple(r.text for r in b.iter("Representation")): b.get("id")
            for b in defs.findall("BoundaryDefinition")}
    ids = {}
    for key, reps in (("bN", ("^0", "*0", "&0", "\u2205")), ("bP", ("+",))):
        if reps not in have:
            d = ET.SubElement(ET.SubElement(defs, "BoundaryDefinition", {"id": key}), "Representations")
            for r in reps:
                ET.SubElement(d, "Representation").text = r
        ids[key] = have.get(reps, key)

    def run(a, b):
        o = ET.Element("OptionalSegmentSequence", {"min": "0", "max": "-1"})
        ET.SubElement(o, "BoundaryMarker", {"boundary": a})
        ET.SubElement(o, "BoundaryMarker", {"boundary": b})
        return o

    for seq in p.iter("PhoneticSequence"):
        kids = list(seq)
        if len(kids) == 1 and kids[0].tag == "OptionalSegmentSequence" and \
                kids[0].get("min") == "0" and len(kids[0]) == 1 and \
                kids[0][0].get("naturalClass") == "ncAny":
            kids[0][0].set("naturalClass", "hcAny")
            seq.insert(0, run(ids["bN"], ids["bP"]))
            seq.append(run(ids["bP"], ids["bN"]))


def files(tmp_path, mutate=None, base=None):
    g = with_process(base)
    p = copy.deepcopy(g)                                   # the "projection": same content ...
    ncs = p.find(".//NaturalClasses")                      # ... plus HCLoader's own Any class
    own = ET.Element("FeatureNaturalClass", {"id": "hcAny"})
    ET.SubElement(own, "Name").text = "Any"
    ncs.insert(0, own)
    hcloader_wrap_variables(p)
    if mutate:
        mutate(p)
    return (rich.write(tmp_path, g, "g.xml"), rich.write(tmp_path, p, "p.xml"))


def test_equal_when_the_projection_holds_the_same_process(tmp_path):
    g, p = files(tmp_path)
    assert sd.count(g) == 1
    assert sd.diff(g, p) == []


def sub(p):
    return p.find(".//MorphologicalSubrule[@id='subProc']")


MUTATIONS = {
    "part class": lambda p: sub(p).findall(".//PhoneticSequence")[1].find("SimpleContext").set("naturalClass", "ncVoiced"),
    "repetition bound": lambda p: sub(p).findall(".//OptionalSegmentSequence")[1].set("max", "3"),
    "variable loses its trailing null run": lambda p: (lambda seq: seq.remove(list(seq)[-1]))(
        sub(p).findall(".//PhoneticSequence")[0]),
    "variable takes a segment class": lambda p: sub(p).findall(".//PhoneticSequence")[0].findall(
        ".//SimpleContext")[0].set("naturalClass", "ncVoiced"),
    "inserted text": lambda p: sub(p).find(".//PhoneticShape").__setattr__("text", "ba+"),
    "copy names another part": lambda p: sub(p).findall(".//CopyFromInput")[0].set("index", "p2"),
    "action order": lambda p: (lambda out: out.insert(0, out[1]))(sub(p).find("MorphologicalOutput")),
    "subrule missing": lambda p: sub(p).getparent().remove(sub(p)) if hasattr(sub(p), "getparent") else
        [x for x in p.iter() if sub(p) in list(x)][0].remove(sub(p)),
}


@pytest.mark.parametrize("what", sorted(MUTATIONS))
def test_a_difference_in_what_the_slice_checks_is_reported(tmp_path, what):
    g, p = files(tmp_path, MUTATIONS[what])
    assert sd.diff(g, p), what


def rule_subs(p, rid):
    return p.find(".//MorphologicalRule[@id='%s']/MorphologicalSubrules" % rid)


def swap_texts(p):
    a = rule_subs(p, "mrProc").find("MorphologicalSubrule/MorphologicalOutput/InsertSegments/PhoneticShape")
    b = rule_subs(p, "mrProc2").find("MorphologicalSubrule/MorphologicalOutput/InsertSegments/PhoneticShape")
    a.text, b.text = b.text, a.text


def move_to_other_rule(p):
    moved = rule_subs(p, "mrProc2").find("MorphologicalSubrule")
    rule_subs(p, "mrProc2").remove(moved)
    rule_subs(p, "mrProc").append(moved)


def reorder_subrules(p):
    subs = rule_subs(p, "mrProc")
    first = subs.find("MorphologicalSubrule")
    subs.remove(first)
    subs.append(first)


def rename_rule(p):
    p.find(".//MorphologicalRule[@id='mrProc2']/Name").text = "elsewhere"


ATTRIBUTION = {
    "texts swapped between same-POS rules": swap_texts,
    "subrule moved to another rule": move_to_other_rule,
    "subrules reordered within a rule": reorder_subrules,
    "rule renamed": rename_rule,
}


def test_two_rules_compare_equal_when_unchanged(tmp_path):
    g, p = files(tmp_path, base=two_rules)
    assert sd.count(g) == 3
    assert sd.diff(g, p) == []


@pytest.mark.parametrize("what", sorted(ATTRIBUTION))
def test_a_wrong_rule_or_subrule_position_is_reported(tmp_path, what):
    g, p = files(tmp_path, ATTRIBUTION[what], base=two_rules)
    assert sd.diff(g, p), what


def test_survey_removes_the_imported_project_when_hc_project_fails(tmp_path, monkeypatch):
    import types
    import hc_import_survey as survey
    work = tmp_path / "work"
    (work / "Projects").mkdir(parents=True)
    name = "edgecasesx"[-40:]

    def fake_import(gdir, nm, projects):
        os.makedirs(os.path.join(projects, nm))
        return types.SimpleNamespace(returncode=0, stderr="", stdout="")

    def boom(*a):
        raise RuntimeError("hc-project exploded")

    monkeypatch.setattr(survey, "_run_import", fake_import)
    monkeypatch.setattr(survey, "project_with_hc", boom)
    status, detail = survey.survey_unwitnessed(str(tmp_path), "x.dll", "edge-cases/x", str(work))
    assert status == "failed" and "exploded" in detail
    assert os.listdir(work / "Projects") == []
