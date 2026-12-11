#
#   test_fx10_affix_process_offline.py
#
#   Offline tests (no LCM) that the HermitCrab importer maps an affix process
#   (a subrule with several input parts and/or a richer output) to the
#   process model it hands to AllomorphOperations.CreateAffixProcess, and
#   refuses every process variant HCLoader would not read back faithfully.
#   Each case cites the HCLoader lines in
#   flexicon.importers.hermitcrab_parse.Parser.process_subrule.
#
#   Platform: pure Python
#   Copyright 2026
#

import os
import sys
import xml.etree.ElementTree as ET

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import hc_rich_grammar as rich  # noqa: E402

from flexicon.importers.hermitcrab_parse import (  # noqa: E402
    HermitCrabImportRefusal, parse_grammar)

PROC_RULE = """<MorphologicalRule id="mrProc" requiredPartsOfSpeech="posN" outputPartOfSpeech="posV">
  <Name>proc</Name>
  <MorphologicalSubrules>
    <MorphologicalSubrule id="subProc">
      <MorphologicalInput>
        <PhoneticSequence id="p1"><OptionalSegmentSequence min="0" max="-1"><SimpleContext naturalClass="ncAny" /></OptionalSegmentSequence></PhoneticSequence>
        <PhoneticSequence id="p2"><SimpleContext naturalClass="ncC" /></PhoneticSequence>
        <PhoneticSequence id="p3"><Segment segment="cA" /><BoundaryMarker boundary="bPlus" /></PhoneticSequence>
        <PhoneticSequence id="p4"><OptionalSegmentSequence min="1" max="2"><SimpleContext naturalClass="ncC" /></OptionalSegmentSequence></PhoneticSequence>
      </MorphologicalInput>
      <MorphologicalOutput>
        <CopyFromInput index="p1" />
        <InsertSegments><PhoneticShape>ab+</PhoneticShape></InsertSegments>
        <ModifyFromInput index="p2"><SimpleContext naturalClass="ncVoiced" /></ModifyFromInput>
        <InsertSimpleContext naturalClass="ncC" />
        <CopyFromInput index="p4" />
        <CopyFromInput index="p3" />
      </MorphologicalOutput>
    </MorphologicalSubrule>
  </MorphologicalSubrules>
  <MorphemeId>PROC</MorphemeId>
</MorphologicalRule>"""


def with_process(extra=None):
    root = rich.tree()
    defs = root.find(".//MorphologicalRuleDefinitions")
    defs.append(ET.fromstring(PROC_RULE))
    root.find(".//Stratum").set("morphologicalRules", "mrDer mrProc")
    if extra:
        extra(root)
    return root


def parse(tmp_path, root):
    return parse_grammar(rich.write(tmp_path, root))


def proc_of(model):
    rule = next(r for r in model.morph_rules.values() if r.id == "mrProc")
    assert rule.is_process and len(rule.subrules) == 1
    return rule.subrules[0].process


def test_every_input_part_and_output_action_kind_is_mapped(tmp_path):
    p = proc_of(parse(tmp_path, with_process()))
    assert [(x.kind, [(c.kind, c.nc or c.seg or c.bdry) for c in x.items], x.min, x.max)
            for x in p.inputs] == [
        ("any", [], 0, -1),
        ("ctx", [("nc", "ncC")], 0, -1),
        ("seq", [("seg", "cA"), ("bdry", "+")], 0, -1),
        ("iter", [("nc", "ncC")], 1, 2),
    ]
    assert [(a.kind, a.index, a.nc, [tuple(i) for i in a.items]) for a in p.outputs] == [
        ("copy", 0, None, []),
        ("insert", None, None, [("seg", "cA"), ("seg", "cB"), ("bdry", "+")]),
        ("modify", 1, "ncVoiced", []),
        ("insertnc", None, "ncC", []),
        ("copy", 3, None, []),
        ("copy", 2, None, []),
    ]
    assert p.redup == "implicit"


def test_a_plain_prefix_is_still_not_a_process(tmp_path):
    m = parse(tmp_path, rich.tree())
    assert not any(r.is_process for r in m.morph_rules.values())


def sub(root):
    return root.find(".//MorphologicalSubrule[@id='subProc']")


def edit(fn):
    return lambda root: fn(sub(root))


def _env(s):
    s.append(ET.fromstring('<RequiredEnvironments><Environment><RightEnvironment><PhoneticTemplate>'
                           '<PhoneticSequence><SimpleContext naturalClass="ncC" /></PhoneticSequence>'
                           '</PhoneticTemplate></RightEnvironment></Environment></RequiredEnvironments>'))


