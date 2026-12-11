#
#   test_fx06_compound_rules_offline.py
#
#   Offline (mocked) coverage for full compound-rule authoring:
#   CreateCompoundRule (MSAs, POS, linker, production restrictions),
#   SetCompoundMsa/GetCompoundMsaInfo, Set/GetHeadLast, head / non-head
#   production restrictions, SetLinker/GetLinker.
#   Live proof is in test_fx06_compound_rules_live.py.
#
#   Platform: Python.NET, FieldWorks 9+
#   Copyright 2026
#

import contextlib
from types import SimpleNamespace

import pytest

import flexicon.code.Grammar.MorphRuleOperations as m
from flexicon.code.FLExProject import FP_ParameterError, FP_ReadOnlyError
from flexicon.code.Grammar.MorphRuleOperations import CLEAR, MorphRuleOperations


class _RC(list):
    @property
    def Count(self):
        return len(self)

    def Add(self, x):
        self.append(x)

    def Clear(self):
        del self[:]


class _MS:
    """Multistring stand-in."""

    def __init__(self):
        self.d = {}

    def set_String(self, ws, s):
        self.d[ws] = s

    def get_String(self, ws):
        return self.d.get(ws)


def _msa():
    return SimpleNamespace(PartOfSpeechRA=None, InflectionClassRA=None,
                           ProdRestrictRC=_RC())


class _Factory:
    def __init__(self, make):
        self.make = make

    def Create(self):
        return self.make()


def _rule(cls):
    r = SimpleNamespace(ClassName=cls, Hvo=1, Name=_MS(), Description=_MS(),
                        LeftMsaOA=None, RightMsaOA=None, LinkerOA=None)
    if cls == "MoEndoCompound":
        r.OverridingMsaOA = None
        r.HeadLast = True
    else:
        r.ToMsaOA = None
    return r


@pytest.fixture
def env(monkeypatch):
    temp_deleted = []
    efs = [SimpleNamespace(Hvo=50, ClassName="CmPossibility", n="irr"),
           SimpleNamespace(Hvo=51, ClassName="CmPossibility", n="reg")]
    by_iface = {
        m.IMoEndoCompoundFactory: _Factory(lambda: _rule("MoEndoCompound")),
        m.IMoExoCompoundFactory: _Factory(lambda: _rule("MoExoCompound")),
        m.IMoStemMsaFactory: _Factory(_msa),
        m.IMoAffixAllomorphFactory: _Factory(
            lambda: SimpleNamespace(Form=_MS())),
        m.ILexEntryFactory: _Factory(lambda: SimpleNamespace(
            LexemeFormOA=None, deleted=False,
            Delete=lambda: temp_deleted.append(1))),
    }
    morph = SimpleNamespace(
        CompoundRulesOS=_RC(),
        ProdRestrictOA=SimpleNamespace(ReallyReallyAllPossibilities=efs))
    project = SimpleNamespace(
        writeEnabled=True,
        lp=SimpleNamespace(MorphologicalDataOA=morph),
        InflectionFeatures=SimpleNamespace(
            ExceptionFeatureFind=lambda n: next(
                (e for e in efs if e.n == n), None)),
        project=SimpleNamespace(
            DefaultAnalWs=1, DefaultVernWs=2,
            ServiceLocator=SimpleNamespace(
                GetService=lambda i: by_iface[i])),
    )
    project._FLExProject__WSHandle = lambda ws, default: ws
    ops = MorphRuleOperations(project)
    monkeypatch.setattr(ops, "_Resolve", lambda o, cls, allow_none=False: o)
    monkeypatch.setattr(ops, "_TransactionCM",
                        lambda label: contextlib.nullcontext())
    monkeypatch.setattr(m, "TsStringUtils", SimpleNamespace(
        MakeString=lambda t, ws: t))
    monkeypatch.setattr(m, "ITsString", lambda s: SimpleNamespace(Text=s))
    return SimpleNamespace(ops=ops, project=project, morph=morph, efs=efs,
                           temp_deleted=temp_deleted)


def _pos(n):
    return SimpleNamespace(ClassName="PartOfSpeech", Hvo=100 + n)


class TestCreate:
    def test_endo_rule_has_all_three_msas_and_head_last(self, env):
        r = env.ops.CreateCompoundRule("NN")
        assert env.morph.CompoundRulesOS == [r]
        assert r.LeftMsaOA is not None and r.RightMsaOA is not None
        assert r.OverridingMsaOA is not None
        assert r.HeadLast is True

    def test_exo_rule_has_to_msa(self, env):
        r = env.ops.CreateCompoundRule("VN", endocentric=False)
        assert r.ToMsaOA is not None
        assert r.LeftMsaOA is not None and r.RightMsaOA is not None

    def test_full_arguments_are_written(self, env):
        n, v = _pos(1), _pos(2)
        r = env.ops.CreateCompoundRule(
            "NV", head_last=False, left_pos=n, right_pos=v, result_pos=v,
            linker="o", head_prod_restrictions=["irr"],
            nonhead_prod_restrictions=[env.efs[1]])
        assert r.HeadLast is False
        assert r.LeftMsaOA.PartOfSpeechRA is n
        assert r.RightMsaOA.PartOfSpeechRA is v
        assert r.OverridingMsaOA.PartOfSpeechRA is v
        assert env.ops.GetLinker(r) == "o"
        # head is left when HeadLast is False
        assert list(r.LeftMsaOA.ProdRestrictRC) == [env.efs[0]]
        assert list(r.RightMsaOA.ProdRestrictRC) == [env.efs[1]]
        assert env.ops.GetHeadProdRestrictions(r) == [env.efs[0]]
        assert env.ops.GetNonHeadProdRestrictions(r) == [env.efs[1]]

    def test_exo_head_is_right(self, env):
        r = env.ops.CreateCompoundRule(
            "X", endocentric=False, head_prod_restrictions=[env.efs[0]])
        assert list(r.RightMsaOA.ProdRestrictRC) == [env.efs[0]]

    def test_exo_with_head_last_false_is_refused(self, env):
        with pytest.raises(FP_ParameterError):
            env.ops.CreateCompoundRule("X", endocentric=False, head_last=False)
        assert env.morph.CompoundRulesOS == []

    def test_bad_prod_restriction_creates_nothing(self, env):
        with pytest.raises(FP_ParameterError):
            env.ops.CreateCompoundRule("X", head_prod_restrictions=["nope"])
        assert env.morph.CompoundRulesOS == []

    def test_inflection_class_is_not_a_prod_restriction(self, env):
        icl = SimpleNamespace(Hvo=999, ClassName="MoInflClass")
        with pytest.raises(FP_ParameterError):
            env.ops.CreateCompoundRule("X", head_prod_restrictions=[icl])
        assert env.morph.CompoundRulesOS == []

    def test_requires_write_enabled(self, env):
        env.project.writeEnabled = False
        with pytest.raises(FP_ReadOnlyError):
            env.ops.CreateCompoundRule("X")


