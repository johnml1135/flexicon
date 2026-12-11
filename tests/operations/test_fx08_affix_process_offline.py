#
#   test_fx08_affix_process_offline.py
#
#   Offline (mocked) coverage for affix-process allomorphs:
#   CreateAffixProcess, GetAffixProcess, SetAffixProcess,
#   MoveAffixProcessPart, RemoveAffixProcessPart, MoveAlternate and the
#   pool cleanup in Delete. The fakes check the classes the code passes
#   (the code itself checks ClassName; _Resolve is an identity stub).
#   Live proof is in test_fx08_affix_process_live.py.
#
#   Platform: Python.NET, FieldWorks 9+
#   Copyright 2026
#

import contextlib
import itertools
from types import SimpleNamespace

import pytest

import flexicon.code.Lexicon.AllomorphOperations as m
from flexicon.code.FLExProject import FP_ParameterError, FP_ReadOnlyError
from flexicon.code.Lexicon.AllomorphOperations import AllomorphOperations
from flexicon.code.Shared.affix_process_spec import (
    AnyPart, CopyInput, InsertNC, InsertPhones, IterationPart, ModifyInput,
)
from flexicon.code.Shared.morph_type_utils import _STEM_MORPH_TYPE_GUIDS
from flexicon.code.Shared.rule_patterns import NC, Boundary, Seg

from System import Guid  # noqa: E402  (after flexicon loads the runtime)

_hvo = itertools.count(1000)


def _obj(class_name, **kw):
    return SimpleNamespace(ClassName=class_name, Hvo=next(_hvo),
                           Guid=Guid.NewGuid(), IsValidObject=True, **kw)


class _Seq:
    """Owning/reference sequence stand-in."""

    def __init__(self, items=None):
        self.items = list(items or [])

    @property
    def Count(self):
        return len(self.items)

    def Add(self, x):
        self.items.append(x)

    def Insert(self, i, x):
        self.items.insert(i, x)

    def Remove(self, x):
        self.items.remove(x)

    def RemoveAt(self, i):
        del self.items[i]

    def MoveTo(self, start, end, dest, dest_idx):
        taken = self.items[start:end + 1]
        before = [x for x in self.items[:dest_idx] if x not in taken]
        rest = [x for x in self.items if x not in taken]
        self.items = rest[:len(before)] + taken + rest[len(before):]

    def ToHvoArray(self):
        return [x.Hvo for x in self.items]

    def __getitem__(self, i):
        return self.items[i]

    def __iter__(self):
        return iter(list(self.items))

    def __len__(self):
        return len(self.items)


def _ts(text):
    return SimpleNamespace(Text=text)


def _code(text):
    rep = SimpleNamespace(VernacularDefaultWritingSystem=_ts(text),
                          BestVernacularAlternative=_ts(text))
    return SimpleNamespace(Representation=rep)


def _phoneme(text="a"):
    return _obj("PhPhoneme", CodesOS=_Seq([_code(text)] if text else []))


def _marker(name, text, word=False):
    from SIL.LCModel import LangProjectTags
    marker = _obj("PhBdryMarker", CodesOS=_Seq([_code(text)]),
                  Name=SimpleNamespace(BestAnalysisAlternative=_ts(name)))
    if word:
        marker.Guid = LangProjectTags.kguidPhRuleWordBdry
    return marker


class _Factory:
    def __init__(self, make):
        self.make = make
        self.created = []

    def Create(self):
        o = self.make()
        self.created.append(o)
        return o


def _new_process():
    # LCM seeds a variable input and a copy-of-it output (observed live).
    var = _obj("PhVariable")
    copy = _obj("MoCopyFromInput", ContentRA=var)
    return _obj("MoAffixProcess", InputOS=_Seq([var]), OutputOS=_Seq([copy]),
                MorphTypeRA=None)


