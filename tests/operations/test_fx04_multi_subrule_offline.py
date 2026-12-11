#
#   test_fx04_multi_subrule_offline.py
#
#   Offline (mocked) coverage for rules with several sub-rules:
#   WireRule(rhs_index=...), AddSubrule, SetSubruleConstraints,
#   DeleteSubrule, MoveSubrule, GetOrCreateRuleFeature, GetSubrules.
#   Live proof is in test_fx04_multi_subrule_live.py.
#
#   Platform: Python.NET, FieldWorks 9+
#   Copyright 2026
#

import contextlib
from types import SimpleNamespace

import pytest

from flexicon.code.FLExProject import FP_ParameterError, FP_ReadOnlyError
from flexicon.code.Grammar.PhonologicalRuleOperations import (
    PhonologicalRuleOperations,
)
from flexicon.code.Shared.rule_patterns import Boundary, Seg


class _Seq:
    """Owning-sequence stand-in: the LCM calls the code makes."""

    def __init__(self, items=None):
        self.items = list(items or [])

    @property
    def Count(self):
        return len(self.items)

    def Add(self, x):
        self.items.append(x)

    def Insert(self, i, x):
        self.items.insert(i, x)

    def RemoveAt(self, i):
        del self.items[i]

    def Clear(self):
        self.items.clear()

    def MoveTo(self, start, end, dest, dest_idx):
        # LCM semantics: take [start..end], insert at dest_idx of the
        # sequence as it was before the removal.
        taken = self.items[start:end + 1]
        before = self.items[:dest_idx]
        for t in taken:
            if t in before:
                before.remove(t)
        rest = [x for x in self.items if x not in taken]
        idx = len(before)
        self.items = rest[:idx] + taken + rest[idx:]

    def __getitem__(self, i):
        return self.items[i]

    def __iter__(self):
        return iter(self.items)


def _obj(class_name="CmObject", **kw):
    return SimpleNamespace(ClassName=class_name, Guid=object(), **kw)


def _rhs(tag):
    return SimpleNamespace(
        tag=tag, StrucChangeOS=_Seq(), LeftContextOA=None,
        RightContextOA=None, InputPOSesRC=_Seq(), ReqRuleFeatsRC=_Seq(),
        ExclRuleFeatsRC=_Seq(),
    )


class _Factory:
    def __init__(self, make):
        self.make = make
        self.created = []

    def Create(self):
        o = self.make()
        self.created.append(o)
        return o


@pytest.fixture
def env(monkeypatch):
    rhs_counter = iter(range(100))
    rhs_f = _Factory(lambda: _rhs(f"new{next(rhs_counter)}"))
    seg_f = _Factory(lambda: SimpleNamespace(FeatureStructureRA=None))
    feat_f = _Factory(lambda: SimpleNamespace(
        ItemRA=None, Name=SimpleNamespace(set_String=lambda ws, s: None)))
    import flexicon.code.Grammar.PhonologicalRuleOperations as m
    by_iface = {
        m.IPhSegRuleRHSFactory: rhs_f,
        m.IPhSimpleContextSegFactory: seg_f,
        m.IPhPhonRuleFeatFactory: feat_f,
    }
    feats = SimpleNamespace(PossibilitiesOS=_Seq())
    phon = SimpleNamespace(PhonRuleFeatsOA=feats, ContextsOS=_Seq())
    project = SimpleNamespace(
        writeEnabled=True,
        lp=SimpleNamespace(PhonologicalDataOA=phon),
        project=SimpleNamespace(
            DefaultAnalWs=1,
            ServiceLocator=SimpleNamespace(
                GetService=lambda iface: by_iface.get(iface)),
        ),
    )
    ops = PhonologicalRuleOperations(project)
    monkeypatch.setattr(ops, "_Resolve", lambda o, cls, allow_none=False: o)
    monkeypatch.setattr(ops, "_TransactionCM",
                        lambda label: contextlib.nullcontext())
    monkeypatch.setattr(m, "best_analysis_text",
                        lambda ms: getattr(ms, "text", ""))
    rule = SimpleNamespace(RightHandSidesOS=_Seq(), StrucDescOS=_Seq(),
                           ClassName="PhRegularRule")
    return SimpleNamespace(ops=ops, rule=rule, rhs_f=rhs_f, feats=feats,
                           feat_f=feat_f, project=project)


