#
#   test_fx12_import_compound_rules_offline.py
#
#   Offline tests (no LCM) for the HermitCrab importer's compound rules
#   (fx-12): the parse model for each construct, the calls the importer makes
#   (recorded on a fake project), and a named refusal for every variant that
#   HCLoader (HCLoader.cs 1891-2049) would not read back faithfully.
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
import hc_compound_grammar as cg  # noqa: E402
import hc_rich_grammar as rich  # noqa: E402

from flexicon.importers.hermitcrab_parse import (  # noqa: E402
    HermitCrabImportRefusal, parse_grammar)


def parse(tmp_path, root):
    return parse_grammar(rich.write(tmp_path, root))


def refusal(tmp_path, root):
    with pytest.raises(HermitCrabImportRefusal) as e:
        parse(tmp_path, root)
    return str(e.value)


def by_id(m):
    return {c.id: c for c in m.compound_rules}


# ------------------------------------------------------------------ the parse model

def test_endocentric_head_last_is_mapped(tmp_path):
    c = by_id(parse(tmp_path, cg.with_compounds()))["crLast"]
    # the output copies the non-head first, so the head is the RIGHT member (HCLoader.cs 1897-1919)
    assert (c.exo, c.head_last) == (False, True)
    assert (c.left_pos, c.right_pos, c.result_pos) == ("posV", "posN", "posV")
    assert (c.left_mpr, c.right_mpr) == (["mprB"], ["mprA"])        # head mprA is the right member's
    assert c.max_apps == 3 and c.active and c.boundary and c.name == "HeadLast"


def test_endocentric_head_first_is_mapped(tmp_path):
    c = by_id(parse(tmp_path, cg.with_compounds()))["crFirst"]
    assert (c.exo, c.head_last) == (False, False)
    assert (c.left_pos, c.right_pos, c.result_pos) == ("posV", "posN", None)    # head V is left
    assert c.max_apps == 1 and not c.boundary


def test_an_exocentric_pair_is_one_rule(tmp_path):
    m = parse(tmp_path, cg.with_compounds())
    c = by_id(m)["crXR"]
    assert c.ids == ["crXR", "crXL"] and "crXL" not in by_id(m)
    # HCLoader reads the right member as the head of its first half (cs 1997-2022)
    assert (c.exo, c.left_pos, c.right_pos, c.result_pos) == (True, "posN", "posV", "posN")
    assert (c.left_mpr, c.right_mpr) == ([], ["mprB"])


def test_a_disabled_rule_is_kept_and_noted(tmp_path):
    m = parse(tmp_path, cg.with_compounds())
    c = by_id(m)["crOff"]
    assert not c.active
    assert any("Disabled compound rule" in u and "crOff" in u for u in m.unmapped)


def test_order_of_rules_is_the_grammar_order(tmp_path):
    m = parse(tmp_path, cg.with_compounds())
    assert [c.id for c in m.compound_rules] == ["crLast", "crFirst", "crXR", "crOff"]


@pytest.mark.parametrize("what,mutate", [
    ("different names", lambda r: r.find(".//CompoundingRule[@id='crXL']/Name").__setattr__("text", "Other")),
    ("a repeat limit", lambda r: r.find(".//CompoundingRule[@id='crXL']").set("multipleApplication", "2")),
    ("a different result", lambda r: r.find(".//CompoundingRule[@id='crXL']").set("outputPartOfSpeech", "posV")),
    ("not mirrored", lambda r: r.find(".//CompoundingRule[@id='crXL']").set("headPartsOfSpeech", "posV")),
    ("restrictions not mirrored",
     lambda r: r.find(".//CompoundingRule[@id='crXL']").set("nonHeadProdRestrictionsMprFeatures", "mprA")),
])
def test_two_rules_that_are_not_an_exocentric_pair_stay_endocentric(tmp_path, what, mutate):
    m = parse(tmp_path, cg.with_compounds(mutate))
    c = by_id(m)
    assert "crXR" in c and "crXL" in c and not c["crXR"].exo and not c["crXL"].exo, what