@pytest.fixture
def env(monkeypatch):
    factories = {
        m.IMoAffixProcessFactory: _Factory(_new_process),
        m.IMoCopyFromInputFactory: _Factory(
            lambda: _obj("MoCopyFromInput", ContentRA=None)),
        m.IMoInsertPhonesFactory: _Factory(
            lambda: _obj("MoInsertPhones", ContentRS=_Seq())),
        m.IMoInsertNCFactory: _Factory(
            lambda: _obj("MoInsertNC", ContentRA=None)),
        m.IMoModifyFromInputFactory: _Factory(
            lambda: _obj("MoModifyFromInput", ContentRA=None, ModificationRA=None)),
        m.IPhVariableFactory: _Factory(lambda: _obj("PhVariable")),
        m.IPhIterationContextFactory: _Factory(
            lambda: _obj("PhIterationContext", Minimum=0, Maximum=0, MemberRA=None)),
        m.IPhSequenceContextFactory: _Factory(
            lambda: _obj("PhSequenceContext", MembersRS=_Seq())),
        m.IPhSimpleContextSegFactory: _Factory(
            lambda: _obj("PhSimpleContextSeg", FeatureStructureRA=None)),
        m.IPhSimpleContextNCFactory: _Factory(
            lambda: _obj("PhSimpleContextNC", FeatureStructureRA=None,
                         PlusConstrRS=_Seq(), MinusConstrRS=_Seq())),
        m.IPhSimpleContextBdryFactory: _Factory(
            lambda: _obj("PhSimpleContextBdry", FeatureStructureRA=None)),
    }
    plus = _marker("+", "+")
    word = _marker("#", "#", word=True)
    pool = _Seq()
    phon = SimpleNamespace(
        ContextsOS=pool,
        PhonemeSetsOS=_Seq([SimpleNamespace(
            BoundaryMarkersOC=[plus, word])]))
    project = SimpleNamespace(
        writeEnabled=True,
        lp=SimpleNamespace(PhonologicalDataOA=phon),
        project=SimpleNamespace(ServiceLocator=SimpleNamespace(
            GetService=lambda iface: factories.get(iface))),
    )
    ops = AllomorphOperations(project)
    monkeypatch.setattr(ops, "_Resolve", lambda o, cls, allow_none=False: o)
    monkeypatch.setattr(ops, "_TransactionCM", lambda label: contextlib.nullcontext())
    monkeypatch.setattr(ops, "_GetTypedOwner", lambda a: a._owner)
    affix = SimpleNamespace(Guid=object(), ClassName="MoMorphType")
    existing = _obj("MoAffixAllomorph", MorphTypeRA=affix)
    entry = SimpleNamespace(LexemeFormOA=existing, AlternateFormsOS=_Seq())
    existing._owner = entry

    original_create = factories[m.IMoAffixProcessFactory].make

    def make():
        p = original_create()
        p._owner = entry
        return p
    factories[m.IMoAffixProcessFactory].make = make

    a, i, t = _phoneme("a"), _phoneme("i"), _phoneme("t")
    vowels = _obj("PhNCSegments", SegmentsRC=[a, i])
    voiced = _obj("PhNCFeatures")
    return SimpleNamespace(
        ops=ops, entry=entry, pool=pool, plus=plus, word=word, affix=affix,
        a=a, i=i, t=t,
        vowels=vowels, voiced=voiced, factories=factories, project=project)


def _redup(env):
    return env.ops.CreateAffixProcess(
        env.entry, [AnyPart()],
        [CopyInput(0), InsertPhones([env.a]), CopyInput(0)], morphType=env.affix)


