#
#   test_fx09_hermitcrab_import_live.py
#
#   LIVE test: import small real fpc grammars (that already have witnesses)
#   into new FLEx projects with ImportHermitCrabGrammar, read the objects back
#   from the saved project, project the result and the existing witness with
#   fpc's vendored HCLoader tool (hc-project) and compare the normalised HC
#   XML. Also checks that a refused grammar writes nothing.
#
#   Needs: FLEXICON_LCM_DIR (Linux), FPC_DIR (fieldworks-parser-conformance
#   checkout; required, no default) and
#   HC_PROJECT_DLL (built tools/hc-project of the vendor-hcloader branch).
#   With FLEXLIBS_REQUIRE_LIVE=1 a missing piece FAILS instead of skipping.
#
#   Platform: Python.NET
#   Copyright 2026
#

import os
import shutil
import subprocess
import sys
import tempfile

import pytest

pytestmark = pytest.mark.requires_live_project

_REQUIRE_LIVE = os.environ.get("FLEXLIBS_REQUIRE_LIVE") == "1"
FPC_DIR = os.environ.get("FPC_DIR", "")
HC_DLL = os.environ.get("HC_PROJECT_DLL", "")

CASES = [
    "edge-cases/deletion-elsewhere-pair-root-recovery",
    "edge-cases/adhoc-prohibition-whynot",
    "edge-cases/alpha-variable-name-collision",
    "edge-cases/class-to-class-voicing-pair-rule",
    "edge-cases/deep-optional-affix-nesting",
]


def _no_runtime(reason):
    if _REQUIRE_LIVE:
        pytest.fail("FLEXLIBS_REQUIRE_LIVE=1 but %s" % reason)
    pytest.skip(reason)


@pytest.fixture
def live_runtime(tmp_path, monkeypatch):
    projects = tmp_path / "Projects"
    projects.mkdir()
    if sys.platform != "win32":
        if not os.environ.get("FLEXICON_LCM_DIR"):
            _no_runtime("set FLEXICON_LCM_DIR (docs/LINUX.md)")
        monkeypatch.setenv("FLEXICON_PROJECTS_DIR", str(projects))
    from flexicon.code import FLExInit
    try:
        FLExInit.FLExInitialize()
    except Exception as e:
        _no_runtime("FLExInitialize failed: %s" % e)
    return str(projects)


def _project_with_hc(fwdata, out_xml, name):
    """Project a .fwdata with hc-project (on a copy, it writes lock files)."""
    tmp = tempfile.mkdtemp()
    try:
        src = os.path.dirname(fwdata)
        dst = os.path.join(tmp, "p")
        shutil.copytree(src, dst)
        env = dict(os.environ, DOTNET_ROLL_FORWARD="Major")
        r = subprocess.run(
            ["dotnet", HC_DLL, "project", os.path.join(dst, os.path.basename(fwdata)),
             out_xml, "--name", name], capture_output=True, text=True, env=env)
        assert r.returncode == 0, r.stdout + r.stderr
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _need_fpc():
    if not HC_DLL or not os.path.exists(HC_DLL):
        _no_runtime("set HC_PROJECT_DLL to the built hc-project HcProject.dll")
    if not os.path.isdir(FPC_DIR):
        _no_runtime("set FPC_DIR to a fieldworks-parser-conformance checkout")


@pytest.mark.live_phase("Project", "create")
@pytest.mark.parametrize("case", CASES)
def test_import_projects_like_the_witness(live_runtime, case, tmp_path):
    _need_fpc()
    from flexicon import FLExProject
    from flexicon.importers.hermitcrab import ImportHermitCrabGrammar
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
    import hcxml_norm_diff

    gdir = os.path.join(FPC_DIR, case)
    name = os.path.basename(case).replace("-", "")[:40]
    from flexicon.importers.hermitcrab_parse import parse_grammar
    model = parse_grammar(os.path.join(gdir, "grammar.xml"))   # the grammar's own numbers
    report = ImportHermitCrabGrammar(os.path.join(gdir, "grammar.xml"), live_runtime, name)
    assert os.path.exists(report["project"])
    assert report["counts"].get("PhPhoneme", 0) >= 1

    # Read back from the saved project (a fresh open, not the objects we wrote).
    project = FLExProject()
    project.OpenProject(name, writeEnabled=False)
    try:
        # Compared with the grammar.xml, not with the importer's own bookkeeping.
        assert len(list(project.Phonemes.GetAll())) == len(model.phonemes)
        assert len(list(project.LexEntry.GetAll())) == len(model.entries) + len(model.morph_rules)
        assert len(list(project.NaturalClasses.GetAll())) == \
            len(model.seg_classes) + len(model.feat_classes)
    finally:
        project.CloseProject()

    ours = str(tmp_path / "ours.xml")
    theirs = str(tmp_path / "witness.xml")
    _project_with_hc(report["project"], ours, name)
    _project_with_hc(os.path.join(gdir, "fieldworks", "project.fwdata"), theirs, name)
    diff = hcxml_norm_diff.diff(theirs, ours)
    assert not diff, "\n".join(diff[:60])


@pytest.mark.live_phase("Project", "create")
def test_refused_grammar_writes_no_project(live_runtime):
    _need_fpc()
    from flexicon.importers.hermitcrab import ImportHermitCrabGrammar
    from flexicon.importers.hermitcrab_parse import HermitCrabImportRefusal
    grammar = os.path.join(FPC_DIR, "edge-cases/deletion-cells-cascade/grammar.xml")
    with pytest.raises(HermitCrabImportRefusal) as e:
        ImportHermitCrabGrammar(grammar, live_runtime, "ShouldNotExist")
    assert "MetathesisRule" in str(e.value)
    assert not os.path.exists(os.path.join(live_runtime, "ShouldNotExist"))


@pytest.mark.live_phase("Project", "create")
def test_failed_write_removes_the_half_made_project(live_runtime, monkeypatch):
    _need_fpc()
    from flexicon.importers import hermitcrab
    grammar = os.path.join(FPC_DIR, "edge-cases/deletion-elsewhere-pair-root-recovery/grammar.xml")

    def boom(self):
        raise RuntimeError("injected failure")
    monkeypatch.setattr(hermitcrab._Importer, "build_entries", boom)
    with pytest.raises(RuntimeError):
        hermitcrab.ImportHermitCrabGrammar(grammar, live_runtime, "HalfMade")
    assert not os.path.exists(os.path.join(live_runtime, "HalfMade"))
