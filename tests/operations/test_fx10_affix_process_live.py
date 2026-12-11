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


def _ctx_sig(project, c):
    """A read-back context as ("seg", representation) / ("nc", name) / ("bdry", name)."""
    from flexicon.code.Shared.rule_patterns import Seg, NC, Boundary
    if isinstance(c, Seg):
        return ("seg", project.Phonemes.GetRepresentation(c.phoneme))
    if isinstance(c, NC):
        return ("nc", project.NaturalClasses.GetName(c.natural_class))
    if isinstance(c, Boundary):
        return ("bdry", c.marker)
    return ("none",)


def _read_signature(project, g):
    from flexicon.code.Shared.affix_process_spec import (
        AnyPart, IterationPart, CopyInput, InsertPhones, InsertNC, ModifyInput)
    ins = []
    for part in g["input"]:
        if isinstance(part, AnyPart):
            ins.append(("any",))
        elif isinstance(part, IterationPart):
            ins.append(("iter", _ctx_sig(project, part.element), part.minimum, part.maximum))
        elif isinstance(part, list):
            ins.append(("seq", tuple(_ctx_sig(project, c) for c in part)))
        else:
            ins.append(("ctx", _ctx_sig(project, part)))
    outs = []
    for a in g["output"]:
        if isinstance(a, CopyInput):
            outs.append(("copy", a.index))
        elif isinstance(a, ModifyInput):
            outs.append(("modify", a.index, project.NaturalClasses.GetName(a.natural_class)))
        elif isinstance(a, InsertNC):
            outs.append(("insertnc", project.NaturalClasses.GetName(a.natural_class)))
        elif isinstance(a, InsertPhones):
            outs.append(("insert", tuple(_ctx_sig(project, _as_seg(x)) for x in a.items)))
        else:
            outs.append(("other", type(a).__name__))
    return (tuple(ins), tuple(outs))


def _as_seg(item):
    """An inserted item is a Boundary or a bare phoneme; give the phoneme a Seg."""
    from flexicon.code.Shared.rule_patterns import Seg, Boundary
    return item if isinstance(item, Boundary) else Seg(item)


def _want_signature(proc, model):
    reps = {ph.id: ph.representations[0] for ph in model.phonemes}
    ncs = {c.id: c.name for c in list(model.seg_classes) + list(model.feat_classes)}

    def ctx(c):
        if c.kind == "seg":
            return ("seg", reps[c.seg])
        if c.kind == "bdry":
            return ("bdry", "+")
        return ("nc", ncs[c.nc])
    ins = []
    for x in proc.inputs:
        if x.kind == "any":
            ins.append(("any",))
        elif x.kind == "ctx":
            ins.append(("ctx", ctx(x.items[0])))
        elif x.kind == "seq":
            ins.append(("seq", tuple(ctx(c) for c in x.items)))
        else:
            ins.append(("iter", ctx(x.items[0]), x.min, x.max))
    outs = []
    for a in proc.outputs:
        if a.kind == "copy":
            outs.append(("copy", a.index))
        elif a.kind == "modify":
            outs.append(("modify", a.index, ncs[a.nc]))
        elif a.kind == "insertnc":
            outs.append(("insertnc", ncs[a.nc]))
        else:
            outs.append(("insert", tuple(("bdry", "+") if k == "bdry" else ("seg", reps[v])
                                          for k, v in a.items)))
    return (tuple(ins), tuple(outs))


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
        # Read the content back, not just the counts: each part's kind and contexts, each action's
        # kind, target index, class and inserted text, as text the grammar.xml model also yields.
        got_sigs = sorted(repr(_read_signature(project, g)) for g in got)
    finally:
        project.CloseProject()
    want_sigs = sorted(repr(_want_signature(w, model)) for w in want)
    assert len(got) == len(want)
    assert got_sigs == want_sigs

    ours = str(tmp_path / "ours.xml")
    _project_with_hc(report["project"], ours, name)
    diff = hcxml_slice_diff.diff(gxml, ours)
    assert not diff, "\n".join(diff[:60])
    assert hcxml_slice_diff.count(gxml) == len(want)
