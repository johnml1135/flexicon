#
#   test_fx04_multi_subrule_live.py
#
#   Live verification (a throwaway blank project in a tempdir, nothing leaks) of
#   phonological rules with several sub-rules: AddSubrule, WireRule
#   (rhs_index), SetSubruleConstraints, MoveSubrule, DeleteSubrule,
#   GetOrCreateRuleFeature. Every assertion re-queries the LCM by GUID.
#
#   Platform: Python.NET
#             FieldWorks Version 9+
#
#   Copyright 2026
#

import pytest

pytestmark = pytest.mark.requires_live_project

TEST_PREFIX = "TEST_FX04_"


@pytest.fixture
def blank_sandbox():
    """Yield an open, write-enabled project on a fresh blank tempdir project.

    Needs no Target .fwbackup (gitignored, absent on fresh checkouts); same
    write mode as target_sandbox (undoable=False).
    """
    import shutil
    import tempfile

    import flexicon
    from flexicon import FLExProject

    flexicon.FLExInitialize()
    root = tempfile.mkdtemp(prefix="fx04_scratch_")
    project = None
    try:
        # FLExProject.CreateProject works on Windows and Linux (fx-03); the
        # fx-01 helper needs SIL.FieldWorks, which is Windows-only.
        created = FLExProject.CreateProject("Fx04Scratch", root)
        created.CloseProject()
        import os

        path = os.path.join(root, "Fx04Scratch", "Fx04Scratch.fwdata")
        project = FLExProject()
        project.OpenProject(path, writeEnabled=True, undoable=False)
        yield project
    finally:
        try:
            if project is not None:
                project.CloseProject()
        except Exception:
            pass
        shutil.rmtree(root, ignore_errors=True)


def _reload(proj, guid):
    """Fetch the rule afresh from PhonRulesOS by GUID."""
    from flexicon.code.lcm_casting import cast_to_concrete

    phon = proj.lp.PhonologicalDataOA
    for r in phon.PhonRulesOS:
        if r.Guid == guid:
            return cast_to_concrete(r)
    raise AssertionError(f"rule {guid} not found after write")


def _first_guid(ctx):
    from SIL.LCModel import IPhSimpleContextNC, IPhSimpleContextSeg

    if ctx is None:
        return None
    if ctx.ClassName == "PhSimpleContextSeg":
        return IPhSimpleContextSeg(ctx).FeatureStructureRA.Guid
    return IPhSimpleContextNC(ctx).FeatureStructureRA.Guid