class TestMsa:
    def test_set_and_read_back(self, env):
        r = env.ops.CreateCompoundRule("X")
        n = _pos(1)
        icl = SimpleNamespace(Hvo=7, ClassName="MoInflClass")
        env.ops.SetCompoundMsa(r, "result", part_of_speech=n,
                               inflection_class=icl,
                               prod_restrictions=[env.efs[0]])
        info = env.ops.GetCompoundMsaInfo(r, "result")
        assert info["part_of_speech"] is n
        assert info["inflection_class"] is icl
        assert info["prod_restrictions"] == [env.efs[0]]

    def test_none_unchanged_clear_clears(self, env):
        r = env.ops.CreateCompoundRule("X", left_pos=_pos(1))
        env.ops.SetCompoundMsa(r, "left", prod_restrictions=[env.efs[0]])
        assert env.ops.GetCompoundMsaInfo(r, "left")["part_of_speech"] is not None
        env.ops.SetCompoundMsa(r, "left", part_of_speech=CLEAR,
                               prod_restrictions=[])
        info = env.ops.GetCompoundMsaInfo(r, "left")
        assert info["part_of_speech"] is None
        assert info["prod_restrictions"] == []

    def test_exo_result_is_to_msa(self, env):
        r = env.ops.CreateCompoundRule("X", endocentric=False)
        n = _pos(1)
        env.ops.SetCompoundMsa(r, "result", part_of_speech=n)
        assert r.ToMsaOA.PartOfSpeechRA is n

    def test_missing_msa_is_created(self, env):
        r = _rule("MoEndoCompound")
        env.ops.SetCompoundMsa(r, "left", part_of_speech=_pos(1))
        assert r.LeftMsaOA is not None

    def test_absent_msa_reads_empty(self, env):
        r = _rule("MoExoCompound")
        assert env.ops.GetCompoundMsa(r, "result") is None
        assert env.ops.GetCompoundMsaInfo(r, "right")["prod_restrictions"] == []

    def test_unknown_side_refused(self, env):
        r = env.ops.CreateCompoundRule("X")
        with pytest.raises(FP_ParameterError):
            env.ops.SetCompoundMsa(r, "middle")


class TestHeadAndRestrictions:
    def test_set_head_last_flips_head_view(self, env):
        r = env.ops.CreateCompoundRule("X")
        env.ops.SetHeadProdRestrictions(r, [env.efs[0]])
        assert list(r.RightMsaOA.ProdRestrictRC) == [env.efs[0]]
        env.ops.SetHeadLast(r, False)
        assert env.ops.GetHeadLast(r) is False
        assert env.ops.GetHeadProdRestrictions(r) == []
        assert env.ops.GetNonHeadProdRestrictions(r) == [env.efs[0]]

    def test_set_replaces_and_empty_clears(self, env):
        r = env.ops.CreateCompoundRule("X")
        env.ops.SetNonHeadProdRestrictions(r, [env.efs[0], env.efs[1]])
        env.ops.SetNonHeadProdRestrictions(r, [env.efs[1]])
        assert env.ops.GetNonHeadProdRestrictions(r) == [env.efs[1]]
        env.ops.SetNonHeadProdRestrictions(r, [])
        assert env.ops.GetNonHeadProdRestrictions(r) == []

    def test_requires_write_enabled(self, env):
        r = env.ops.CreateCompoundRule("X")
        env.project.writeEnabled = False
        with pytest.raises(FP_ReadOnlyError):
            env.ops.SetHeadLast(r, False)
        with pytest.raises(FP_ReadOnlyError):
            env.ops.SetHeadProdRestrictions(r, [])


class TestLinker:
    def test_set_get_replace_remove(self, env):
        r = env.ops.CreateCompoundRule("X")
        assert env.ops.GetLinker(r) is None
        env.ops.SetLinker(r, "o")
        assert env.ops.GetLinker(r) == "o"
        assert env.temp_deleted == [1]  # throwaway owner entry removed
        first = r.LinkerOA
        env.ops.SetLinker(r, "i")
        assert env.ops.GetLinker(r) == "i"
        assert r.LinkerOA is first
        env.ops.SetLinker(r, None)
        assert r.LinkerOA is None
        assert env.ops.GetLinker(r) is None
