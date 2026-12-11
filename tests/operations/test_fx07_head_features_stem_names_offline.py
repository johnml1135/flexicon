#
#   test_fx07_head_features_stem_names_offline.py
#
#   Offline (mocked) coverage for head-feature writers on MSAs
#   (SetFeatures/ClearFeatures/Set*Features), stem-name writers on POS
#   (CreateStemName, regions, DeleteStemName) and the POS default
#   inflection class. Live proof: test_fx07_head_features_stem_names_live.py.
#
#   Platform: Python.NET, FieldWorks 9+
#   Copyright 2026
#

import contextlib
from types import SimpleNamespace

import pytest

from flexicon.code.FLExProject import FP_ParameterError, FP_ReadOnlyError
from flexicon.code.Grammar.POSOperations import POSOperations
from flexicon.code.Lexicon.MSAOperations import MSAOperations

F1, V1, V2 = "feat-1", "val-1", "val-2"
F2, V3 = "feat-2", "val-3"   # a second closed feature and its own value
CF = "cfeat"                 # a complex feature
POSG = "pos-guid"            # not a feature definition


def _fs_objects():
    f1 = SimpleNamespace(ClassName="FsClosedFeature", Guid=F1)
    f2 = SimpleNamespace(ClassName="FsClosedFeature", Guid=F2)
    return {
        F1: f1, F2: f2,
        CF: SimpleNamespace(ClassName="FsComplexFeature", Guid=CF),
        V1: SimpleNamespace(ClassName="FsSymFeatVal", Guid=V1, Owner=f1),
        V2: SimpleNamespace(ClassName="FsSymFeatVal", Guid=V2, Owner=f1),
        V3: SimpleNamespace(ClassName="FsSymFeatVal", Guid=V3, Owner=f2),
        POSG: SimpleNamespace(ClassName="PartOfSpeech", Guid=POSG),
    }


class _Seq:
    def __init__(self, items=None):
        self.items = list(items or [])

    @property
    def Count(self):
        return len(self.items)

    def Add(self, x):
        self.items.append(x)

    def Remove(self, x):
        self.items.remove(x)

    def __iter__(self):
        return iter(list(self.items))


def _ms():
    store = {}
    return SimpleNamespace(
        store=store,
        set_String=lambda ws, s: store.__setitem__(ws, s),
    )


def _wire(ops, monkeypatch):
    known = _fs_objects()
    monkeypatch.setattr(ops, "_Resolve", lambda o, cls, allow_none=False: o)
    monkeypatch.setattr(ops, "_TransactionCM",
                        lambda label: contextlib.nullcontext())
    monkeypatch.setattr(
        ops, "_ResolveFsByGuid",
        lambda g, kind=None: known.get(g))


def _project(write=True, factories=None):
    return SimpleNamespace(
        writeEnabled=write,
        project=SimpleNamespace(
            DefaultAnalWs=7,
            ServiceLocator=SimpleNamespace(
                GetService=lambda iface: (factories or {}).get(iface)),
        ),
    )


# ---------------- MSA head features ----------------

@pytest.fixture
def msa_env(monkeypatch):
    ops = MSAOperations(_project())
    _wire(ops, monkeypatch)
    msa = SimpleNamespace(ClassName="MoStemMsa", MsFeaturesOA="old")
    applied = []
    monkeypatch.setattr(ops, "_ResolveFeatureStrucOwner",
                        lambda m, slot=None: (m, "MsFeaturesOA"))
    monkeypatch.setattr(
        ops, "_ApplyFeatureStruc",
        lambda owner, prop, spec, struct_guid=None, on_unresolved=None,
        label=None: applied.append((owner, prop, spec, struct_guid, label)))
    monkeypatch.setattr(ops, "_MSAOperations__MsaForFeatures", lambda x: x,
                        raising=False)
    return ops, msa, applied