def test_no_compound_rule_means_none(tmp_path):
    m = parse(tmp_path, rich.tree())
    assert m.compound_rules == []


def test_default_shaped_rules_are_ordinary_authored_rules(tmp_path):
    """The two POS-less rules HCLoader adds when a project has no compound rule (cs 1857-1886,
    named as in fpc's fieldworks-default-compounding) are authored as two endocentric rules."""
    rules = [cg.rule("dcL", "Default Left Head Compounding", head_last=False, boundary=True),
             cg.rule("dcR", "Default Right Head Compounding", head_last=True, boundary=True)]
    m = parse(tmp_path, cg.with_compounds(rules=rules))
    assert [(c.name, c.exo, c.head_last, c.left_pos, c.right_pos, c.result_pos)
            for c in m.compound_rules] == [
        ("Default Left Head Compounding", False, False, None, None, None),
        ("Default Right Head Compounding", False, True, None, None, None)]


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


def _parent(r, el):
    return next(p for p in r.iter() if el in list(p))


def _remove(xpath):
    def f(r):
        el = r.find(xpath)
        _parent(r, el).remove(el)
    return f


CR = ".//CompoundingRule[@id='crLast']"
SUB = CR + "/CompoundingSubrules/CompoundingSubrule"
HEAD = SUB + "/HeadMorphologicalInput"
OUT = SUB + "/MorphologicalOutput"