class TestCreate:
    def test_reduplication_replaces_lcm_default_and_attaches(self, env):
        p = _redup(env)
        assert env.entry.AlternateFormsOS.items == [p]
        assert p.MorphTypeRA is env.affix
        assert [x.ClassName for x in p.InputOS] == ["PhVariable"]
        assert [x.ClassName for x in p.OutputOS] == [
            "MoCopyFromInput", "MoInsertPhones", "MoCopyFromInput"]
        assert p.OutputOS[0].ContentRA is p.InputOS[0]
        assert p.OutputOS[2].ContentRA is p.InputOS[0]
        assert list(p.OutputOS[1].ContentRS) == [env.a]

    def test_becomes_lexeme_form_when_entry_has_none(self, env):
        env.entry.LexemeFormOA = None
        p = _redup(env)
        assert env.entry.LexemeFormOA is p
        assert env.entry.AlternateFormsOS.items == []

    def test_every_input_and_output_kind(self, env):
        p = env.ops.CreateAffixProcess(
            env.entry,
            [[Seg(env.t), NC(env.vowels)], AnyPart(), IterationPart(Seg(env.a), 0, 2),
             Boundary("+"), NC(env.voiced)],
            [CopyInput(0), InsertPhones([env.i, Boundary("+")]), CopyInput(1),
             InsertNC(env.vowels), ModifyInput(2, env.voiced)],
            morphType=env.affix)
        assert [x.ClassName for x in p.InputOS] == [
            "PhSequenceContext", "PhVariable", "PhIterationContext",
            "PhSimpleContextBdry", "PhSimpleContextNC"]
        seq = p.InputOS[0]
        assert [c.ClassName for c in seq.MembersRS] == [
            "PhSimpleContextSeg", "PhSimpleContextNC"]
        assert seq.MembersRS[0].FeatureStructureRA is env.t
        it = p.InputOS[2]
        assert (it.Minimum, it.Maximum) == (0, 2)
        assert it.MemberRA.FeatureStructureRA is env.a
        assert p.InputOS[3].FeatureStructureRA is env.plus
        # sequence members and the iteration member live in the owner pool
        assert len(env.pool) == 3
        assert all(c in env.pool.items for c in seq.MembersRS)
        out = list(p.OutputOS)
        assert out[2].ContentRA is p.InputOS[1]
        assert list(out[1].ContentRS) == [env.i, env.plus]
        assert out[3].ContentRA is env.vowels
        assert out[4].ContentRA is p.InputOS[2] and out[4].ModificationRA is env.voiced

    def test_inherits_affix_morph_type_from_lexeme_form(self, env):
        p = env.ops.CreateAffixProcess(env.entry, [AnyPart()], [CopyInput(0)])
        assert p.MorphTypeRA is env.affix

    @pytest.mark.parametrize("label,spec", [
        ("no such part", lambda e: ([Seg(e.t)], [CopyInput(3)])),
        ("negative part", lambda e: ([Seg(e.t)], [CopyInput(-1)])),
        ("empty insert", lambda e: ([Seg(e.t)], [InsertPhones([])])),
        ("word boundary", lambda e: ([Boundary("#")], [CopyInput(0)])),
        ("unknown boundary", lambda e: ([Boundary("@")], [CopyInput(0)])),
        ("modify non-feature", lambda e: ([Seg(e.t)], [ModifyInput(0, e.vowels)])),
        ("alpha constraint", lambda e: ([NC(e.vowels, plus=(object(),))], [CopyInput(0)])),
        ("seg of a class", lambda e: ([Seg(e.vowels)], [CopyInput(0)])),
        ("nc of a phoneme", lambda e: ([NC(e.a)], [CopyInput(0)])),
        ("empty input", lambda e: ([], [CopyInput(0)])),
        ("empty sequence", lambda e: ([[]], [CopyInput(0)])),
        ("phoneme without code", lambda e: ([Seg(_phoneme(None))], [CopyInput(0)])),
        ("insert phoneme without code", lambda e: ([AnyPart()], [InsertPhones([_phoneme(None)])])),
        ("insert a class as phones", lambda e: ([AnyPart()], [InsertPhones([e.vowels])])),
        ("bad iter bounds", lambda e: ([IterationPart(Seg(e.t), 2, 1)], [CopyInput(0)])),
        ("unknown element", lambda e: (["x"], [CopyInput(0)])),
        ("unknown action", lambda e: ([AnyPart()], ["x"])),
        ("late bad action", lambda e: ([AnyPart()], [CopyInput(0), InsertPhones([])])),
    ])
    def test_invalid_spec_writes_nothing(self, env, label, spec):
        i, o = spec(env)
        with pytest.raises(FP_ParameterError):
            env.ops.CreateAffixProcess(env.entry, i, o, morphType=env.affix)
        assert env.entry.AlternateFormsOS.items == []
        assert len(env.pool) == 0
        for factory in env.factories.values():
            assert factory.created == [], label

    def test_stem_morph_type_is_refused(self, env):
        stem = SimpleNamespace(Guid=next(iter(_STEM_MORPH_TYPE_GUIDS)))
        with pytest.raises(FP_ParameterError):
            env.ops.CreateAffixProcess(env.entry, [AnyPart()], [CopyInput(0)],
                                       morphType=stem)
        assert env.entry.AlternateFormsOS.items == []

    def test_requires_write_enabled(self, env):
        env.project.writeEnabled = False
        with pytest.raises(FP_ReadOnlyError):
            _redup(env)


