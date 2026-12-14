#
#   test_fx13_api_additions_offline.py
#
#   Source ratchets for the three operations fx-13 adds: MSA.SetDerivInflectionClass,
#   Variants.CreateInflType, Variants.DeleteType (exercised live by
#   test_fx13_import_mpr_groups_live.py).
#
#   Copyright 2026
#

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2] / "flexicon" / "code" / "Lexicon"


def _src(file, name):
    text = (ROOT / file).read_text(encoding="utf-8")
    m = re.search(r"(def %s\(self.*?)(?=\n    @OperationsMethod|\n    def |\Z)" % name, text, re.DOTALL)
    assert m, name
    return m.group(0)


def test_set_deriv_inflection_class_guards_and_writes_both_sides():
    s = _src("MSAOperations.py", "SetDerivInflectionClass")
    for need in ("_EnsureWriteEnabled", "MoDerivAffMsa", "FromInflectionClassRA", "ToInflectionClassRA",
                 "FP_ParameterError", "_TransactionCM", "allow_none=True"):
        assert need in s
    assert s.index("_EnsureWriteEnabled") < s.index("_TransactionCM")


def test_create_infl_type_makes_a_lexentryinfltype_in_the_variant_list():
    s = _src("VariantOperations.py", "CreateInflType")
    for need in ("_EnsureWriteEnabled", "ILexEntryInflTypeFactory", "VariantEntryTypesOA",
                 "already exists", "_TransactionCM"):
        assert need in s


def test_delete_type_refuses_a_type_in_use_before_removing():
    s = _src("VariantOperations.py", "DeleteType")
    assert s.index("VariantEntryTypesRS") < s.index("_TransactionCM") < s.index(".Remove(")


def test_pyi_stubs_list_the_new_operations():
    assert "def SetDerivInflectionClass(" in (ROOT / "MSAOperations.pyi").read_text(encoding="utf-8")
    v = (ROOT / "VariantOperations.pyi").read_text(encoding="utf-8")
    assert "def CreateInflType(" in v and "def DeleteType(" in v
