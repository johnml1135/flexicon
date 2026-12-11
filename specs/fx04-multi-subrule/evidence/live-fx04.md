# Live evidence: fx-04 phonological rules with several sub-rules (Linux)

Feature: `WireRule(rhs_index=)`, `AddSubrule`, `SetSubruleConstraints`,
`MoveSubrule`, `DeleteSubrule`, `GetOrCreateRuleFeature`, `GetSubrules`.

Platform: Linux (WSL2), CoreCLR + net8 SIL.LCModel via `FLEXICON_LCM_DIR`
(docs/LINUX.md). Windows live run: pending.

Command:

    FLEXLIBS_REQUIRE_LIVE=1 python -m pytest tests/operations/test_fx04_multi_subrule_live.py -m requires_live_project -q

run_mode (tests/live_status.json): "live"

Fixture: `blank_sandbox`, a throwaway blank project made by
`FLExProject.CreateProject` in a tempdir and deleted afterwards (the Target
.fwbackup is not needed).

Pre-state: one rule `TEST_FX04_rule` wired with one sub-rule (input NC0,
change NC1, left NC2); four natural classes; a POS and an inflection class.
All checks below re-query the rule by GUID from `PhonRulesOS`.

Read back from the LCM after the writes:
- `RightHandSidesOS.Count == 3` after two `AddSubrule` calls; each sub-rule
  has its own change, contexts and (sub-rule 1) POS limit; `StrucDescOS.Count == 1`
  (rule-level input pattern untouched); sub-rule 2's left context is a
  `PhSequenceContext`.
- `ReqRuleFeatsRC` of sub-rule 1 holds the rule feature GUID returned by
  `GetOrCreateRuleFeature(inflection class)`; a second call returns the same GUID.
- Backward move 2 -> 0: the sequence-context sub-rule is first.
- Forward move 0 -> 1 swaps the first two; moving 0 -> 1 again restores the
  original order (GUID lists compared).
- `DeleteSubrule(0)`: count 3 -> 2 and `PhonologicalDataOA.ContextsOS.Count`
  goes from N to N-2 (members of the multi-element context freed).
- `WireRule(rhs_index=1)` rewires the second sub-rule; count stays 2.

Result: 1 passed in 2.84s -- PASS
Offline: `python -m pytest -m "not requires_live_project" -q` (see PR body for the count)
