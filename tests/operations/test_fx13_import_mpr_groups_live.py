#
#   test_fx13_import_mpr_groups_live.py
#
#   LIVE test: import grammars whose MPR features come in HCLoader's three groups into
#   new FLEx projects, read the authored FieldWorks objects back from the saved project
#   (inflection classes under their part of speech, the variant types of the project,
#   the classes of entries and affix allomorphs), project the result with hc-project
#   (HCLoader) and hold the MPR slice (groups and use sites) of that projection to
#   grammar.xml (tools/hcxml_slice_diff.py). Two fpc grammars per construct where fpc
#   has them. No FieldWorks witness has a feature in the inflClasses group: the slice
#   check says the projection equals grammar.xml, not that FieldWorks agrees
#   (docs/HERMITCRAB_IMPORT.md).
#
#   Needs FLEXICON_LCM_DIR, FPC_DIR, HC_PROJECT_DLL; with FLEXLIBS_REQUIRE_LIVE=1 a
#   missing piece FAILS instead of skipping. The tests write only under tmp_path.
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

# construct -> importable fpc grammars that have it
CASES = {
    "entry inflection class": ["stress/edge-cases/inflection-class-allomorph-density",
                               "edge-cases/excluded-classes-any-of"],
    "affix allomorph classes (inflectional)": ["stress/edge-cases/inflection-class-allomorph-density"],
    "phonological rule and derivational classes": ["edge-cases/excluded-classes-any-of",
                                                   "edge-cases/cross-stem-material-determination"],
    "compound output class": ["edge-cases/compound-output-inflection-class"],
}
ALL_CASES = sorted({g for gs in CASES.values() for g in gs})


def _read_back(name, model):
    """Open the saved project read-only: the classes and variant types are the grammar's, by
    name; each class sits under the part of speech the model chose."""
    from flexicon import FLExProject
    project = FLExProject()
    project.OpenProject(name, writeEnabled=False)
    try:
        want_cls = sorted(t for i, t in model.mpr if model.mpr_kind[i] == "class")
        got = []
        for pos in project.POS.GetAll():
            for ic in project.POS.GetInflectionClasses(pos, recursive=True):
                got.append(project.InflectionFeatures.InflectionClassGetName(ic))
        assert sorted(got) == want_cls
        want_exc = sorted(t for i, t in model.mpr if model.mpr_kind[i] == "exception")
        assert sorted(project.InflectionFeatures.ExceptionFeatureGetName(f)
                      if hasattr(project.InflectionFeatures, "ExceptionFeatureGetName")
                      else str(f.Name.BestAnalysisAlternative.Text)
                      for f in project.InflectionFeatures.ExceptionFeatureGetAll()) == want_exc
        want_types = sorted(t for i, t in model.mpr if model.mpr_kind[i] == "infltype")
        types = sorted(project.Variants.GetTypeName(t) for t in project.Variants.GetAllTypes()
                       if getattr(t, "ClassName", None) == "LexEntryInflType")
        assert types == (want_types or ["Irregular Inflectional Variant", "Past Variant",
                                        "Plural Variant"])
        return len(got)
    finally:
        project.CloseProject()


def _run(live_runtime, gxml, name, tmp_path):
    from flexicon.importers.hermitcrab import ImportHermitCrabGrammar
    from flexicon.importers.hermitcrab_parse import parse_grammar
    import hcxml_slice_diff
    model = parse_grammar(gxml)
    report = ImportHermitCrabGrammar(gxml, live_runtime, name)
    _read_back(name, model)
    ours = str(tmp_path / "ours.xml")
    _project_with_hc(report["project"], ours, name)
    diff = hcxml_slice_diff.diff_all(gxml, ours)
    assert not diff, "\n".join(diff[:60])
    assert hcxml_slice_diff.count_mpr(gxml) == len(model.mpr) > 0
    return model


@pytest.mark.live_phase("Project", "create")
@pytest.mark.parametrize("case", ALL_CASES)
def test_fpc_grammar_reads_back_and_projects_like_grammar_xml(live_runtime, case, tmp_path):
    _need_fpc()
    gxml = os.path.join(fx09.FPC_DIR, case, "grammar.xml")
    _run(live_runtime, gxml, os.path.basename(case).replace("-", "")[:40], tmp_path)


@pytest.mark.live_phase("Project", "create")
def test_every_group_reaches_the_projection_with_its_features(live_runtime, tmp_path):
    """A synthetic grammar with all three groups and use sites of every kind (the type group
    declared only: HCLoader reads a type feature on an entry or rule only through variant entries
    and type slots, which the importer refuses by name)."""
    import hc_rich_grammar as rich
    import test_fx13_hcxml_mpr_slice_diff as sl
    _need_fpc()
    g = sl.grammar()
    root = g
    gxml = rich.write(tmp_path, root, "grammar.xml")
    model = _run(live_runtime, gxml, "Fx13Synthetic", tmp_path)
    assert {k for k in model.mpr_kind.values()} == {"exception", "class", "infltype"}