def _set(path, **kw):
    def f(s):
        el = s.find(path)
        for k, v in kw.items():
            el.set(k, v)
    return f


def _replace_input(i, xml):
    def f(s):
        inp = s.find("MorphologicalInput")
        inp.remove(inp.findall("PhoneticSequence")[i])
        inp.insert(i, ET.fromstring(xml))
    return f


def _drop_output(tag, nth=0):
    def f(s):
        out = s.find("MorphologicalOutput")
        out.remove(out.findall(tag)[nth])
    return f


REFUSALS = [
    ("environment on a process", _env, "an affix process carries no environment"),
    ("redup type", _set("MorphologicalOutput", redupMorphType="middle"), "redupMorphType"),
    ("copy of nothing", _set("MorphologicalOutput/CopyFromInput", index="zz"), 'names no PhoneticSequence'),
    ("modify of nothing", _set("MorphologicalOutput/ModifyFromInput", index="zz"), 'names no PhoneticSequence'),
    ("any with minimum", _replace_input(0,
        '<PhoneticSequence id="p1"><OptionalSegmentSequence min="1" max="-1"><SimpleContext naturalClass="ncAny" /></OptionalSegmentSequence></PhoneticSequence>'),
     "only any-number"),
    ("word boundary in input", _replace_input(2,
        '<PhoneticSequence id="p3"><Segment segment="cA" /><BoundaryMarker boundary="bHash" /></PhoneticSequence>'),
     "word boundary"),
    ("iterated group of two", _replace_input(3,
        '<PhoneticSequence id="p4"><OptionalSegmentSequence min="1" max="2"><SimpleContext naturalClass="ncC" /><Segment segment="cA" /></OptionalSegmentSequence></PhoneticSequence>'),
     "iterated group of several"),
    ("featureless single context", _replace_input(1,
        '<PhoneticSequence id="p2"><SimpleContext naturalClass="ncAny" /></PhoneticSequence>'),
     "declares no features"),
    ("alpha variable in input", _replace_input(1,
        '<PhoneticSequence id="p2"><SimpleContext naturalClass="ncC"><AlphaVariables><AlphaVariable variableFeature="varV" polarity="plus" /></AlphaVariables></SimpleContext></PhoneticSequence>'),
     "alpha variables"),
    ("modify with a segment class", lambda s: s.find("MorphologicalOutput/ModifyFromInput/SimpleContext").set("naturalClass", "ncC"),
     "not a FeatureNaturalClass"),
    ("insert of an unreadable shape", lambda s: s.find("MorphologicalOutput/InsertSegments/PhoneticShape").__setattr__("text", "zq"),
     "zq"),
    ("empty insert", lambda s: s.find("MorphologicalOutput/InsertSegments/PhoneticShape").__setattr__("text", ""),
     "empty inserted shape"),
    ("duplicate part ids", _set("MorphologicalInput/PhoneticSequence[2]", id="p1"), "distinct ids"),
    ("unknown output action", lambda s: s.find("MorphologicalOutput").append(ET.Element("Mystery")),
     "unsupported output action"),
]


@pytest.mark.parametrize("name,mutate,expect", REFUSALS, ids=[r[0] for r in REFUSALS])
def test_a_process_variant_hcloader_would_not_read_back_is_refused(tmp_path, name, mutate, expect):
    root = with_process(edit(mutate))
    with pytest.raises(HermitCrabImportRefusal) as e:
        parse(tmp_path, root)
    assert expect in str(e.value)


def test_one_part_one_action_process_is_refused_because_hcloader_would_drop_it(tmp_path):
    def shrink(s):
        inp = s.find("MorphologicalInput")
        for q in inp.findall("PhoneticSequence")[1:]:
            inp.remove(q)
        out = s.find("MorphologicalOutput")
        for k in list(out):
            if not (k.tag == "CopyFromInput" and k.get("index") == "p1"):
                out.remove(k)
    with pytest.raises(HermitCrabImportRefusal) as e:
        parse(tmp_path, with_process(edit(shrink)))
    assert "one input part and one output action" in str(e.value)


def test_a_process_in_a_slot_needs_a_known_direction(tmp_path):
    def slotted(root):
        root.find(".//Slot[@morphologicalRules='mrSuf']").set("morphologicalRules", "mrSuf mrProc")
    with pytest.raises(HermitCrabImportRefusal) as e:
        parse(tmp_path, with_process(slotted))
    assert "direction" in str(e.value) or "mixes" in str(e.value)
