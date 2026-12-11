#
#   test_fx06_compound_rules_live.py
#
#   LIVE test for compound-rule authoring: create a blank project, build an
#   endocentric rule (head left, linker, production restrictions, result
#   inflection class) and an exocentric rule, save, reopen and read back
#   every field from the LCM; then delete one rule.
#
#   Runs on Linux with FLEXICON_LCM_DIR set, or Windows with FieldWorks.
#   With FLEXLIBS_REQUIRE_LIVE=1 a missing runtime FAILS instead of skipping.
#
#   Platform: Python.NET
#   Copyright 2026
#

import os
import sys

import pytest

pytestmark = pytest.mark.requires_live_project

# FieldWorks' "infixing interfix" morph type (MorphTypeSwapLogic.cs).
INFIXING_INTERFIX = "18d9b1c3-b5b6-4c07-b92c-2fe1d2281bd4"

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


@pytest.mark.live_phase("MorphRule", "add")
def test_endo_and_exo_rules_round_trip_through_save_and_reopen(live_runtime):
    from flexicon import FLExProject
    from flexicon import CLEAR
    from flexicon.code.FLExProject import FP_ParameterError

    projects = live_runtime
    path = os.path.join(projects, "Fx06Live", "Fx06Live.fwdata")
    project = FLExProject.CreateProject("Fx06Live", projects)
    try:
        noun = project.POS.Create("Noun", "N")
        verb = project.POS.Create("Verb", "V")
        icl = project.InflectionFeatures.InflectionClassCreate("Class1", noun)
        irr = project.InflectionFeatures.ExceptionFeatureCreate("irregular", "irr")
        reg = project.InflectionFeatures.ExceptionFeatureCreate("regular", "reg")
        rules = project.MorphRules

        endo = rules.CreateCompoundRule(
            "TEST_FX06_endo", head_last=False, left_pos=noun, right_pos=verb,
            result_pos=noun, linker="o", description="endocentric",
            head_prod_restrictions=[irr], nonhead_prod_restrictions=["regular"])
        rules.SetCompoundMsa(endo, "result", inflection_class=icl)
        exo = rules.CreateCompoundRule(
            "TEST_FX06_exo", endocentric=False, left_pos=verb, right_pos=noun,
            result_pos=verb, linker="u", head_prod_restrictions=[reg])
        rules.SetDisabled(exo, True)
        gone = rules.CreateCompoundRule("TEST_FX06_gone")
        endo_guid, exo_guid, gone_guid = endo.Guid, exo.Guid, gone.Guid
        noun_guid, verb_guid, icl_guid = noun.Guid, verb.Guid, icl.Guid
        irr_guid, reg_guid = irr.Guid, reg.Guid
    finally:
        project.CloseProject()

    reopened = FLExProject()
    reopened.OpenProject(path, writeEnabled=True)
    try:
        rules = reopened.MorphRules
        by_guid = {r.Guid: r for r in rules.GetAllCompoundRules()}
        assert set(by_guid) == {endo_guid, exo_guid, gone_guid}

        e = by_guid[endo_guid]
        assert e.ClassName == "MoEndoCompound"
        assert rules.GetHeadLast(e) is False
        assert rules.GetLinker(e) == "o"
        left = rules.GetCompoundMsaInfo(e, "left")
        right = rules.GetCompoundMsaInfo(e, "right")
        result = rules.GetCompoundMsaInfo(e, "result")
        assert left["part_of_speech"].Guid == noun_guid
        assert right["part_of_speech"].Guid == verb_guid
        assert result["part_of_speech"].Guid == noun_guid
        assert result["inflection_class"].Guid == icl_guid
        # head is the left member when HeadLast is False
        assert [f.Guid for f in left["prod_restrictions"]] == [irr_guid]
        assert [f.Guid for f in right["prod_restrictions"]] == [reg_guid]
        assert [f.Guid for f in rules.GetHeadProdRestrictions(e)] == [irr_guid]
        assert [f.Guid for f in rules.GetNonHeadProdRestrictions(e)] == [reg_guid]
        assert rules.IsDisabled(e) is False

        x = by_guid[exo_guid]
        assert x.ClassName == "MoExoCompound"
        assert rules.GetLinker(x) == "u"
        assert rules.GetCompoundMsa(x, "result").PartOfSpeechRA.Guid == verb_guid
        assert rules.GetCompoundMsaInfo(x, "left")["part_of_speech"].Guid == verb_guid
        assert rules.GetCompoundMsaInfo(x, "right")["part_of_speech"].Guid == noun_guid
        # exocentric head is the right-hand member
        assert [f.Guid for f in rules.GetHeadProdRestrictions(x)] == [reg_guid]
        assert rules.IsDisabled(x) is True

        # Edits and delete, read back again in the same session.
        rules.SetHeadLast(e, True)
        assert rules.GetHeadLast(e) is True
        # the stored sets stay on their sides; the head view follows the flag
        assert [f.Guid for f in rules.GetHeadProdRestrictions(e)] == [reg_guid]
        assert [f.Guid for f in rules.GetNonHeadProdRestrictions(e)] == [irr_guid]
        # The linker carries a morph type and no throwaway entry is left.
        linker_obj = e.LinkerOA
        assert linker_obj.MorphTypeRA is not None
        assert linker_obj.MorphTypeRA.Guid.ToString() == INFIXING_INTERFIX
        assert len(list(reopened.LexiconAllEntries())) == 0
        linker_guid = linker_obj.Guid
        repo = reopened.project.ServiceLocator.ObjectRepository
        assert repo.IsValidObjectId(linker_guid)
        rules.SetLinker(e, None)
        assert rules.GetLinker(e) is None
        assert e.LinkerOA is None
        assert not repo.IsValidObjectId(linker_guid)  # the old linker is gone
        rules.SetLinker(e, "o")

        # Negative cases: refusals leave the project untouched.
        before = len(list(rules.GetAllCompoundRules()))
        with pytest.raises(FP_ParameterError):
            rules.SetHeadLast(x, False)  # exocentric: no head member
        with pytest.raises(FP_ParameterError):
            rules.GetHeadLast(x)
        with pytest.raises(FP_ParameterError):
            rules.CreateCompoundRule("TEST_FX06_bad", left_pos=icl)  # not a POS
        assert len(list(rules.GetAllCompoundRules())) == before

        # Duplicate is complete: three MSAs, POS, class, restrictions,
        # head-last and a new linker object.
        dup = rules.Duplicate(e, insert_after=False)
        dup_guid = dup.Guid
        assert dup_guid != endo_guid
        assert dup.LinkerOA is not None and dup.LinkerOA.Guid != e.LinkerOA.Guid
        rules.SetCompoundMsa(e, "left", part_of_speech=CLEAR)
        assert rules.GetCompoundMsaInfo(e, "left")["part_of_speech"] is None

        rules.Delete(by_guid[gone_guid])
        assert {r.Guid for r in rules.GetAllCompoundRules()} == {
            endo_guid, exo_guid, dup_guid}
    finally:
        reopened.CloseProject()

    # Reopen again: the duplicate was saved complete.
    again = FLExProject()
    again.OpenProject(path, writeEnabled=False)
    try:
        rules = again.MorphRules
        d = {r.Guid: r for r in rules.GetAllCompoundRules()}[dup_guid]
        assert rules.GetHeadLast(d) is True
        assert rules.GetLinker(d) == "o"
        assert d.LinkerOA.MorphTypeRA is not None
        assert rules.GetCompoundMsaInfo(d, "left")["part_of_speech"].Guid == noun_guid
        assert rules.GetCompoundMsaInfo(d, "right")["part_of_speech"].Guid == verb_guid
        assert rules.GetCompoundMsaInfo(d, "result")["part_of_speech"].Guid == noun_guid
        assert rules.GetCompoundMsaInfo(d, "result")["inflection_class"].Guid == icl_guid
        assert [f.Guid for f in rules.GetCompoundMsaInfo(d, "left")["prod_restrictions"]] == [irr_guid]
        assert [f.Guid for f in rules.GetCompoundMsaInfo(d, "right")["prod_restrictions"]] == [reg_guid]
    finally:
        again.CloseProject()
