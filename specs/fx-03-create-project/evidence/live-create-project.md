# Live evidence: CreateProject, EnsurePhonemeSet, boundary markers, ParserParameters

Platform: Linux (WSL2), CoreCLR, net8 SIL.LCModel via FLEXICON_LCM_DIR (fx-02 runtime). Windows: NOT run.

Command:
    FLEXLIBS_REQUIRE_LIVE=1 python -m pytest tests/test_create_project_live.py -m requires_live_project -q

run_mode (tests/live_status.json): live
Result: 1 passed

Template match: phoneme set Name+Description "Main phoneme set" (NewLangProj.fwdata 5655), marker Descriptions "Morpheme boundary"/"Word boundary" (489, 1055), ParserParameters XAmple block (4420).

Pre-state: no project (CreateProject on a fresh tmp dir; fr vernacular, en analysis).
Post-state, read back after CloseProject and a read-only reopen:
- file > 10 kB, boundary markers with guids kguidPhRuleMorphBdry/kguidPhRuleWordBdry, representations ['#', '+']
- phonemes ['p'] (Create on the formerly blank project)
- ParserParameters HC MaxRoots=3, NoDefaultCompounding=True, Strata='r1 r2', NotOnClitics=True (default kept),
  XAmple MaxAnalysesToReturn=5, ActiveParser=HC
- second CreateProject of the same name raises FP_ProjectExistsError
PASS
