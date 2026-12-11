# Live evidence: fx-06 compound rules

Command (Linux, WSL2):
    export FLEXICON_LCM_DIR=/home/johnm/.local/share/flexicon/lcm
    FLEXLIBS_REQUIRE_LIVE=1 python -m pytest tests/operations/test_fx06_compound_rules_live.py -m requires_live_project -q

run_mode (tests/live_status.json): live
Result: 1 passed

Pre-state: blank project from FLExProject.CreateProject; no compound rules.
Post-state, read from the LCM after CloseProject (save) and reopen:
- MoEndoCompound: HeadLast False, linker "o", left POS Noun, right POS Verb, result POS Noun + inflection class,
  head (left) restrictions [irregular], non-head (right) restrictions [regular]
- MoExoCompound: linker "u", left Verb, right Noun, to-MSA Verb, head (right) restrictions [regular], Disabled True
- after SetHeadLast(True) the head view is the right-hand set; SetLinker(None) clears; CLEAR removes a POS; Delete removes a rule.

Finding: IMoAffixAllomorph.Create() assigned to rule.LinkerOA throws InvalidCastException
(MoForm.SetDefaultValuesAfterInit casts the owner to ILexEntry). The linker is created under a
throwaway LexEntry, moved to the rule, and the entry deleted (0 entries left, verified).