class TestRead:
    def test_round_trip_through_spec_types(self, env):
        p = env.ops.CreateAffixProcess(
            env.entry,
            [[Seg(env.t), NC(env.vowels)], AnyPart(), IterationPart(Seg(env.a), 1, -1),
             Boundary("+")],
            [CopyInput(0), InsertPhones([env.i, Boundary("+")]),
             InsertNC(env.vowels), ModifyInput(2, env.voiced)],
            morphType=env.affix)
        got = env.ops.GetAffixProcess(p)
        assert got["input"][0][0].phoneme is env.t
        assert got["input"][0][1].natural_class is env.vowels
        assert got["input"][1] == AnyPart()
        assert got["input"][2].minimum == 1 and got["input"][2].maximum == -1
        assert got["input"][2].element.phoneme is env.a
        assert got["input"][3].marker == "+"
        assert got["output"][0] == CopyInput(0)
        assert got["output"][1].items[0] is env.i
        assert got["output"][1].items[1] == Boundary("+")
        assert got["output"][2].natural_class is env.vowels
        assert got["output"][3].index == 2 and got["output"][3].natural_class is env.voiced

    def test_non_process_is_refused(self, env):
        with pytest.raises(FP_ParameterError):
            env.ops.GetAffixProcess(env.entry.LexemeFormOA)


class TestSet:
    def test_replace_both_cleans_pool(self, env):
        p = env.ops.CreateAffixProcess(
            env.entry, [[Seg(env.t), Seg(env.a)], IterationPart(Seg(env.i))],
            [CopyInput(0), CopyInput(1)], morphType=env.affix)
        assert len(env.pool) == 3
        env.ops.SetAffixProcess(p, [AnyPart()], [CopyInput(0)])
        assert len(env.pool) == 0
        assert [x.ClassName for x in p.InputOS] == ["PhVariable"]
        assert [x.ClassName for x in p.OutputOS] == ["MoCopyFromInput"]
        assert p.OutputOS[0].ContentRA is p.InputOS[0]

    def test_output_only_keeps_input(self, env):
        p = _redup(env)
        kept = p.InputOS[0]
        env.ops.SetAffixProcess(p, output_parts=[InsertPhones([env.i])])
        assert p.InputOS[0] is kept
        assert [x.ClassName for x in p.OutputOS] == ["MoInsertPhones"]

    def test_input_only_with_dangling_kept_output_is_refused(self, env):
        p = env.ops.CreateAffixProcess(
            env.entry, [AnyPart(), AnyPart()], [CopyInput(1)], morphType=env.affix)
        with pytest.raises(FP_ParameterError):
            env.ops.SetAffixProcess(p, input_parts=[Seg(env.t)])
        assert len(p.InputOS) == 2 and len(p.OutputOS) == 1

    def test_input_only_keeps_valid_outputs(self, env):
        p = env.ops.CreateAffixProcess(
            env.entry, [AnyPart(), AnyPart()],
            [CopyInput(0), InsertPhones([env.i, Boundary("+")]),
             ModifyInput(1, env.voiced), InsertNC(env.vowels)],
            morphType=env.affix)
        before = env.ops.GetAffixProcess(p)["output"]
        env.ops.SetAffixProcess(p, input_parts=[Seg(env.t), AnyPart()])
        assert [x.ClassName for x in p.InputOS] == ["PhSimpleContextSeg", "PhVariable"]
        assert env.ops.GetAffixProcess(p)["output"] == before
        assert p.OutputOS[0].ContentRA is p.InputOS[0]
        assert p.OutputOS[2].ContentRA is p.InputOS[1]

    def test_bad_output_leaves_everything(self, env):
        p = env.ops.CreateAffixProcess(
            env.entry, [[Seg(env.t), Seg(env.a)]], [CopyInput(0)], morphType=env.affix)
        with pytest.raises(FP_ParameterError):
            env.ops.SetAffixProcess(p, [AnyPart()], [CopyInput(5)])
        assert p.InputOS[0].ClassName == "PhSequenceContext" and len(env.pool) == 2


