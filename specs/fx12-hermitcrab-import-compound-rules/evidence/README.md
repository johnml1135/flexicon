# fx-12 evidence: compound rules in the HermitCrab import

Surveys re-run on this branch (fpc `origin/main` at d0f4f33, hc-project built in a fresh fpc worktree):

| set | before (fx-11, 637fbe23/50962d98) | after |
|---|---|---|
| 48 witnessed: identical / differ / refused | 37 / 0 / 11 | 37 / 0 / 11 |
| 126 unwitnessed: imported (HCLoader loads, 0 diagnostics) | 18 | 29 |
| all 174 importable | 55 | 66 |

The 11 new imports are the grammars with compound rules (each "N compound rules equal grammar.xml"
by the compound slice of `tools/hcxml_slice_diff.py`): calibration/cal-compounding-large,
compound-max-applications, compound-nonhead-prod-restriction-stacked, compound-nonhead-stem-name
(also 7 head-feature / stem-name constructs), compounding-non-recursive, deletion-cells-compound-three-roots,
fieldworks-compound-rules, fieldworks-default-compounding, head-ambiguous-compounding,
recursive-endocentric-compounding, spelling-coverage-compound-singleton-quote-segment.

No witnessed grammar has a compound rule, so the witnessed table cannot move; it proves the new
code does not change the 48. Refused compound grammars (named): output inflection class and MPR
groups (4), head-input excluded MPR and head features on a compound (2), inserted text other than "+"
(compounding-breadth), a member that is not any-segment (deletion-cells-infix-compound), boundary
representations, strata (4).

Reproduce:

    export FLEXICON_LCM_DIR=...  FPC_DIR=<fpc checkout>  HC_PROJECT_DLL=<built tools/hc-project HcProject.dll>
    python tools/hc_import_survey.py                # 48 witnessed
    python tools/hc_import_survey.py --no-witness   # 126 unwitnessed

Files: survey-witnessed-48.md, survey-unwitnessed-126.md.