def _seg(name):
    return Seg(SimpleNamespace(tag=name))


class TestAddSubrule:
    def test_two_subrules_each_with_own_change_and_contexts(self, env):
        a = env.ops.AddSubrule(env.rule, output_change=[_seg("x")],
                               left_context=[_seg("i")])
        b = env.ops.AddSubrule(env.rule, output_change=[_seg("y")],
                               right_context=[_seg("a")])
        assert env.ops.GetSubruleCount(env.rule) == 2
        assert env.ops.GetSubrules(env.rule) == [a, b]
        assert a.StrucChangeOS[0].FeatureStructureRA.tag == "x"
        assert a.LeftContextOA.FeatureStructureRA.tag == "i"
        assert a.RightContextOA is None
        assert b.StrucChangeOS[0].FeatureStructureRA.tag == "y"
        assert b.RightContextOA.FeatureStructureRA.tag == "a"
        assert b.LeftContextOA is None

    def test_index_inserts_in_front(self, env):
        a = env.ops.AddSubrule(env.rule)
        b = env.ops.AddSubrule(env.rule, index=0)
        assert env.ops.GetSubrules(env.rule) == [b, a]

    def test_index_out_of_range_raises_and_adds_nothing(self, env):
        with pytest.raises(IndexError):
            env.ops.AddSubrule(env.rule, index=1)
        assert env.ops.GetSubruleCount(env.rule) == 0

    def test_poses_and_plain_features_are_set(self, env):
        pos = _obj("PartOfSpeech")
        feat_req = _obj("PhPhonRuleFeat")
        feat_excl = _obj("PhPhonRuleFeat")
        rhs = env.ops.AddSubrule(env.rule, input_poses=[pos],
                                 required_features=[feat_req],
                                 excluded_features=[feat_excl])
        assert list(rhs.InputPOSesRC) == [pos]
        assert list(rhs.ReqRuleFeatsRC) == [feat_req]
        assert list(rhs.ExclRuleFeatsRC) == [feat_excl]

    def test_boundary_in_change_is_refused_and_rule_unchanged(self, env):
        env.ops.AddSubrule(env.rule, output_change=[_seg("x")])
        with pytest.raises(FP_ParameterError):
            env.ops.AddSubrule(env.rule, output_change=[Boundary("+")])
        assert env.ops.GetSubruleCount(env.rule) == 1
        assert env.rhs_f.created and len(env.rhs_f.created) == 1

    def test_malformed_context_element_leaves_rule_unchanged(self, env):
        with pytest.raises(FP_ParameterError):
            env.ops.AddSubrule(env.rule, left_context=["not an element"])
        assert env.ops.GetSubruleCount(env.rule) == 0

    def test_failure_while_wiring_removes_the_half_built_subrule(
            self, env, monkeypatch):
        # Something the pre-check cannot see (an unresolvable phoneme)
        # fails after the sub-rule is inserted: it must be taken out again.
        def boom(obj, cls, allow_none=False):
            if cls == "PhPhoneme":
                raise FP_ParameterError("no such phoneme")
            return obj
        env.ops.AddSubrule(env.rule)
        monkeypatch.setattr(env.ops, "_Resolve", boom)
        with pytest.raises(FP_ParameterError):
            env.ops.AddSubrule(env.rule, output_change=[_seg("x")])
        assert env.ops.GetSubruleCount(env.rule) == 1

    def test_requires_write_enabled(self, env):
        env.project.writeEnabled = False
        with pytest.raises(FP_ReadOnlyError):
            env.ops.AddSubrule(env.rule)

    def test_rule_without_rhs_sequence_is_refused(self, env):
        with pytest.raises(FP_ParameterError):
            env.ops.AddSubrule(SimpleNamespace(ClassName="PhMetathesisRule"))


