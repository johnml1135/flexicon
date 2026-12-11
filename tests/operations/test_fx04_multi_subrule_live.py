#
#   test_fx04_multi_subrule_live.py
#
#   Live verification (target_sandbox: a tempdir copy, nothing leaks) of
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
    def test_three_subrules_round_trip_reorder_delete(self, target_sandbox):
        from flexicon.code.Shared.rule_patterns import NC

        proj = target_sandbox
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
        infl = list(pos.InflectionClassesOC)
        feat = ops.GetOrCreateRuleFeature(infl[0]) if infl else None
        if feat is not None:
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

        # rewire the second sub-rule through WireRule(rhs_index=1)
        ops.WireRule(guid, output_change=[NC(nc[0])], rhs_index=1)
        r = _reload(proj, guid)
        assert r.RightHandSidesOS.Count == 2
        assert _first_guid(r.RightHandSidesOS[1].StrucChangeOS[0]) == g[0]
        assert r.StrucDescOS.Count == 1
