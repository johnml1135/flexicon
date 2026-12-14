# fx-13 evidence: MPR feature groups

Surveys run with `tools/hc_import_survey.py` against fpc origin/main d0f4f33 (hc-project built from it).

| survey | fx-12 (before) | fx-13 (after) |
|---|---|---|
| witnessed (48) identical / differ / refused | 37 / 0 / 11 | 37 / 0 / 11 (same 11 grammars; 2 of them now refuse on the Clitics stratum instead of an MPR group) |
| unwitnessed (126) importable / differ / refused | 29 / 0 / 97 | 32 / 2 / 92 as run; the one MPR-slice differ (compound-output-inflection-class: the compound slice compared the output class by id, fixed after the run, rechecked with no diff) leaves 33 / 1 / 92 |
| all fpc importable | 66 of 174 | 70 of 174 |

Refusal-reason tally: the 9 "matchType 'any'" and 5 "group not importable" and 3 "group lists n of m" refusals
are gone; 4 now name "inflectional variant type" use sites (HCLoader.cs 782-795, 1751-1832, 2659-2670), and
the grammars that only declared classes now stop on their other constructs (Clitics strata, metathesis,
featureless classes, process shapes). The remaining differ, `edge-cases/same-form-allomorphs-by-class`, is the
process slice (HCLoader's null-boundary wrap and "Any-fe" class naming in a process input), not the MPR slice
(MPR slice: no diff); it was refused before.

`survey-witnessed-48.md` and `survey-unwitnessed-126.md` are the raw outputs.
