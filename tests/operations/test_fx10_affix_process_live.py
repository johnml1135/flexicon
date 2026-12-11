#
#   test_fx10_affix_process_live.py
#
#   LIVE test: import fpc grammars that carry affix processes into new FLEx
#   projects, then check (1) the saved project holds MoAffixProcess
#   allomorphs whose input parts and output actions read back (through
#   AllomorphOperations.GetAffixProcess) with the counts and kinds the
#   grammar.xml states, and (2) HCLoader's projection of the project has the
#   same process subrules as grammar.xml (tools/hcxml_slice_diff.py).
#
#   None of these grammars has a FieldWorks witness, so the whole-projection
#   comparison of test_fx09_hermitcrab_import_live.py is not available; the
#   slice comparison is strict on the process input and output only (see its
#   header and docs/HERMITCRAB_IMPORT.md).
#
#   Needs the same environment as test_fx09_hermitcrab_import_live.py.
#
#   Platform: Python.NET
#   Copyright 2026
#

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import test_fx09_hermitcrab_import_live as fx09  # noqa: E402
from test_fx09_hermitcrab_import_live import live_runtime, _need_fpc, _project_with_hc  # noqa: E402,F401

pytestmark = pytest.mark.requires_live_project

CASES = [
    "edge-cases/nullable-copy-partition-ltr",
    "edge-cases/affix-optional-parts-late-mismatch",
    "edge-cases/syncope-redup-optional-vowel-lattice",
]


@pytest.mark.live_phase("Project", "create")
@pytest.mark.parametrize("case", CASES)
def test_process_import_reads_back_and_projects_like_grammar_xml(live_runtime, case, tmp_path):
    _need_fpc()
    from flexicon import FLExProject
    from flexicon.importers.hermitcrab import ImportHermitCrabGrammar
    from flexicon.importers.hermitcrab_parse import parse_grammar
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
    import hcxml_slice_diff

    gxml = os.path.join(fx09.FPC_DIR, case, "grammar.xml")
    name = os.path.basename(case).replace("-", "")[:40]
    model = parse_grammar(gxml)
    want = [s.process for r in model.morph_rules.values() for s in r.subrules if s.process]
    assert want, "the grammar has no process subrule"
    report = ImportHermitCrabGrammar(gxml, live_runtime, name)

    project = FLExProject()
    project.OpenProject(name, writeEnabled=False)
    try:
        got = []
        for entry in project.LexEntry.GetAll():
            for a in project.Allomorphs.GetAll(entry):
                if getattr(a, "class_type", "") == "MoAffixProcess" or \
                        getattr(a.object if hasattr(a, "object") else a, "ClassName", "") == "MoAffixProcess":
                    obj = a.object if hasattr(a, "object") else a
                    got.append(project.Allomorphs.GetAffixProcess(obj))
    finally:
        project.CloseProject()
    assert len(got) == len(want)
    assert sorted((len(g["input"]), len(g["output"])) for g in got) == \
        sorted((len(w.inputs), len(w.outputs)) for w in want)

    ours = str(tmp_path / "ours.xml")
    _project_with_hc(report["project"], ours, name)
    diff = hcxml_slice_diff.diff(gxml, ours)
    assert not diff, "\n".join(diff[:60])
    assert hcxml_slice_diff.count(gxml) == len(want)