REFUSALS = [
    ("head subcategorization", _set(CR, headSubcategorizedRules="x"), "syntactic rules"),
    ("non-head subcategorization", _set(CR, nonHeadSubcategorizedRules="x"), "syntactic rules"),
    ("output subcategorization", _set(CR, outputSubcategorization="x"), "syntactic rules"),
    ("output production restriction", _set(CR, outputProdRestrictionsMprFeatures="mprA"),
     "output production restriction"),
    ("obligatory features", _set(CR, outputObligatoryFeatures="x"), "obligatory"),
    ("several head parts of speech", _set(CR, headPartsOfSpeech="posN posV"), "names 2 parts of speech"),
    ("several non-head parts of speech", _set(CR, nonHeadPartsOfSpeech="posN posV"), "names 2 parts of speech"),
    ("several output parts of speech", _set(CR, outputPartOfSpeech="posN posV"), "names 2 parts of speech"),
    ("unknown head part of speech", _set(CR, headPartsOfSpeech="zzz"), "is not a PartOfSpeech"),
    ("unknown output part of speech", _set(CR, outputPartOfSpeech="zzz"), "is not a PartOfSpeech"),
    ("unknown head restriction", _set(CR, headProdRestrictionsMprFeatures="zzz"), "unknown feature"),
    ("repeated restriction", _set(CR, nonHeadProdRestrictionsMprFeatures="mprA mprA"), "repeats a feature"),
    ("repeat limit 0", _set(CR, multipleApplication="0"), "accepts 1 to 9"),
    ("repeat limit out of range", _set(CR, multipleApplication="12"), "is not 0 to 9"),
    ("blockable false", _set(CR, blockable="false"), "blockable"),
    ("output head features", _add(CR, "<OutputHeadFeatures />"), "part of speech alone"),
    ("head required head features", _add(CR, "<HeadRequiredHeadFeatures />"), "exception features alone"),
    ("non-head required head features", _add(CR, "<NonHeadRequiredHeadFeatures />"), "exception features alone"),
    ("head required foot features", _add(CR, "<HeadRequiredFootFeatures />"), "foot features"),
    ("output foot features", _add(CR, "<OutputFootFeatures />"), "foot features"),
    ("subcategorization overrides", _add(CR, "<OutputSubcategorizationOverrides />"), "syntactic rules"),
    ("two subrules", lambda r: r.find(CR + "/CompoundingSubrules").append(
        ET.fromstring(ET.tostring(r.find(SUB)))), "2 CompoundingSubrule"),
    ("no subrule", _remove(SUB), "0 CompoundingSubrule"),
    ("inactive subrule", _set(SUB, isActive="no"), "isActive"),
    ("alpha variables on the subrule", _add(SUB, "<VariableFeatures />"), "alpha variables"),
    ("required MPR on the head", _set(HEAD, requiredMPRFeatures="mprA"), "head-input"),
    ("excluded MPR on the head", _set(HEAD, excludedMPRFeatures="mprA"), "head-input"),
    ("required MPR on the non-head",
     _set(SUB + "/NonHeadMorphologicalInput", requiredMPRFeatures="mprA"), "head-input"),
    ("a member that may be empty",
     _set(HEAD + "/PhoneticSequence/OptionalSegmentSequence", min="0"), "any-segment run"),
    ("a member of a feature class",
     _set(HEAD + "/PhoneticSequence/OptionalSegmentSequence/SimpleContext", naturalClass="ncC"), "any-segment run"),
    ("a bounded member", _set(HEAD + "/PhoneticSequence/OptionalSegmentSequence", max="3"), "any-segment run"),
    ("two sequences in a member", lambda r: r.find(HEAD).append(
        ET.fromstring(ET.tostring(r.find(HEAD + "/PhoneticSequence")))), "2 PhoneticSequence"),
    ("same id for both members", lambda r: r.find(
        SUB + "/NonHeadMorphologicalInput/PhoneticSequence").set("id", "crLasth"), "two distinct ids"),
    ("output MPR features", _set(OUT, MPRFeatures="mprA"), "inflection class"),
    ("redup type", _set(OUT, redupMorphType="prefix"), "redupMorphType"),
    ("a different boundary", lambda r: r.find(OUT + "/InsertSegments/PhoneticShape").__setattr__("text", "~"),
     "only the '+'"),
    ("inserted segments before the members",
     lambda r: r.find(OUT).insert(0, ET.fromstring("<InsertSegments><PhoneticShape>+</PhoneticShape></InsertSegments>")),
     "most one '+'"),
    ("a second boundary",
     lambda r: r.find(OUT).append(ET.fromstring("<InsertSegments><PhoneticShape>+</PhoneticShape></InsertSegments>")),
     "most one '+'"),
    ("the head copied twice", lambda r: r.findall(OUT + "/CopyFromInput")[0].set("index", "crLasth"),
     "once and the non-head member once"),
    ("an unlisted rule", lambda r: r.find(".//Stratum").set(
        "morphologicalRules", r.find(".//Stratum").get("morphologicalRules").replace("crFirst ", "")),
     "not listed"),
    ("an ordered stratum", _set(".//Stratum", morphologicalRuleOrder="linear"), "unordered"),
]


@pytest.mark.parametrize("name,mutate,expect", REFUSALS, ids=[r[0] for r in REFUSALS])
def test_refused_by_named_path(tmp_path, name, mutate, expect):
    msg = refusal(tmp_path, cg.with_compounds(mutate))
    assert expect in msg, msg
    assert msg.startswith("HermitCrabImportRefusal") is False and msg.startswith("HermitCrabInput/Language")


def test_the_exocentric_half_cannot_carry_its_own_repeat_limit_as_a_pair(tmp_path):
    """HCLoader never reads a cap for an exocentric rule (cs 1971-2049; fieldworks-cannot-say
    row 23), so a cap makes the two rules endocentric, each with its own cap, never a pair
    that would lose it."""
    m = parse(tmp_path, cg.with_compounds(
        _set(".//CompoundingRule[@id='crXR']", multipleApplication="2")))
    assert by_id(m)["crXR"].max_apps == 2 and not by_id(m)["crXR"].exo


