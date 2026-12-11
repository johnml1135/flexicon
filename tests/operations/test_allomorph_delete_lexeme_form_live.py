#
#   test_allomorph_delete_lexeme_form_live.py
#
#   LIVE test: AllomorphOperations.Delete on an entry's lexeme form that has
#   alternates promotes the first alternate and removes the deleted form
#   without LcmObjectDeletedException.
#   Blank project. With FLEXLIBS_REQUIRE_LIVE=1 a missing runtime FAILS.
#
#   Platform: Python.NET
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
    except Exception as e:
        _no_runtime("FLExInitialize failed: %s" % e)
    return str(projects)


@pytest.mark.live_phase("Allomorph", "delete")
def test_delete_lexeme_form_with_alternates_promotes_first(live_runtime):
    from flexicon import FLExProject

    project = FLExProject.CreateProject("DelLexLive", live_runtime)
    try:
        ops = project.Allomorphs
        entry = project.LexEntry.Create("walk", "stem")
        alt1 = ops.Create(entry, "walked", morphType="stem")
        alt2 = ops.Create(entry, "walking", morphType="stem")
        lexeme_hvo = int(entry.LexemeFormOA.Hvo)
        alt1_hvo, alt2_hvo = int(alt1.Hvo), int(alt2.Hvo)

        ops.Delete(entry.LexemeFormOA)

        assert int(entry.LexemeFormOA.Hvo) == alt1_hvo
        assert [int(a.Hvo) for a in entry.AlternateFormsOS] == [alt2_hvo]
        assert ops.GetForm(entry.LexemeFormOA) == "walked"
    finally:
        project.CloseProject()


@pytest.mark.live_phase("Allomorph", "delete")
def test_delete_process_lexeme_form_with_alternates_removes_pool_members(live_runtime):
    """Deleting a MoAffixProcess lexeme form that has an alternate promotes the
    alternate, removes the process and the contexts it parked in ContextsOS,
    and leaves the other entry's pool members alone."""
    from flexicon import FLExProject, Seg, AnyPart, CopyInput

    project = FLExProject.CreateProject("DelLexProcLive", live_runtime)
    try:
        project.Phonemes.EnsurePhonemeSet()
        project.Phonemes.EnsureBoundaryMarkers()
        t = project.Phonemes.Create("t")
        a = project.Phonemes.Create("a")
        ops = project.Allomorphs
        pool = project.lp.PhonologicalDataOA.ContextsOS

        entry = project.LexEntry.Create("redup", "prefix")
        # alternate 1: a process with two parked sequence members
        proc = ops.CreateAffixProcess(
            entry, [[Seg(t), Seg(a)]], [CopyInput(0)], morphType="prefix")
        other = project.LexEntry.Create("other", "prefix")
        other_proc = ops.CreateAffixProcess(
            other, [[Seg(t), Seg(a)]], [CopyInput(0)], morphType="prefix")
        assert pool.Count == 4

        lexeme_hvo = int(entry.LexemeFormOA.Hvo)
        proc_hvo = int(proc.Hvo)
        # promote the process to be the lexeme form, with a plain alternate
        ops.Delete(entry.LexemeFormOA)
        assert int(entry.LexemeFormOA.Hvo) == proc_hvo
        plain = ops.Create(entry, "re", morphType="prefix")
        assert entry.AlternateFormsOS.Count == 1

        ops.Delete(entry.LexemeFormOA)      # the process, with an alternate
        assert int(entry.LexemeFormOA.Hvo) == int(plain.Hvo)
        assert entry.AlternateFormsOS.Count == 0
        assert pool.Count == 2              # only the other entry's members
        assert other_proc.InputOS.Count == 1
    finally:
        project.CloseProject()