class TestCodeTextChecks:
    def test_boundary_without_code_text_is_refused(self, env):
        env.plus.CodesOS.items.clear()
        before = len(env.entry.AlternateFormsOS)
        with pytest.raises(FP_ParameterError):
            env.ops.CreateAffixProcess(
                env.entry, [Boundary("+")], [CopyInput(0)], morphType=env.affix)
        assert len(env.entry.AlternateFormsOS) == before and len(env.pool) == 0

    def test_segments_class_member_without_code_text_is_refused(self, env):
        env.vowels.SegmentsRC.append(_phoneme(""))
        with pytest.raises(FP_ParameterError):
            env.ops.CreateAffixProcess(
                env.entry, [[Seg(env.t), NC(env.vowels)]], [CopyInput(0)],
                morphType=env.affix)
        assert len(env.pool) == 0 and not env.entry.AlternateFormsOS.items


class TestPartsAndDelete:
    def test_move_output_and_input(self, env):
        p = env.ops.CreateAffixProcess(
            env.entry, [AnyPart(), Seg(env.t)], [CopyInput(1), CopyInput(0)],
            morphType=env.affix)
        seg, var = p.InputOS[1], p.InputOS[0]
        env.ops.MoveAffixProcessPart(p, "input", 1, 0)
        assert list(p.InputOS) == [seg, var]
        # outputs still point at the same parts
        assert env.ops.GetAffixProcess(p)["output"] == [CopyInput(0), CopyInput(1)]
        env.ops.MoveAffixProcessPart(p, "output", 0, 1)
        assert env.ops.GetAffixProcess(p)["output"] == [CopyInput(1), CopyInput(0)]

    @pytest.mark.parametrize("side,a,b", [
        ("input", 0, 5), ("output", -1, 0), ("middle", 0, 0), ("input", True, 0)])
    def test_move_bad_arguments(self, env, side, a, b):
        p = _redup(env)
        with pytest.raises(FP_ParameterError):
            env.ops.MoveAffixProcessPart(p, side, a, b)

    def test_remove_input_in_use_is_refused_and_unused_removed(self, env):
        p = env.ops.CreateAffixProcess(
            env.entry, [AnyPart(), [Seg(env.t), Seg(env.a)]], [CopyInput(0)],
            morphType=env.affix)
        with pytest.raises(FP_ParameterError):
            env.ops.RemoveAffixProcessPart(p, "input", 0)
        assert len(p.InputOS) == 2
        env.ops.RemoveAffixProcessPart(p, "input", 1)
        assert len(p.InputOS) == 1 and len(env.pool) == 0
        env.ops.RemoveAffixProcessPart(p, "output", 0)
        assert len(p.OutputOS) == 0

    def test_delete_removes_pool_members(self, env):
        p = env.ops.CreateAffixProcess(
            env.entry, [[Seg(env.t), Seg(env.a)], IterationPart(Seg(env.i))],
            [CopyInput(0)], morphType=env.affix)
        assert len(env.pool) == 3
        env.ops.Delete(p)
        assert env.entry.AlternateFormsOS.items == []
        assert len(env.pool) == 0

    def test_move_alternate(self, env):
        first = _redup(env)
        second = _redup(env)
        env.ops.MoveAlternate(second, 0)
        assert env.entry.AlternateFormsOS.items == [second, first]
        with pytest.raises(FP_ParameterError):
            env.ops.MoveAlternate(second, 2)
        with pytest.raises(FP_ParameterError):
            env.ops.MoveAlternate(env.entry.LexemeFormOA, 0)