def test_a_compound_rule_cannot_be_a_slot_rule(tmp_path):
    def f(r):
        r.find(".//Slot[@morphologicalRules='mrPre']").set("morphologicalRules", "crFirst")
    msg = refusal(tmp_path, cg.with_compounds(f))
    assert "crFirst" in msg and "unknown MorphologicalRule" in msg


def test_a_compound_rule_cannot_be_in_a_co_occurrence_rule(tmp_path):
    def f(r):
        r.find(".//MorphemeCoOccurrenceRule").set("otherMorphemes", "crFirst")
    msg = refusal(tmp_path, cg.with_compounds(f))
    assert 'unknown id "crFirst"' in msg


def test_a_realizational_rule_is_still_refused(tmp_path):
    msg = refusal(tmp_path, cg.with_compounds(_add(".//MorphologicalRuleDefinitions", '<RealizationalRule id="rr"/>')))
    assert "realizational" in msg


# ------------------------------------------------------------------ the importer's calls

class _Rec:
    def __init__(self, calls, prefix):
        self.calls, self.prefix = calls, prefix

    def __getattr__(self, name):
        def call(*a, **kw):
            self.calls.append((self.prefix + name, a, kw))
            return types.SimpleNamespace(Guid="g%d" % len(self.calls), name=name)
        return call


def _importer(model):
    from flexicon.importers.hermitcrab import _Importer
    calls = []
    p = types.SimpleNamespace(MorphRules=_Rec(calls, "MorphRules."),
                              ParserParameters=_Rec(calls, "ParserParameters."))
    imp = _Importer(p, model)
    imp.pos = {i: types.SimpleNamespace(Guid="pos-" + i) for i, _ in model.pos}
    imp.mpr = {i: types.SimpleNamespace(Guid="mpr-" + i) for i, _ in model.mpr}
    return imp, calls


def _guids(objs):
    return None if objs is None else [o.Guid for o in objs]


def test_compound_rules_reach_the_api_side_by_side(tmp_path):
    m = parse(tmp_path, cg.with_compounds())
    imp, calls = _importer(m)
    imp.build_compound_rules()
    creates = [(a, kw) for n, a, kw in calls if n == "MorphRules.CreateCompoundRule"]
    assert [a[0] for a, _ in creates] == ["HeadLast", "HeadFirst", "Exo", "Off"]

    def view(kw):
        return {"endo": kw["endocentric"], "left": kw["left_pos"].Guid if kw["left_pos"] else None,
                "right": kw["right_pos"].Guid if kw["right_pos"] else None,
                "result": kw["result_pos"].Guid if kw["result_pos"] else None,
                "head_last": kw.get("head_last"),
                "head_prod": _guids(kw["head_prod_restrictions"]),
                "nonhead_prod": _guids(kw["nonhead_prod_restrictions"])}
    last, first, exo, off = (view(kw) for _, kw in creates)
    # endocentric, head last: head N (right, mprA), non-head V (left, mprB), result V
    assert last == {"endo": True, "left": "pos-posV", "right": "pos-posN", "result": "pos-posV",
                    "head_last": True, "head_prod": ["mpr-mprA"], "nonhead_prod": ["mpr-mprB"]}
    # endocentric, head first: head V is the left member, nothing else
    assert first == {"endo": True, "left": "pos-posV", "right": "pos-posN", "result": None,
                     "head_last": False, "head_prod": None, "nonhead_prod": None}
    # exocentric: the head is the right member (V, mprB), the non-head the left (N)
    assert exo == {"endo": False, "left": "pos-posN", "right": "pos-posV", "result": "pos-posN",
                   "head_last": None, "head_prod": ["mpr-mprB"], "nonhead_prod": None}
    assert off["endo"] is True
    # only the disabled rule is disabled
    dis = [a for n, a, kw in calls if n == "MorphRules.SetDisabled"]
    assert len(dis) == 1 and dis[0][1] is True
    assert imp.counts == {"MoEndoCompound": 3, "MoExoCompound": 1}
    assert imp.guids["crXR"] == imp.guids["crXL"]
    # the repeat limit is written by the rule's guid, endocentric rules only
    assert list(imp.max_apps.values()) == [3]


