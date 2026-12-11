#
#   test_create_project_live.py
#
#   LIVE test for the project-creation slice: create a blank project, make
#   sure it has a phoneme set and both boundary markers, set parser
#   parameters, save, reopen and read everything back from the LCM.
#
#   Needs a live LCM runtime and skips without one:
#     * Linux:   FLEXICON_LCM_DIR set to a directory built by
#                scripts/linux/publish-lcm.sh (see docs/LINUX.md).
#     * Windows: a FieldWorks 9 install that FLExInitialize() can find.
#   With FLEXLIBS_REQUIRE_LIVE=1 a missing runtime FAILS instead of skipping.
#
#   The project is created in a pytest tmp dir, so it never touches the Target
#   or Sena 3 projects. Everything asserted after the reopen is read back from
#   the LCM, not from objects handed to the writer.
#
#   Platform: Python.NET (Windows .NET Framework, or Linux CoreCLR)
#
#   Copyright 2026
#

import os
import sys

import pytest

pytestmark = pytest.mark.requires_live_project

_REQUIRE_LIVE = os.environ.get("FLEXLIBS_REQUIRE_LIVE") == "1"


def _no_runtime(reason):
    if _REQUIRE_LIVE:
        pytest.fail("FLEXLIBS_REQUIRE_LIVE=1 but no live LCM runtime: " + reason)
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
    except Exception as e:  # no FieldWorks / no runtime
        _no_runtime("FLExInitialize failed: %s" % e)
    return str(projects)


@pytest.mark.live_phase("FLExProject", "write")
def test_create_seed_parameters_save_reopen_read_back(live_runtime):
    from flexicon import FLExProject
    from flexicon.code.exceptions import FP_ProjectExistsError

    projects = live_runtime
    path = os.path.join(projects, "CreateLive", "CreateLive.fwdata")

    project = FLExProject.CreateProject(
        "CreateLive", projects, vernacular_ws="fr", analysis_ws="en"
    )
    try:
        assert project.writeEnabled is True
        assert os.path.getsize(path) > 10_000, "project was not saved to disk"

        # Seeded by CreateProject, idempotent when asked again; matches
        # FieldWorks' template (NewLangProj.fwdata 5655: "Main phoneme set").
        phoneme_set = project.Phonemes.EnsurePhonemeSet()
        from SIL.LCModel.Core.KernelInterfaces import ITsString

        assert ITsString(phoneme_set.Name.BestAnalysisAlternative).Text == "Main phoneme set"
        assert ITsString(phoneme_set.Description.BestAnalysisAlternative).Text == "Main phoneme set"
        assert project.ParserParameters.GetParameters()["XAmple"]["MaxAnalysesToReturn"] == 10
        assert project.Phonemes.EnsurePhonemeSet() == phoneme_set
        markers = project.Phonemes.EnsureBoundaryMarkers()
        assert set(markers) == {"morpheme", "word"}
        assert len(project.Phonemes.GetBoundaryMarkers()) == 2

        # Create works on what used to be a blank project.
        phoneme = project.Phonemes.Create("p")

        project.ParserParameters.SetParameters(
            hc={"MaxRoots": 3, "NoDefaultCompounding": True, "Strata": "r1 r2"},
            xample={"MaxAnalysesToReturn": 5},
            active_parser="HC",
        )
    finally:
        project.CloseProject()

    # Never overwrite.
    with pytest.raises(FP_ProjectExistsError):
        FLExProject.CreateProject("CreateLive", projects)

    # Reopen read-only and read back from the LCM.
    reopened = FLExProject()
    reopened.OpenProject(path, writeEnabled=False)
    try:
        reps = sorted(
            reopened.Phonemes.GetBoundaryMarkerRepresentation(m)
            for m in reopened.Phonemes.GetBoundaryMarkers()
        )
        assert reps == ["#", "+"]
        from SIL.LCModel.Core.KernelInterfaces import ITsString

        descs = sorted(
            ITsString(m.Description.BestAnalysisAlternative).Text
            for m in reopened.Phonemes.GetBoundaryMarkers()
        )
        assert descs == ["Morpheme boundary", "Word boundary"]

        from SIL.LCModel import LangProjectTags

        guids = {m.Guid for m in reopened.Phonemes.GetBoundaryMarkers()}
        assert guids == {
            LangProjectTags.kguidPhRuleMorphBdry,
            LangProjectTags.kguidPhRuleWordBdry,
        }

        assert [
            reopened.Phonemes.GetRepresentation(p) for p in reopened.Phonemes.GetAll()
        ] == ["p"]

        params = reopened.ParserParameters.GetParameters()
        assert params["HC"]["MaxRoots"] == 3
        assert params["HC"]["NoDefaultCompounding"] is True
        assert params["HC"]["Strata"] == "r1 r2"
        assert params["HC"]["NotOnClitics"] is True  # untouched default kept
        assert params["XAmple"]["MaxAnalysesToReturn"] == 5
        assert params["ActiveParser"] == "HC"
    finally:
        reopened.CloseProject()
