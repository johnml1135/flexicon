#
#   test_fx12_import_compound_rules_live.py
#
#   LIVE test: import grammars that carry compound rules into new FLEx
#   projects, read each rule back from the saved project (a fresh read-only
#   open, content not counts), project the result with hc-project (HCLoader)
#   and hold the compound slice of that projection to grammar.xml
#   (tools/hcxml_slice_diff.py). Two fpc grammars per construct where fpc has
#   them, plus synthetic grammars for what no importable fpc grammar has (an
#   exocentric pair named alike, a disabled rule). No FieldWorks witness has
#   a compound rule: the slice check says the projection equals grammar.xml,
#   not that FieldWorks agrees (docs/HERMITCRAB_IMPORT.md).
#
#   Needs FLEXICON_LCM_DIR, FPC_DIR, HC_PROJECT_DLL; with FLEXLIBS_REQUIRE_LIVE=1
#   a missing piece FAILS instead of skipping. The tests write only under tmp_path.
#
#   Platform: Python.NET
#   Copyright 2026
#

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import test_fx09_hermitcrab_import_live as fx09  # noqa: E402
from test_fx09_hermitcrab_import_live import live_runtime, _need_fpc, _project_with_hc  # noqa: E402,F401

pytestmark = pytest.mark.requires_live_project

# construct -> importable fpc grammars that have it (two where fpc has two)
CASES = {
    "endocentric head last": ["edge-cases/compound-nonhead-prod-restriction-stacked",
                              "edge-cases/deletion-cells-compound-three-roots"],
    "endocentric head first": ["edge-cases/compounding-non-recursive",
                               "edge-cases/head-ambiguous-compounding"],
    "authored rule set (parts of speech, result part of speech)": [
        "edge-cases/fieldworks-compound-rules", "calibration/cal-compounding-large"],
    "repeat limit": ["edge-cases/compound-max-applications",
                     "edge-cases/recursive-endocentric-compounding"],
    "default-shaped rules, no part of speech": ["edge-cases/fieldworks-default-compounding",
                                                "edge-cases/head-ambiguous-compounding"],
    "member exception features": ["edge-cases/compound-nonhead-prod-restriction-stacked"],
}
ALL_CASES = sorted({g for gs in CASES.values() for g in gs})


def _read_back(name, model, guids):
    """Open the saved project read-only; every compound rule's content, as the model says
    (parts of speech and exception features compared by the guid the importer reported)."""
    from flexicon import FLExProject
    project = FLExProject()
    project.OpenProject(name, writeEnabled=False)
    try:
        rules = project.MorphRules
        g = lambda o: None if o is None else str(o.Guid)  # noqa: E731
        got = []
        for r in rules.GetAllCompoundRules():
            kind = "endo" if r.is_endo_compound else "exo"
            info = {w: rules.GetCompoundMsaInfo(r, w) for w in ("left", "right", "result")}
            got.append((rules.GetName(r), kind,
                        rules.GetHeadLast(r) if kind == "endo" else None,
                        g(info["left"]["part_of_speech"]), g(info["right"]["part_of_speech"]),
                        g(info["result"]["part_of_speech"]),
                        sorted(g(o) for o in rules.GetHeadProdRestrictions(r)),
                        sorted(g(o) for o in rules.GetNonHeadProdRestrictions(r)),
                        rules.IsDisabled(r), rules.GetLinker(r)))
        gid = lambda i: None if i is None else guids[i]  # noqa: E731
        want = []
        for c in model.compound_rules:
            if c.exo or c.head_last:
                head_mpr, non_mpr = c.right_mpr, c.left_mpr
            else:
                head_mpr, non_mpr = c.left_mpr, c.right_mpr
            want.append((c.name, "exo" if c.exo else "endo", None if c.exo else c.head_last,
                         gid(c.left_pos), gid(c.right_pos), gid(c.result_pos),
                         sorted(guids[x] for x in head_mpr), sorted(guids[x] for x in non_mpr),
                         not c.active, None))
        assert sorted(got, key=repr) == sorted(want, key=repr)
        params = project.ParserParameters.GetParameters()
        assert params["HC"]["NoDefaultCompounding"] is True
        assert sorted(params["CompoundRules"].values()) == \
            sorted(c.max_apps for c in model.compound_rules if c.max_apps != 1)
        return len(got)
    finally:
        project.CloseProject()


def _run(live_runtime, gxml, name, tmp_path):
    from flexicon.importers.hermitcrab import ImportHermitCrabGrammar
    from flexicon.importers.hermitcrab_parse import parse_grammar
    import hcxml_slice_diff
    model = parse_grammar(gxml)
    report = ImportHermitCrabGrammar(gxml, live_runtime, name)
    assert _read_back(name, model, report["guid_map"]) == len(model.compound_rules) > 0
    ours = str(tmp_path / "ours.xml")
    _project_with_hc(report["project"], ours, name)
    diff = hcxml_slice_diff.diff_all(gxml, ours)
    assert not diff, "\n".join(diff[:60])
    # the projection holds exactly the grammar's loadable rules (HCLoader's two default rules
    # are not among them: the importer sets NoDefaultCompounding)
    loaded = hcxml_slice_diff.count_compound(gxml)
    assert loaded == ours_count(ours)
    return model


def ours_count(path):
    import xml.etree.ElementTree as ET
    return len(list(ET.parse(path).getroot().iter("CompoundingRule")))


