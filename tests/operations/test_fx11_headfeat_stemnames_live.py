#
#   test_fx11_headfeat_stemnames_live.py
#
#   LIVE test: import grammars that carry head features and stem names into
#   new FLEx projects, read the objects back from the saved project (a fresh
#   read-only open), project the result with hc-project (HCLoader) and hold
#   the head-feature / stem-name slice of that projection to grammar.xml
#   (tools/hcxml_slice_diff.py). Two fpc grammars per construct where fpc has
#   them, plus one synthetic grammar that reaches the places no importable fpc
#   grammar does (inflectional-affix and subrule structures, complex feature,
#   stem names on an entry's allomorph and a rule). No FieldWorks witness
#   exists for any of them: the slice check says the projection equals
#   grammar.xml, not that FieldWorks agrees (docs/HERMITCRAB_IMPORT.md).
#
#   Needs FLEXICON_LCM_DIR, FPC_DIR, HC_PROJECT_DLL; with FLEXLIBS_REQUIRE_LIVE=1
#   a missing piece FAILS instead of skipping.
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

# head feature structures on rules and entries (and a feature system): two grammars
HEAD_CASES = [
    "edge-cases/feature-gating-breadth",
    "edge-cases/chained-output-feature-override-loss",
]
# stem names, on an allomorph and as a rule's required stem name: one fpc grammar is importable
STEM_CASES = [
    "edge-cases/stem-name-restricted-root-allomorph",
]


def _read_back(name, model):
    """Open the saved project read-only and count what the model says it holds."""
    from flexicon import FLExProject
    project = FLExProject()
    project.OpenProject(name, writeEnabled=False)
    try:
        feats = list(project.InflectionFeatures.FeatureGetAll())
        assert len(feats) == len(model.head_features)
        stem_names = []
        for pos in project.POS.GetAll():
            stem_names.extend(project.POS.GetStemNames(pos))
        assert sorted(project.POS.GetStemNameText(s) for s in stem_names) == \
            sorted(s.name for s in model.stem_names)
        regions = {project.POS.GetStemNameText(s): project.POS.GetStemNameRegionCount(s)
                   for s in stem_names}
        assert regions == {s.name: len(s.regions) for s in model.stem_names}
        # structures: how many entries'/rules' MSAs carry one
        stem_structs = deriv_from = deriv_to = infl = stem_names_on_allos = from_sn = 0
        for entry in project.LexEntry.GetAll():
            for allo in project.Allomorphs.GetAll(entry):
                if project.Allomorphs.GetStemName(allo) is not None:
                    stem_names_on_allos += 1
            for msa in project.MSA.GetAll(entry):
                cls = msa.ClassName
                if cls == "MoStemMsa" and project.MSA.GetFeatures(msa):
                    stem_structs += 1
                elif cls == "MoDerivAffMsa":
                    deriv_from += bool(project.MSA.GetFeatures(msa, slot="From"))
                    deriv_to += bool(project.MSA.GetFeatures(msa, slot="To"))
                    from_sn += project.MSA.GetDerivFromStemName(msa) is not None
                elif cls == "MoInflAffMsa" and project.MSA.GetFeatures(msa):
                    infl += 1
        return dict(stem=stem_structs, deriv_from=deriv_from, deriv_to=deriv_to, infl=infl,
                    allo_stem_names=stem_names_on_allos, from_stem_name=from_sn)
    finally:
        project.CloseProject()


def _expected(model):
    return dict(
        stem=sum(1 for e in model.entries if e.assigned_head),
        deriv_from=sum(1 for r in model.morph_rules.values() if r.derivational and r.required_head),
        deriv_to=sum(1 for r in model.morph_rules.values() if r.derivational and r.output_head),
        infl=sum(1 for r in model.morph_rules.values() if not r.derivational and r.required_head),
        allo_stem_names=sum(1 for e in model.entries for a in e.allomorphs if a.stem_name),
        from_stem_name=sum(1 for r in model.morph_rules.values() if r.required_stem_name))


def _run(live_runtime, gxml, name, tmp_path):
    from flexicon.importers.hermitcrab import ImportHermitCrabGrammar
    from flexicon.importers.hermitcrab_parse import parse_grammar
    import hcxml_slice_diff
    model = parse_grammar(gxml)
    report = ImportHermitCrabGrammar(gxml, live_runtime, name)
    assert _read_back(name, model) == _expected(model)
    ours = str(tmp_path / "ours.xml")
    _project_with_hc(report["project"], ours, name)
    diff = hcxml_slice_diff.diff_all(gxml, ours)
    assert not diff, "\n".join(diff[:60])
    assert hcxml_slice_diff.count_head(gxml) > 0
    return model


@pytest.mark.live_phase("Project", "create")
@pytest.mark.parametrize("case", HEAD_CASES + STEM_CASES)
def test_fpc_grammar_reads_back_and_projects_like_grammar_xml(live_runtime, case, tmp_path):
    _need_fpc()
    gxml = os.path.join(fx09.FPC_DIR, case, "grammar.xml")
    model = _run(live_runtime, gxml, os.path.basename(case).replace("-", "")[:40], tmp_path)
    if case in STEM_CASES:
        assert model.stem_names and any(a.stem_name for e in model.entries for a in e.allomorphs)
        assert any(r.required_stem_name for r in model.morph_rules.values())
    else:
        assert model.head_features


@pytest.mark.live_phase("Project", "create")
def test_synthetic_grammar_covers_every_mapped_place(live_runtime, tmp_path):
    """Head features and stem names in every place the importer maps (derivational required,
    output and requiredStemName; inflectional required; subrule required; entry assigned;
    allomorph stemName; complex feature nested value)."""
    import hc_head_grammar as hg
    import hc_rich_grammar as rich
    import xml.etree.ElementTree as ET

    def extra(r):
        r.find(".//LexicalEntry/AssignedHeadFeatures").append(ET.fromstring(
            '<FeatureValue feature="hfAgr">%s</FeatureValue>' % hg.fv("hfTense", "hsPres")))
    gxml = rich.write(tmp_path, hg.with_head(extra), "grammar.xml")
    _need_fpc()
    model = _run(live_runtime, gxml, "Fx11Synthetic", tmp_path)
    exp = _expected(model)
    assert all(v >= 1 for v in exp.values()), exp           # every place is exercised