class TestWireRuleRhsIndex:
    def test_rhs_index_equal_to_count_appends_and_wires(self, env):
        env.ops.WireRule(env.rule, output_change=[_seg("x")])
        env.ops.WireRule(env.rule, output_change=[_seg("y")], rhs_index=1)
        assert env.ops.GetSubruleCount(env.rule) == 2
        assert env.rule.RightHandSidesOS[1].StrucChangeOS[0] \
            .FeatureStructureRA.tag == "y"
        assert env.rule.RightHandSidesOS[0].StrucChangeOS[0] \
            .FeatureStructureRA.tag == "x"

    def test_rewiring_index_1_keeps_rule_input_pattern(self, env):
        env.ops.WireRule(env.rule, input_pattern=[_seg("t")],
                         output_change=[_seg("x")])
        env.ops.WireRule(env.rule, output_change=[_seg("y")], rhs_index=1)
        env.ops.WireRule(env.rule, output_change=[_seg("z")], rhs_index=1)
        assert env.rule.StrucDescOS.Count == 1
        assert env.rule.RightHandSidesOS[1].StrucChangeOS.Count == 1
        assert env.rule.RightHandSidesOS[1].StrucChangeOS[0] \
            .FeatureStructureRA.tag == "z"

    def test_rhs_index_past_count_raises(self, env):
        with pytest.raises(IndexError):
            env.ops.WireRule(env.rule, rhs_index=1)

    def test_default_still_rewires_index_zero(self, env):
        env.ops.WireRule(env.rule, output_change=[_seg("x")])
        env.ops.WireRule(env.rule, output_change=[_seg("y")])
        assert env.ops.GetSubruleCount(env.rule) == 1
        assert env.rule.RightHandSidesOS[0].StrucChangeOS.Count == 1


class TestSetDeleteMove:
    def test_set_constraints_none_keeps_empty_list_clears(self, env):
        pos = _obj("PartOfSpeech")
        f = _obj("PhPhonRuleFeat")
        env.ops.AddSubrule(env.rule, input_poses=[pos], required_features=[f])
        env.ops.SetSubruleConstraints(env.rule, 0, excluded_features=[f])
        rhs = env.rule.RightHandSidesOS[0]
        assert list(rhs.InputPOSesRC) == [pos]
        assert list(rhs.ReqRuleFeatsRC) == [f]
        assert list(rhs.ExclRuleFeatsRC) == [f]
        env.ops.SetSubruleConstraints(env.rule, 0, input_poses=[],
                                      required_features=[])
        assert list(rhs.InputPOSesRC) == []
        assert list(rhs.ReqRuleFeatsRC) == []
        assert list(rhs.ExclRuleFeatsRC) == [f]

    def test_delete_removes_that_subrule_only(self, env):
        a, b, c = (env.ops.AddSubrule(env.rule) for _ in range(3))
        env.ops.DeleteSubrule(env.rule, 1)
        assert env.ops.GetSubrules(env.rule) == [a, c]

    def test_delete_out_of_range_raises(self, env):
        env.ops.AddSubrule(env.rule)
        with pytest.raises(IndexError):
            env.ops.DeleteSubrule(env.rule, 1)

    def test_delete_last_subrule_is_refused(self, env):
        env.ops.AddSubrule(env.rule)
        with pytest.raises(FP_ParameterError):
            env.ops.DeleteSubrule(env.rule, 0)
        assert env.ops.GetSubruleCount(env.rule) == 1

    @pytest.mark.parametrize("frm,to,expected", [
        (0, 2, "bca"), (2, 0, "cab"), (0, 1, "bac"), (1, 1, "abc"),
        (1, 2, "acb"),
    ])
    def test_move(self, env, frm, to, expected):
        subs = {n: env.ops.AddSubrule(env.rule) for n in "abc"}
        env.ops.MoveSubrule(env.rule, frm, to)
        order = "".join(n for r in env.ops.GetSubrules(env.rule)
                        for n, s in subs.items() if s is r)
        assert order == expected

    def test_move_out_of_range_raises(self, env):
        env.ops.AddSubrule(env.rule)
        with pytest.raises(IndexError):
            env.ops.MoveSubrule(env.rule, 0, 1)