class TestMultiSubruleLive:
    @pytest.mark.live_phase("PhonologicalRule", "write")
    def test_three_subrules_round_trip_reorder_delete(self, blank_sandbox):
        from flexicon.code.Shared.rule_patterns import NC

        proj = blank_sandbox
        assert proj.writeEnabled is True
        ncs = proj.NaturalClasses
        nc = [ncs.Create(f"{TEST_PREFIX}nc{i}", f"N{i}") for i in range(4)]
        g = [n.Guid for n in nc]

        pos_ops = proj.POS
        poses = list(pos_ops.GetAll())
        pos = poses[0] if poses else pos_ops.Create(f"{TEST_PREFIX}pos", "TST")

        ops = proj.PhonRules
        rule = ops.Create(f"{TEST_PREFIX}rule")
        ops.WireRule(rule, input_pattern=[NC(nc[0])], output_change=[NC(nc[1])],
                     left_context=[NC(nc[2])])
        # sub-rule 1: own change, own right context, a POS limit
        ops.AddSubrule(rule, output_change=[NC(nc[2])],
                       right_context=[NC(nc[3])], input_poses=[pos])
        # sub-rule 2: multi-element left context, nothing else
        ops.AddSubrule(rule, output_change=[NC(nc[3])],
                       left_context=[NC(nc[0]), NC(nc[1])])
        guid = rule.Guid

        r = _reload(proj, guid)
        assert r.RightHandSidesOS.Count == 3
        assert ops.GetSubruleCount(guid) == 3
        r0, r1, r2 = list(r.RightHandSidesOS)
        assert _first_guid(r0.LeftContextOA) == g[2]
        assert _first_guid(r0.StrucChangeOS[0]) == g[1]
        assert _first_guid(r1.StrucChangeOS[0]) == g[2]
        assert _first_guid(r1.RightContextOA) == g[3]
        assert r1.LeftContextOA is None
        assert [p.Guid for p in r1.InputPOSesRC] == [pos.Guid]
        assert r2.LeftContextOA.ClassName == "PhSequenceContext"
        # rule-level input pattern is shared and untouched by AddSubrule
        assert r.StrucDescOS.Count == 1
        # readers see each sub-rule
        assert ops.GetRightContext(guid, rhs_index=1) is not None
        assert ops.GetLeftContext(guid, rhs_index=2) is not None
        assert [p.Guid for p in ops.GetInputPOSes(guid, rhs_index=1)] == [pos.Guid]

        # a required and an excluded rule feature from a real item
        assert proj.lp.PhonologicalDataOA.PhonRuleFeatsOA is not None
        from SIL.LCModel import IMoInflClassFactory
        from SIL.LCModel.Core.Text import TsStringUtils

        if pos.InflectionClassesOC.Count == 0:
            # No inflection-class operation exists; a raw factory write is fine
            # inside the session-long non-undoable task of this sandbox.
            ic = proj.project.ServiceLocator.GetService(IMoInflClassFactory).Create()
            pos.InflectionClassesOC.Add(ic)
            ws = proj.project.DefaultAnalWs
            ic.Name.set_String(ws, TsStringUtils.MakeString(f"{TEST_PREFIX}ic", ws))
        infl = list(pos.InflectionClassesOC)
        feat = ops.GetOrCreateRuleFeature(infl[0])
        assert feat is not None
        ops.SetSubruleConstraints(guid, 1, required_features=[feat])
        r = _reload(proj, guid)
        assert [f.Guid for f in r.RightHandSidesOS[1].ReqRuleFeatsRC] == [feat.Guid]
        assert ops.GetOrCreateRuleFeature(infl[0]).Guid == feat.Guid

        # reorder: move the last to the front
        pool_before = proj.lp.PhonologicalDataOA.ContextsOS.Count
        ops.MoveSubrule(guid, 2, 0)
        r = _reload(proj, guid)
        assert r.RightHandSidesOS[0].LeftContextOA.ClassName == "PhSequenceContext"
        assert _first_guid(r.RightHandSidesOS[1].LeftContextOA) == g[2]

        # delete the multi-element sub-rule: its pool members go too
        ops.DeleteSubrule(guid, 0)
        r = _reload(proj, guid)
        assert r.RightHandSidesOS.Count == 2
        assert proj.lp.PhonologicalDataOA.ContextsOS.Count == pool_before - 2
        assert _first_guid(r.RightHandSidesOS[0].LeftContextOA) == g[2]

        # forward move (from < to): the first goes after the second
        first_before = [r.Guid for r in _reload(proj, guid).RightHandSidesOS]
        ops.MoveSubrule(guid, 0, 1)
        first_after = [r.Guid for r in _reload(proj, guid).RightHandSidesOS]
        assert first_after == [first_before[1], first_before[0]]
        ops.MoveSubrule(guid, 0, 1)  # restore the order
        assert [r.Guid for r in _reload(proj, guid).RightHandSidesOS] == first_before

        # rewire the second sub-rule through WireRule(rhs_index=1)
        ops.WireRule(guid, output_change=[NC(nc[0])], rhs_index=1)
        r = _reload(proj, guid)
        assert r.RightHandSidesOS.Count == 2
        assert _first_guid(r.RightHandSidesOS[1].StrucChangeOS[0]) == g[0]
        assert r.StrucDescOS.Count == 1
