# Live evidence: fx-06 compound rules

Command (Linux, WSL2):
    export FLEXICON_LCM_DIR=/home/johnm/.local/share/flexicon/lcm
    FLEXLIBS_REQUIRE_LIVE=1 python -m pytest tests/operations/test_fx06_compound_rules_live.py -m requires_live_project -q

run_mode (tests/live_status.json): live
Result: 1 passed (re-run after the review fixes, 2026-12-11)

Pre-state: blank project from FLExProject.CreateProject; no compound rules, no lexical entries.
Post-state, read from the LCM after CloseProject (save) and reopen:
- MoEndoCompound: HeadLast False, linker "o", left POS Noun, right POS Verb, result POS Noun + inflection class,
  head (left) restrictions [irregular], non-head (right) restrictions [regular]
- MoExoCompound: linker "u", left Verb, right Noun, to-MSA Verb, head (right) restrictions [regular], Disabled True
- after SetHeadLast(True) the head view is the right-hand set; CLEAR removes a POS; Delete removes a rule.
- Linker: MorphTypeRA is the "infixing interfix" type (GUID 18d9b1c3-b5b6-4c07-b92c-2fe1d2281bd4); the project
  holds 0 lexical entries after the linker is written (throwaway entry gone).
- SetLinker(None): GetLinker is None, rule.LinkerOA is None, and the old linker's GUID is no longer a valid
  object in the object repository (the orphan is deleted).
- Negative cases: SetHeadLast/GetHeadLast on the exocentric rule raise FP_ParameterError; CreateCompoundRule with
  an inflection class as left_pos raises FP_ParameterError; the rule count is unchanged afterwards.
- Duplicate of the endocentric rule: saved, reopened (read-only) and read back: HeadLast True, linker "o" on a new
  linker object with a morph type, left/right/result POS, result inflection class, and left/right production
  restrictions all equal the source's.

Finding: IMoAffixAllomorph.Create() assigned to rule.LinkerOA throws InvalidCastException
(MoForm.SetDefaultValuesAfterInit casts the owner to ILexEntry). The linker is created under a
throwaway LexEntry, moved to the rule, and the entry deleted in a finally (0 entries left, verified).

Cleaner API probe (reflection on SIL.LCModel 11.0.0): IMoAffixAllomorphFactory exposes only Create() (inherited)
and CreateCircumfix(ILexEntry, ILexSense, ITsString, IMoMorphType); IMoAffixProcessFactory exposes nothing
beyond Create(). Neither takes a compound rule as owner, so no direct path exists.
FieldWorks source (/home/johnm/work/FieldWorks): the Parts/layout files define no linker editor (only the
"Linker" entry in basicFilter.xml / ContextHelp.xml), and nothing creates a LinkerOA. The model types Linker as a
MoAffixForm (MasterFieldWorksModel7.0.xml:1044), and FieldWorks defines "infixing interfix" for an element
joining two parts (Src/Common/FwAvalonia/Detail/MorphTypeSwapLogic.cs:88). The morph type choice is therefore a
judgement, not copied from a FLEx-authored compound (Sena 3 has none to compare). Windows: not run.
