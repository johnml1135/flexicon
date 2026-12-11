#
#   test_linux_smoke.py
#
#   Live smoke test for the Linux runtime (CoreCLR + net8 SIL.LCModel).
#
#   Skipped unless FLEXICON_LCM_DIR names a directory built by
#   scripts/linux/publish-lcm.sh. It makes a blank project through raw LCM
#   (CreateCacheWithNewBlankLangProj -- flexicon has no CreateProject yet),
#   then edits it through flexicon's own Operations, saves, reopens and reads
#   the data back from the LCM.
#
#   Platform: Python.NET (CoreCLR, Linux)
#
#   Copyright 2026
#

import os
import sys

import pytest

pytestmark = [
    # Opens a real (self-made, tmp_path) project through the LCM, so it is
    # "live"; the offline gate deselects it and CI runs it explicitly.
    pytest.mark.requires_live_project,
]


@pytest.fixture(autouse=True)
def _require_lcm_dir():
    """
    Skip when the Linux runtime is not set up, except where it is required:
    with FLEXICON_REQUIRE_LINUX_SMOKE=1 (set by the linux-smoke CI job) a
    missing FLEXICON_LCM_DIR fails instead of skipping, so a broken publish
    step cannot turn the job green.
    """
    if sys.platform == "win32":
        pytest.skip("Linux runtime smoke test (Windows uses FieldWorks)")
    if not os.environ.get("FLEXICON_LCM_DIR"):
        if os.environ.get("FLEXICON_REQUIRE_LINUX_SMOKE") == "1":
            pytest.fail("FLEXICON_REQUIRE_LINUX_SMOKE=1 but FLEXICON_LCM_DIR is not set")
        pytest.skip("Linux runtime smoke test: set FLEXICON_LCM_DIR (see docs/LINUX.md)")


def _make_blank_project(projects_dir, name):
    """Create <projects_dir>/<name>/<name>.fwdata via raw LCM; return the path."""
    from SIL.LCModel import LcmCache, LcmSettings, IPhPhonemeSetFactory
    from SIL.LCModel.Infrastructure import NonUndoableUnitOfWorkHelper
    import System

    from flexicon.code import FLExLinuxLCM
    from flexicon.code.headless_ui import HeadlessLcmUI

    folder = os.path.join(projects_dir, name)
    os.makedirs(folder)
    path = os.path.join(folder, name + ".fwdata")
    templates = os.path.join(projects_dir, "..", "Templates")
    os.makedirs(templates, exist_ok=True)
    dirs = FLExLinuxLCM.LinuxLcmDirectories(projects_dir, templates)
    cache = LcmCache.CreateCacheWithNewBlankLangProj(
        FLExLinuxLCM.LinuxProjectId(path), "en", "en", "en", HeadlessLcmUI(), dirs, LcmSettings()
    )
    try:
        # A blank project has no phoneme set; PhonemeOperations.Create needs one.
        def add_phoneme_set():
            pd = cache.LangProject.PhonologicalDataOA
            pd.PhonemeSetsOS.Add(cache.ServiceLocator.GetService(IPhPhonemeSetFactory).Create())

        NonUndoableUnitOfWorkHelper.Do(cache.ActionHandlerAccessor, System.Action(add_phoneme_set))
        from SIL.LCModel import IUndoStackManager

        cache.ServiceLocator.GetService(IUndoStackManager).Save()
    finally:
        cache.Dispose()
    return path


def test_blank_project_edit_save_reopen_read_back(tmp_path, monkeypatch):
    projects = str(tmp_path / "Projects")
    os.makedirs(projects)
    monkeypatch.setenv("FLEXICON_PROJECTS_DIR", projects)

    from flexicon import FLExProject
    from flexicon.code import FLExInit

    FLExInit.FLExInitialize()
    path = _make_blank_project(projects, "SmokeProj")
    assert os.path.getsize(path) > 10_000, "blank project was not saved"

    # Edit through flexicon's own Operations.
    project = FLExProject()
    project.OpenProject(path, writeEnabled=True)
    try:
        phoneme = project.Phonemes.Create("p")
        pos = project.POS.Create("Noun", "n")
        entry = project.LexEntry.Create("kitab")
        assert phoneme is not None and pos is not None and entry is not None
    finally:
        project.CloseProject()

    # Reopen and read back from the LCM (not the objects we just made).
    project = FLExProject()
    project.OpenProject(path, writeEnabled=False)
    try:
        phonemes = [project.Phonemes.GetRepresentation(p) for p in project.Phonemes.GetAll()]
        pos_names = [project.POS.GetName(p) for p in project.POS.GetAll()]
        headwords = [project.LexEntry.GetHeadword(e) for e in project.LexEntry.GetAll()]
    finally:
        project.CloseProject()

    assert "p" in phonemes
    assert "Noun" in pos_names
    assert "kitab" in headwords