@pytest.mark.live_phase("Project", "create")
@pytest.mark.parametrize("case", ALL_CASES)
def test_fpc_grammar_reads_back_and_projects_like_grammar_xml(live_runtime, case, tmp_path):
    _need_fpc()
    gxml = os.path.join(fx09.FPC_DIR, case, "grammar.xml")
    _run(live_runtime, gxml, os.path.basename(case).replace("-", "")[:40], tmp_path)


@pytest.mark.live_phase("Project", "create")
def test_synthetic_grammar_covers_every_mapped_place(live_runtime, tmp_path):
    """Endocentric head last and first, an exocentric pair named alike, member exception
    features, a repeat limit and a disabled rule, in one grammar (the places no importable
    fpc grammar reaches: an exocentric pair, a disabled rule)."""
    import hc_compound_grammar as cg
    import hc_rich_grammar as rich
    _need_fpc()
    gxml = rich.write(tmp_path, cg.with_compounds(), "grammar.xml")
    model = _run(live_runtime, gxml, "Fx12Synthetic", tmp_path)
    assert {(c.exo, c.head_last, c.active) for c in model.compound_rules} >= {
        (False, True, True), (False, False, True), (True, True, True), (False, True, False)}
    assert any(c.max_apps == 3 for c in model.compound_rules)
    assert any(c.left_mpr or c.right_mpr for c in model.compound_rules)


@pytest.mark.live_phase("Project", "create")
@pytest.mark.parametrize("case", ["edge-cases/compounding-non-recursive",
                                  "edge-cases/fieldworks-default-compounding"])
def test_a_projection_hcloader_wrote_re_imports_and_its_slice_is_equal(live_runtime, case, tmp_path):
    """HCLoader's own grammar.xml wraps each compound member in null-boundary runs (cs 2330-2346).
    Import a compound grammar, project it with hc-project, import THAT projection into a second
    project and project again: the second projection's compound slice equals the first's."""
    import hcxml_slice_diff
    from flexicon.importers.hermitcrab import ImportHermitCrabGrammar
    from flexicon.importers.hermitcrab_parse import parse_grammar
    _need_fpc()
    gxml = os.path.join(fx09.FPC_DIR, case, "grammar.xml")
    first = str(tmp_path / "first.xml")
    tag = os.path.basename(case).replace("-", "")[:30]
    r1 = ImportHermitCrabGrammar(gxml, live_runtime, "A" + tag)
    _project_with_hc(r1["project"], first, "A" + tag)
    members = [seq for r in ET_parse(first).iter("CompoundingRule") for seq in r.iter("PhoneticSequence")]
    assert members and all(len(seq) == 3 for seq in members)         # null run, Any+, null run: HCLoader's own
    _drop_derived_inflection_type_features(first)
    model = parse_grammar(first)                                      # the importer accepts that shape
    assert len(model.compound_rules) > 0
    r2 = ImportHermitCrabGrammar(first, live_runtime, "B" + tag)
    second = str(tmp_path / "second.xml")
    _project_with_hc(r2["project"], second, "B" + tag)
    assert hcxml_slice_diff.diff_compound(first, second) == []
    assert hcxml_slice_diff.count_compound(first) == ours_count(second) > 0


def _drop_derived_inflection_type_features(path):
    """HCLoader adds the "lexEntryInflTypes" group (the variant-type features) and an empty
    Clitics stratum to every
    projection and the importer refuses a group it cannot reproduce (fx-09). That is not what
    this test is about, so the derived features, group and stratum are removed from the projection before
    it is re-imported; the compound rules are left exactly as HCLoader wrote them. (Grammars whose
    affix rules HCLoader also wraps in optional runs, such as fieldworks-compound-rules, still
    refuse in fx-09's environment reader: a different construct, not tested here.)"""
    import xml.etree.ElementTree as ET
    tree = ET.parse(path)
    box = tree.getroot().find(".//MorphologicalPhonologicalRuleFeatures")
    for g in box.findall("MorphologicalPhonologicalRuleFeatureGroup"):
        if g.findtext("Name") == "lexEntryInflTypes":
            gone = set(g.get("features").split())
            box.remove(g)
            for f in box.findall("MorphologicalPhonologicalRuleFeature"):
                if f.get("id") in gone:
                    box.remove(f)
    strata = tree.getroot().find(".//Strata")
    for st in strata.findall("Stratum"):
        if st.findtext("Name") == "Clitics" and not list(st)[1:]:      # HCLoader's empty Clitics stratum
            strata.remove(st)
    for parent in list(tree.getroot().iter()):                          # HCLoader's Properties blocks
        for c in parent.findall("Properties"):
            parent.remove(c)
    tree.write(path, encoding="utf-8")


def ET_parse(path):
    import xml.etree.ElementTree as ET
    return ET.parse(path).getroot()


@pytest.mark.live_phase("Project", "create")
def test_a_grammar_without_compound_rules_gets_no_default_rules(live_runtime, tmp_path):
    """HCLoader writes its two POS-less default compounding rules only when a project has no
    compound rule and NoDefaultCompounding is unset (HCLoader.cs 248-250); the importer sets
    the flag, so the projection of a compound-free grammar holds none."""
    import hc_rich_grammar as rich
    from flexicon.importers.hermitcrab import ImportHermitCrabGrammar
    _need_fpc()
    gxml = rich.write(tmp_path, rich.tree(), "grammar.xml")
    report = ImportHermitCrabGrammar(gxml, live_runtime, "Fx12NoCompound")
    ours = str(tmp_path / "ours.xml")
    _project_with_hc(report["project"], ours, "Fx12NoCompound")
    assert ours_count(ours) == 0