class TestRuleFeature:
    def test_creates_once_for_an_inflection_class(self, env):
        infl = _obj("MoInflClass", Name=SimpleNamespace(text="Class1"))
        f1 = env.ops.GetOrCreateRuleFeature(infl)
        f2 = env.ops.GetOrCreateRuleFeature(infl)
        assert f1 is f2
        assert f1.ItemRA is infl
        assert env.feats.PossibilitiesOS.Count == 1

    def test_add_subrule_makes_feature_for_possibility(self, env):
        mpr = _obj("CmPossibility", Name=SimpleNamespace(text="Exc"))
        rhs = env.ops.AddSubrule(env.rule, excluded_features=[mpr])
        assert rhs.ExclRuleFeatsRC.Count == 1
        assert rhs.ExclRuleFeatsRC[0].ItemRA is mpr

    def test_existing_phon_rule_feat_passes_through(self, env):
        f = _obj("PhPhonRuleFeat")
        assert env.ops.GetOrCreateRuleFeature(f) is f
        assert env.feats.PossibilitiesOS.Count == 0

    def test_other_class_is_refused(self, env):
        with pytest.raises(FP_ParameterError):
            env.ops.GetOrCreateRuleFeature(_obj("LexEntry"))

    def test_missing_feature_list_is_refused(self, env):
        env.project.lp.PhonologicalDataOA.PhonRuleFeatsOA = None
        with pytest.raises(FP_ParameterError):
            env.ops.GetOrCreateRuleFeature(_obj("MoInflClass"))


class _Narrowing:
    """A PossibilitiesOS item as pythonnet hands it back: the base
    ICmPossibility, with ItemRA only on the narrowed concrete type."""

    def __init__(self, typed):
        self._typed = typed
        self.Guid = typed.Guid


class TestConcreteNarrowing:
    def test_existing_rule_feature_is_found_through_the_concrete_type(
            self, env, monkeypatch):
        import flexicon.code.Grammar.PhonologicalRuleOperations as m
        monkeypatch.setattr(m, "concrete", lambda o: getattr(o, "_typed", o))
        infl = _obj("MoInflClass", Name=SimpleNamespace(text="Class1"))
        existing = _Narrowing(_obj("PhPhonRuleFeat", ItemRA=infl))
        env.feats.PossibilitiesOS.Add(existing)
        assert env.ops.GetOrCreateRuleFeature(infl) is existing
        assert env.feat_f.created == []
        assert env.feats.PossibilitiesOS.Count == 1


class _Pool(_Seq):
    def contains(self, x):
        return x in self.items

    def remove(self, x):
        self.items.remove(x)


class TestPoolCleanupOnDelete:
    def test_iteration_context_members_leave_the_pool(self, env, monkeypatch):
        import flexicon.code.Grammar.PhonologicalRuleOperations as m
        monkeypatch.setattr(m, "concrete", lambda o: o)
        inner = SimpleNamespace(ClassName="PhSimpleContextSeg")
        iteration = SimpleNamespace(ClassName="PhIterationContext",
                                    MemberRA=inner)
        plain = SimpleNamespace(ClassName="PhSimpleContextSeg")
        seq = SimpleNamespace(ClassName="PhSequenceContext",
                              MembersRS=[iteration, plain])
        pool = _Pool([iteration, inner, plain])
        env.project.lp.PhonologicalDataOA.ContextsOS = pool
        monkeypatch.setattr(env.ops, "_Members", lambda owner, name: pool)
        env.ops.AddSubrule(env.rule)
        doomed = env.ops.AddSubrule(env.rule)
        doomed.LeftContextOA = seq
        env.ops.DeleteSubrule(env.rule, 1)
        assert pool.items == []