def test_parameters_never_let_hcloader_add_its_default_rules(tmp_path):
    """HCLoader adds two POS-less rules only with no compound rule AND NoDefaultCompounding
    unset (cs 248-250): the importer always sets the flag, with or without compound rules."""
    for root in (rich.tree(), cg.with_compounds()):
        m = parse(tmp_path, root)
        imp, calls = _importer(m)
        imp.build_compound_rules()
        imp.build_parameters()
        (name, args, kw), = [c for c in calls if c[0] == "ParserParameters.SetParameters"]
        assert kw["hc"]["NoDefaultCompounding"] is True
        if not m.compound_rules:
            assert not [c for c in calls if c[0] == "MorphRules.CreateCompoundRule"]
            assert kw["compound_rules"] is None


def test_the_importer_has_no_mapping_that_the_parser_does_not_supply():
    import inspect
    from flexicon.importers import hermitcrab
    src = inspect.getsource(hermitcrab)
    for field in ("left_pos", "right_pos", "result_pos", "left_mpr", "right_mpr", "head_last",
                  "max_apps", "active", "exo"):
        assert field in src, field


# ------------------------------------------------------------------ members as HCLoader writes them
# A grammar.xml FieldWorks itself wrote wraps each member in PrefixNull / SuffixNull runs
# (HCLoader.cs 2330-2346): exactly those, around one any-segment run, are accepted.

def test_members_wrapped_in_hcloader_null_boundary_runs_import_like_bare_ones(tmp_path):
    bare = parse(tmp_path, cg.with_compounds())
    wrapped = parse(tmp_path, cg.hcloader_shaped(cg.with_compounds()))
    assert wrapped.compound_rules == bare.compound_rules
    assert len(wrapped.compound_rules) == 4      # the exocentric pair is one rule


def test_one_member_wrapped_and_the_other_bare_is_accepted(tmp_path):
    def f(r):
        cg.add_null_boundary(r)
        cg.wrap_member(r.find(HEAD + "/PhoneticSequence"))
    assert parse(tmp_path, cg.with_compounds(f)).compound_rules == \
        parse(tmp_path, cg.with_compounds()).compound_rules


def _wrap(mutate):
    def f(r):
        cg.hcloader_shaped(r)
        mutate(r.find(CR + "/CompoundingSubrules/CompoundingSubrule/HeadMorphologicalInput/PhoneticSequence"))
    return f


NULL_REFUSALS = [
    ("a second leading run",
     lambda s: s.insert(0, ET.fromstring(cg.NULL_RUN_BEFORE % "bNull"))),
    ("a second trailing run",
     lambda s: s.append(ET.fromstring(cg.NULL_RUN_AFTER % "bNull"))),
    ("a run in the middle",
     lambda s: s.insert(2, ET.fromstring(cg.NULL_RUN_BEFORE % "bNull"))),
    ("the leading run in the trailing order", lambda s: s[0].append(s[0][0])),
    ("a run of the word boundary", lambda s: s[0][0].set("boundary", "bHash")),
    ("a run made required", lambda s: s[0].set("min", "1")),
    ("a run bounded above", lambda s: s[0].set("max", "2")),
    ("a run of one marker", lambda s: s[0].remove(s[0][0])),
    ("a run holding a segment", lambda s: s[0].append(ET.fromstring('<SimpleContext naturalClass="ncC" />'))),
]


@pytest.mark.parametrize("name,mutate", NULL_REFUSALS, ids=[r[0] for r in NULL_REFUSALS])
def test_anything_but_hcloaders_null_runs_is_refused(tmp_path, name, mutate):
    msg = refusal(tmp_path, cg.with_compounds(_wrap(mutate)))
    assert "any-segment run" in msg, msg
