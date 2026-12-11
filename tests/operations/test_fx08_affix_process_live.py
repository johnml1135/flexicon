#
#   test_fx08_affix_process_live.py
#
#   LIVE test for affix-process allomorphs (MoAffixProcess) with multi-part
#   input and every output kind HCLoader reads: build a reduplication-style
#   rule (copy part 1 + insert + copy part 1) and an infix-style rule on a
#   blank project, save, reopen and read back; reorder, edit and delete;
#   refusals leave the process unchanged.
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


def _obj(project, guid):
    from flexicon import cast_to_concrete
    return cast_to_concrete(project.Object(guid))


def _guids(objs):
    return [o.Guid for o in objs]


@pytest.mark.live_phase("Allomorph", "add")
def test_reduplication_and_infix_processes_round_trip(live_runtime):
    from flexicon import (FLExProject, FP_ParameterError, Seg, NC, Boundary,
                          AnyPart, IterationPart, CopyInput, InsertPhones, InsertNC,
                          ModifyInput, cast_to_concrete)

    projects = live_runtime
    path = os.path.join(projects, "Fx08Live", "Fx08Live.fwdata")
    project = FLExProject.CreateProject("Fx08Live", projects)
    try:
        project.Phonemes.EnsurePhonemeSet()
        project.Phonemes.EnsureBoundaryMarkers()
        a = project.Phonemes.Create("a")
        i = project.Phonemes.Create("i")
        t = project.Phonemes.Create("t")
        vowels = project.NaturalClasses.Create("Vowels", "V")
        project.NaturalClasses.AddPhoneme(vowels, a)
        project.NaturalClasses.AddPhoneme(vowels, i)
        feat = project.PhonFeatures.Create("voice", "vc")
        plus = project.PhonFeatures.CreateValue(feat, "plus", "+")
        voiced = project.NaturalClasses.CreateFeatureBased(
            "Voiced", "Vd", specs=[(feat, plus)])
        redup_entry = project.LexEntry.Create("redup", "prefix")
        infix_entry = project.LexEntry.Create("um", "infix")
        ops = project.Allomorphs

        # Reduplication: input = any material, output = copy + a + copy.
        redup = ops.CreateAffixProcess(
            redup_entry, [AnyPart()],
            [CopyInput(0), InsertPhones([a]), CopyInput(0)],
            morphType="prefix")
        # Infix: input = [C-ish t] [any] ; copy 0, insert i + morpheme
        # boundary, copy 1; plus an insert-class and a modify action and a
        # sequence and an iteration part so every kind is exercised.
        infix = ops.CreateAffixProcess(
            infix_entry,
            [[Seg(t), NC(vowels)], AnyPart(), IterationPart(Seg(a), 0, 2),
             Boundary("+")],
            [CopyInput(0), InsertPhones([i, Boundary("+")]), CopyInput(1),
             InsertNC(vowels), ModifyInput(2, voiced)],
            morphType="infix")
        redup_guid, infix_guid = redup.Guid, infix.Guid
        a_g, i_g, t_g = a.Guid, i.Guid, t.Guid
        v_g, voiced_g = vowels.Guid, voiced.Guid
        redup_entry_guid, infix_entry_guid = redup_entry.Guid, infix_entry.Guid
        pool_before = project.lp.PhonologicalDataOA.ContextsOS.Count
        assert pool_before == 3      # t, vowel-NC (sequence) + a (iteration)
    finally:
        project.CloseProject()

    reopened = FLExProject()
    reopened.OpenProject(path, writeEnabled=True)
    try:
        ops = reopened.Allomorphs
        # Phonemes and classes from the first session are stale: re-fetch.
        t, a, i = (_obj(reopened, g) for g in (t_g, a_g, i_g))
        vowels, voiced = _obj(reopened, v_g), _obj(reopened, voiced_g)
        redup = _obj(reopened, redup_guid)
        infix = _obj(reopened, infix_guid)
        assert redup.ClassName == "MoAffixProcess"
        assert redup.MorphTypeRA.Guid == _obj(reopened, redup_entry_guid) \
            .LexemeFormOA.MorphTypeRA.Guid

        got = ops.GetAffixProcess(redup)
        assert [type(p).__name__ for p in got["input"]] == ["AnyPart"]
        assert [type(p).__name__ for p in got["output"]] == \
            ["CopyInput", "InsertPhones", "CopyInput"]
        assert [p.index for p in got["output"] if hasattr(p, "index")] == [0, 0]
        assert _guids(got["output"][1].items) == [a_g]

        got = ops.GetAffixProcess(infix)
        inp = got["input"]
        assert isinstance(inp[0], list) and len(inp[0]) == 2
        assert inp[0][0].phoneme.Guid == t_g
        assert inp[0][1].natural_class.Guid == v_g
        assert type(inp[1]).__name__ == "AnyPart"
        assert inp[2].element.phoneme.Guid == a_g
        assert (inp[2].minimum, inp[2].maximum) == (0, 2)
        assert inp[3].marker == "+"
        out = got["output"]
        assert [type(p).__name__ for p in out] == \
            ["CopyInput", "InsertPhones", "CopyInput", "InsertNC", "ModifyInput"]
        assert out[0].index == 0 and out[2].index == 1 and out[4].index == 2
        assert out[1].items[0].Guid == i_g and out[1].items[1].marker == "+"
        assert out[3].natural_class.Guid == v_g
        assert out[4].natural_class.Guid == voiced_g

        # --- refusals leave the process unchanged -------------------------
        before_out = len(infix.OutputOS)
        before_in = len(infix.InputOS)
        pool = reopened.lp.PhonologicalDataOA.ContextsOS.Count
        entry = _obj(reopened, infix_entry_guid)
        n_forms = entry.AlternateFormsOS.Count
        bad_specs = [
            ([Seg(t)], [CopyInput(3)]),                       # no such part
            ([Seg(t)], [InsertPhones([])]),                   # empty insert
            ([Boundary("#")], [CopyInput(0)]),                # word boundary
            ([Seg(t)], [ModifyInput(0, vowels)]),             # not feature NC
            ([NC(vowels, plus=(object(),))], [CopyInput(0)]), # alpha var
            ([Seg(vowels)], [CopyInput(0)]),                  # wrong class
            ([], [CopyInput(0)]),                             # empty input
        ]
        for inp_spec, out_spec in bad_specs:
            with pytest.raises(FP_ParameterError):
                ops.CreateAffixProcess(entry, inp_spec, out_spec, morphType="infix")
            assert entry.AlternateFormsOS.Count == n_forms
            assert reopened.lp.PhonologicalDataOA.ContextsOS.Count == pool
        with pytest.raises(FP_ParameterError):
            ops.SetAffixProcess(infix, input_parts=[Seg(t)])   # kept outputs dangle
        with pytest.raises(FP_ParameterError):
            ops.CreateAffixProcess(entry, [AnyPart()], [CopyInput(0)], morphType="stem")
        with pytest.raises(FP_ParameterError):
            ops.RemoveAffixProcessPart(infix, "input", 1)      # used by CopyInput(1)
        assert len(infix.OutputOS) == before_out and len(infix.InputOS) == before_in
        assert [type(p).__name__ for p in ops.GetAffixProcess(infix)["output"]] == \
            ["CopyInput", "InsertPhones", "CopyInput", "InsertNC", "ModifyInput"]

        # --- reorder -------------------------------------------------------
        ops.MoveAffixProcessPart(infix, "output", 0, 4)
        assert [type(p).__name__ for p in ops.GetAffixProcess(infix)["output"]][-1] == "CopyInput"
        ops.MoveAffixProcessPart(infix, "input", 1, 0)         # AnyPart first
        got = ops.GetAffixProcess(infix)
        assert type(got["input"][0]).__name__ == "AnyPart"
        # the output copy of old part 1 now names part 0
        copies = [p.index for p in got["output"] if type(p).__name__ == "CopyInput"]
        assert sorted(copies) == [0, 1]

        # second alternate on the same entry, then reorder alternates
        extra = ops.CreateAffixProcess(entry, [AnyPart()], [CopyInput(0)], morphType="infix")
        assert entry.AlternateFormsOS.Count == n_forms + 1
        ops.MoveAlternate(extra, 0)
        assert entry.AlternateFormsOS[0].Guid == extra.Guid
        # input-only replacement keeps the outputs (rebuilt on the new input)
        ops.SetAffixProcess(extra, [AnyPart(), AnyPart()],
                            [CopyInput(0), InsertPhones([i]), ModifyInput(1, voiced)])
        kept_before = ops.GetAffixProcess(extra)["output"]
        ops.SetAffixProcess(extra, input_parts=[Seg(t), AnyPart()])
        kept_after = ops.GetAffixProcess(extra)
        assert [type(p).__name__ for p in kept_after["input"]] == ["Seg", "AnyPart"]
        assert [type(p).__name__ for p in kept_after["output"]] == \
            ["CopyInput", "InsertPhones", "ModifyInput"]
        assert kept_after["output"][0].index == 0
        assert kept_after["output"][2].index == 1
        assert kept_after["output"][1].items[0].Guid == i_g
        assert kept_after["output"][2].natural_class.Guid == voiced_g
        assert [type(p).__name__ for p in kept_before] == \
            [type(p).__name__ for p in kept_after["output"]]
        ops.Delete(extra)
        assert entry.AlternateFormsOS.Count == n_forms
        assert reopened.lp.PhonologicalDataOA.ContextsOS.Count == pool

        # replace input and output together
        ops.SetAffixProcess(infix, [AnyPart(), Seg(i)], [CopyInput(1), CopyInput(0)])
        got = ops.GetAffixProcess(infix)
        assert len(got["input"]) == 2 and [p.index for p in got["output"]] == [1, 0]
        # the sequence and iteration members went with the old input
        assert reopened.lp.PhonologicalDataOA.ContextsOS.Count == 0

        # remove an unused output action, then an input part not in use
        ops.RemoveAffixProcessPart(infix, "output", 0)
        ops.RemoveAffixProcessPart(infix, "input", 1)
        assert len(infix.InputOS) == 1 and len(infix.OutputOS) == 1
    finally:
        reopened.CloseProject()

    again = FLExProject()
    again.OpenProject(path, writeEnabled=True)
    try:
        ops = again.Allomorphs
        infix = _obj(again, infix_guid)
        got = ops.GetAffixProcess(infix)
        assert len(got["input"]) == 1 and len(got["output"]) == 1
        # Delete removes the process and any pool members it owned.
        multi = ops.CreateAffixProcess(
            _obj(again, infix_entry_guid),
            [[Seg(_obj(again, t_g)), Seg(_obj(again, a_g))]], [CopyInput(0)],
            morphType="infix")
        assert again.lp.PhonologicalDataOA.ContextsOS.Count == 2
        ops.Delete(multi)
        assert again.lp.PhonologicalDataOA.ContextsOS.Count == 0
        redup_entry = _obj(again, redup_entry_guid)
        redup_form = [f for f in redup_entry.AlternateFormsOS
                      if f.Guid == redup_guid]
        assert len(redup_form) == 1
        ops.Delete(redup_form[0])
        assert [f.Guid for f in redup_entry.AlternateFormsOS] == []
    finally:
        again.CloseProject()
