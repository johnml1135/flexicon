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


def _read_back(name, model):
    """Open the saved project read-only; every compound rule's content, as the model says."""
    from flexicon import FLExProject
    project = FLExProject()
    project.OpenProject(name, writeEnabled=False)
    try:
        rules = project.MorphRules
        got = []
        for r in rules.GetAllCompoundRules():
            kind = "exo" if not r.is_endo_compound else "endo"
            info = {w: rules.GetCompoundMsaInfo(r, w) for w in ("left", "right", "result")}
            nm = lambda i: (None if i["part_of_speech"] is None  # noqa: E731
                            else project.POS.GetName(i["part_of_speech"]))
            prod = lambda objs: sorted(project.InflectionFeatures.ExceptionFeatureGetName(o)  # noqa: E731
                                       for o in objs)
            hl = rules.GetHeadLast(r) if kind == "endo" else None
            head = rules.GetHeadProdRestrictions(r)
            non = rules.GetNonHeadProdRestrictions(r)
            got.append((rules.GetName(r), kind, hl, nm(info["left"]), nm(info["right"]),
                        nm(info["result"]), prod(head), prod(non), rules.IsDisabled(r),
                        rules.GetLinker(r)))
        pos = dict(model.pos)
        mpr = dict(model.mpr)
        want = []
        for c in model.compound_rules:
            if c.exo:
                head_mpr, non_mpr = c.right_mpr, c.left_mpr
            elif c.head_last:
                head_mpr, non_mpr = c.right_mpr, c.left_mpr
            else:
                head_mpr, non_mpr = c.left_mpr, c.right_mpr
            want.append((c.name, "exo" if c.exo else "endo", None if c.exo else c.head_last,
                         pos.get(c.left_pos), pos.get(c.right_pos), pos.get(c.result_pos),
                         sorted(mpr[x] for x in head_mpr), sorted(mpr[x] for x in non_mpr),
                         not c.active, None))
        assert sorted(got, key=repr) == sorted(want, key=repr)
        hc = project.ParserParameters.GetParameters()
        assert hc["HC"]["NoDefaultCompounding"] is True
        caps = sorted(hc["CompoundRules"].values())
        assert caps == sorted(c.max_apps for c in model.compound_rules if c.max_apps != 1)
        return len(got)
    finally:
        project.CloseProject()


def _run(live_runtime, gxml, name, tmp_path):
    from flexicon.importers.hermitcrab import ImportHermitCrabGrammar
    from flexicon.importers.hermitcrab_parse import parse_grammar
    import hcxml_slice_diff
    model = parse_grammar(gxml)
    report = ImportHermitCrabGrammar(gxml, live_runtime, name)
    assert _read_back(name, model) == len(model.compound_rules) > 0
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
