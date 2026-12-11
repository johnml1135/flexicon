#
#   test_fx07_head_features_stem_names_live.py
#
#   LIVE test for head features and stem names: create a blank project,
#   build a feature system, a stem name with two regions, a stem allomorph
#   using it, a stem MSA with head features, an inflectional affix MSA and
#   affix allomorph with head features and a default inflection class; save,
#   reopen read-only and read everything back from the LCM.
#
#   Needs a live LCM runtime and skips without one (Linux: FLEXICON_LCM_DIR,
#   see docs/LINUX.md). With FLEXLIBS_REQUIRE_LIVE=1 a missing runtime FAILS.
#   Runs in a pytest tmp dir; never touches the Target or Sena 3 projects.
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
    except Exception as e:
        _no_runtime("FLExInitialize failed: %s" % e)
    return str(projects)


def _get(project, guid):
    from flexicon import cast_to_concrete

    return cast_to_concrete(project.project.ServiceLocator.ObjectRepository.GetObject(guid))


def _label(ms, ws):
    from SIL.LCModel.Core.KernelInterfaces import ITsString

    return ITsString(ms.get_String(ws)).Text


@pytest.mark.live_phase("POSOperations", "write")
def test_feature_system_stem_names_and_head_features_round_trip(live_runtime):
    from flexicon import FLExProject

    projects = live_runtime
    path = os.path.join(projects, "Fx07Live", "Fx07Live.fwdata")

    project = FLExProject.CreateProject("Fx07Live", projects)
    try:
        feats = project.InflectionFeatures
        tense, (past, pres) = feats.CreateClosedFeatureWithValues(
            "tense", "tns", [("past", "pst"), ("present", "prs")]
        )
        number, (sg, pl) = feats.CreateClosedFeatureWithValues(
            "number", "num", [("singular", "sg"), ("plural", "pl")]
        )
        tg, pastg, presg = str(tense.Guid), str(past.Guid), str(pres.Guid)
        ng, plg = str(number.Guid), str(pl.Guid)

        verb = project.POS.Create("Verb", "V")
        verb_guid = verb.Guid

        # Two-region stem name; the second region is added afterwards.
        sn = project.POS.CreateStemName(verb, "short", "sh", regions=[{tg: pastg}])
        project.POS.AddStemNameRegion(sn, {tg: presg})
        sn_guid = sn.Guid

        # A second stem name, renamed, then deleted.
        doomed = project.POS.CreateStemName(verb, "doomed", regions=[{tg: pastg}])
        project.POS.SetStemNameText(doomed, "doomed2")
        project.POS.DeleteStemName(doomed)

        # Default inflection class.
        ic = feats.InflectionClassCreate("Class1", pos=verb)
        project.POS.SetDefaultInflectionClass(verb, ic)
        ic_guid = ic.Guid

        # Stem entry: stem allomorph with the stem name, stem MSA with head features.
        stem = project.LexEntry.Create("run")
        stem_guid = stem.Guid
        sense = stem.SensesOS[0]
        msa = project.MSA.CreateStem(sense, verb)
        project.MSA.SetStemFeatures(msa, {ng: plg})
        stem_allo = stem.LexemeFormOA
        project.Allomorphs.SetStemName(stem_allo, sn)

        # Inflectional suffix: affix MSA with inflection features, allomorph
        # requiring a head feature.
        suffix = project.LexEntry.Create("-s", morph_type_name="suffix")
        suffix_guid = suffix.Guid
        imsa = project.MSA.CreateInflAff(suffix.SensesOS[0], verb)
        project.MSA.SetInflAffFeatures(imsa, {tg: presg})
        project.Allomorphs.SetRequiredFeatures(suffix.LexemeFormOA, {ng: plg})
    finally:
        project.CloseProject()

    reopened = FLExProject()
    reopened.OpenProject(path, writeEnabled=False)
    try:
        ws = reopened.project.DefaultAnalWs
        verb2 = _get(reopened, verb_guid)
        names = {_label(s.Name, ws): s for s in verb2.StemNamesOC}
        assert set(names) == {"short"}, "deleted stem name must be gone"
        short = names["short"]
        assert short.Guid == sn_guid
        assert _label(short.Abbreviation, ws) == "sh"
        regions = reopened.POS.GetStemNameRegions(short)
        assert sorted(r[tg] for r in regions) == sorted([pastg, presg])
        assert reopened.POS.GetStemNameRegionCount(short) == 2, "no leftover empty region"

        assert verb2.DefaultInflectionClassRA.Guid == ic_guid
        assert reopened.POS.GetDefaultInflectionClass(verb2).Guid == ic_guid

        stem2 = _get(reopened, stem_guid)
        assert reopened.MSA.GetStemFeatures(stem2.SensesOS[0]) == {ng: plg}
        assert reopened.Allomorphs.GetStemName(stem2.LexemeFormOA).Guid == sn_guid

        suffix2 = _get(reopened, suffix_guid)
        assert reopened.MSA.GetInflAffFeatures(suffix2.SensesOS[0]) == {tg: presg}
        assert reopened.Allomorphs.GetRequiredFeatures(suffix2.LexemeFormOA) == {ng: plg}
    finally:
        reopened.CloseProject()