class TestMsaHeadFeatures:
    def test_set_features_replaces_and_envelopes(self, msa_env):
        ops, msa, applied = msa_env
        ops.SetFeatures(msa, {F1: V1}, struct_guid="g")
        assert msa.MsFeaturesOA is None  # dropped before re-create
        (owner, prop, spec, guid, label), = applied
        assert prop == "MsFeaturesOA" and guid == "g"
        assert spec == {"TypeGuid": None, "specs": {F1: V1}}
        assert "MoStemMsa" in label

    def test_nested_spec_is_enveloped_recursively(self, msa_env):
        ops, msa, applied = msa_env
        ops.SetFeatures(msa, {CF: {F1: V2}})
        assert applied[0][2]["specs"][CF] == {
            "TypeGuid": None, "specs": {F1: V2}}

    def test_unknown_guid_raises_before_mutation(self, msa_env):
        ops, msa, applied = msa_env
        with pytest.raises(FP_ParameterError):
            ops.SetFeatures(msa, {F1: "nope"})
        assert msa.MsFeaturesOA == "old" and not applied

    @pytest.mark.parametrize("spec", [
        {POSG: V1},                  # a POS, not a feature definition
        {F1: POSG},                  # value is not a symbolic value
        {F1: V3},                    # value belongs to another feature
        {F1: {F1: V1}},              # nested spec on a closed feature
        {F1: V1, F1.upper(): V2},    # keys differ only by case
    ])
    def test_wrong_type_or_membership_refused_before_mutation(
            self, msa_env, spec):
        ops, msa, applied = msa_env
        with pytest.raises(FP_ParameterError) as exc:
            ops.SetFeatures(msa, spec)
        assert msa.MsFeaturesOA == "old" and not applied
        assert any(g in str(exc.value) for g in (POSG, V3, F1, F1.upper()))

    def test_valid_value_of_its_feature_accepted(self, msa_env):
        ops, msa, applied = msa_env
        ops.SetFeatures(msa, {F1: V1, F2: V3})
        assert applied and msa.MsFeaturesOA is None

    def test_non_dict_spec_rejected(self, msa_env):
        ops, msa, applied = msa_env
        with pytest.raises(FP_ParameterError):
            ops.SetFeatures(msa, [(F1, V1)])

    def test_read_only_refused(self, msa_env):
        ops, msa, applied = msa_env
        ops.project.writeEnabled = False
        with pytest.raises(FP_ReadOnlyError):
            ops.SetFeatures(msa, {F1: V1})
        assert not applied

    def test_clear_features(self, msa_env):
        ops, msa, _ = msa_env
        ops.ClearFeatures(msa)
        assert msa.MsFeaturesOA is None

    def test_class_specific_wrapper_rejects_wrong_class(self, msa_env):
        ops, msa, applied = msa_env
        with pytest.raises(FP_ParameterError):
            ops.SetInflAffFeatures(msa, {F1: V1})
        assert not applied

    def test_deriv_slots_are_passed(self, monkeypatch):
        ops = MSAOperations(_project())
        _wire(ops, monkeypatch)
        msa = SimpleNamespace(ClassName="MoDerivAffMsa",
                              FromMsFeaturesOA=None, ToMsFeaturesOA=None)
        slots = []
        monkeypatch.setattr(ops, "_MSAOperations__MsaForFeatures", lambda x: x,
                            raising=False)
        monkeypatch.setattr(
            ops, "_ResolveFeatureStrucOwner",
            lambda m, slot=None: (slots.append(slot), (m, slot + "X"))[1])
        monkeypatch.setattr(ops, "_ApplyFeatureStruc", lambda *a, **k: None)
        ops.SetDerivFromFeatures(msa, {F1: V1})
        ops.SetDerivToFeatures(msa, {F1: V1})
        assert slots == ["From", "To"]

    def test_unclassified_msa_refused(self, monkeypatch):
        ops = MSAOperations(_project())
        _wire(ops, monkeypatch)
        msa = SimpleNamespace(ClassName="MoUnclassifiedAffixMsa")
        monkeypatch.setattr(ops, "_MSAOperations__MsaForFeatures", lambda x: x,
                            raising=False)
        # real resolver raises FP_ParameterError for classes outside the table
        with pytest.raises(FP_ParameterError):
            ops.SetFeatures(msa, {F1: V1})


# ---------------- POS stem names ----------------

class _Factory:
    def __init__(self, make):
        self.make = make

    def Create(self):
        return self.make()


@pytest.fixture
def pos_env(monkeypatch):
    import flexicon.code.Grammar.POSOperations as m
    factories = {
        m.IMoStemNameFactory: _Factory(lambda: SimpleNamespace(
            ClassName="MoStemName", Guid="sn", Name=_ms(),
            Abbreviation=_ms(), RegionsOC=_Seq([SimpleNamespace(IsEmpty=True)]),
            Owner=None)),
        m.IFsFeatStrucFactory: _Factory(
            lambda: SimpleNamespace(ClassName="FsFeatStruc")),
        m.IFsClosedValueFactory: _Factory(object),
    }
    ops = POSOperations(_project(factories=factories))
    _wire(ops, monkeypatch)
    monkeypatch.setattr(m, "TsStringUtils",
                        SimpleNamespace(MakeString=lambda t, ws: t))
    applied = []
    monkeypatch.setattr(ops, "_CastFsFeatStruc", lambda r: r)
    monkeypatch.setattr(
        ops, "_ApplyFeatureStrucSpecMap",
        lambda struct, spec, on_unresolved, label, cvf: applied.append(
            (struct, spec, on_unresolved)))
    class _FakeMembers:
        def __init__(self, owner, prop):
            self.seq = getattr(owner, prop)

        def require(self, item):
            assert item in self.seq.items
            return item

        def remove(self, item):
            self.seq.Remove(item)

    monkeypatch.setattr(ops, "_Members", lambda o, p: _FakeMembers(o, p))
    pos = SimpleNamespace(ClassName="PartOfSpeech", Hvo=1,
                          StemNamesOC=_Seq(), Owner=None,
                          DefaultInflectionClassRA=None)
    return ops, pos, applied


class TestStemNames:
    def test_create_with_two_regions(self, pos_env):
        ops, pos, applied = pos_env
        sn = ops.CreateStemName(pos, "short", "sh",
                                regions=[{F1: V1}, {F1: V2}])
        assert pos.StemNamesOC.items == [sn]
        assert sn.Name.store == {7: "short"}
        assert sn.Abbreviation.store == {7: "sh"}
        assert sn.RegionsOC.Count == 2
        assert [a[1]["specs"] for a in applied] == [{F1: V1}, {F1: V2}]
        assert all(a[2] == "raise" for a in applied)

    def test_seeded_empty_region_removed_when_regions_given(self, pos_env):
        ops, pos, _ = pos_env
        sn = ops.CreateStemName(pos, "a", regions=[{F1: V1}])
        assert sn.RegionsOC.Count == 1
        assert not any(getattr(r, "IsEmpty", False)
                       for r in sn.RegionsOC.items)

    def test_regions_empty_list_means_exactly_none(self, pos_env):
        ops, pos, _ = pos_env
        sn = ops.CreateStemName(pos, "a", regions=[])
        assert sn.RegionsOC.Count == 0

    def test_seeded_empty_region_kept_when_regions_omitted(self, pos_env):
        ops, pos, _ = pos_env
        sn = ops.CreateStemName(pos, "a")
        assert sn.RegionsOC.Count == 1 and sn.RegionsOC.items[0].IsEmpty

    def test_bad_region_validated_before_anything_created(self, pos_env):
        ops, pos, applied = pos_env
        with pytest.raises(FP_ParameterError):
            ops.CreateStemName(pos, "x", regions=[{F1: V1}, {F1: "bad"}])
        assert pos.StemNamesOC.Count == 0 and not applied

    def test_empty_name_rejected(self, pos_env):
        ops, pos, _ = pos_env
        with pytest.raises(FP_ParameterError):
            ops.CreateStemName(pos, "  ")

    def test_read_only_refused(self, pos_env):
        ops, pos, _ = pos_env
        ops.project.writeEnabled = False
        with pytest.raises(FP_ReadOnlyError):
            ops.CreateStemName(pos, "x")
        with pytest.raises(FP_ReadOnlyError):
            ops.DeleteStemName(object())

    def test_set_text_and_abbreviation(self, pos_env):
        ops, pos, _ = pos_env
        sn = ops.CreateStemName(pos, "a")
        ops.SetStemNameText(sn, "b")
        ops.SetStemNameAbbreviation(sn, "bb")
        assert sn.Name.store[7] == "b" and sn.Abbreviation.store[7] == "bb"

    def test_add_remove_replace_regions(self, pos_env):
        ops, pos, _ = pos_env
        sn = ops.CreateStemName(pos, "a", regions=[])
        ops.AddStemNameRegion(sn, {F1: V1})
        ops.AddStemNameRegion(sn, {F1: V2})
        assert sn.RegionsOC.Count == 2
        ops.RemoveStemNameRegion(sn, 0)
        assert sn.RegionsOC.Count == 1
        with pytest.raises(FP_ParameterError):
            ops.RemoveStemNameRegion(sn, 5)
        ops.SetStemNameRegions(sn, [{F1: V1}, {F1: V2}, {F1: V1}])
        assert sn.RegionsOC.Count == 3

    def test_set_regions_bad_spec_keeps_existing(self, pos_env):
        ops, pos, _ = pos_env
        sn = ops.CreateStemName(pos, "a", regions=[{F1: V1}])
        with pytest.raises(FP_ParameterError):
            ops.SetStemNameRegions(sn, [{F1: "bad"}])
        assert sn.RegionsOC.Count == 1

    def test_delete_removes_from_pos(self, pos_env):
        ops, pos, _ = pos_env
        sn = ops.CreateStemName(pos, "a")
        sn.Owner = pos
        ops.DeleteStemName(sn)
        assert pos.StemNamesOC.Count == 0

    def test_delete_without_owner_pos_refused(self, pos_env):
        ops, pos, _ = pos_env
        sn = ops.CreateStemName(pos, "a")
        with pytest.raises(FP_ParameterError):
            ops.DeleteStemName(sn)


class TestDefaultInflectionClass:
    def test_set_and_clear(self, pos_env):
        ops, pos, _ = pos_env
        ic = SimpleNamespace(ClassName="MoInflClass", Owner=pos)
        ops.SetDefaultInflectionClass(pos, ic)
        assert ops.GetDefaultInflectionClass(pos) is ic
        ops.SetDefaultInflectionClass(pos, None)
        assert pos.DefaultInflectionClassRA is None

    def test_nested_class_accepted(self, pos_env):
        ops, pos, _ = pos_env
        parent_ic = SimpleNamespace(ClassName="MoInflClass", Owner=pos)
        sub = SimpleNamespace(ClassName="MoInflClass", Owner=parent_ic)
        ops.SetDefaultInflectionClass(pos, sub)
        assert pos.DefaultInflectionClassRA is sub

    def test_foreign_class_refused(self, pos_env):
        ops, pos, _ = pos_env
        other = SimpleNamespace(ClassName="PartOfSpeech", Hvo=99, Owner=None)
        ic = SimpleNamespace(ClassName="MoInflClass", Owner=other)
        with pytest.raises(FP_ParameterError):
            ops.SetDefaultInflectionClass(pos, ic)
        assert pos.DefaultInflectionClassRA is None
