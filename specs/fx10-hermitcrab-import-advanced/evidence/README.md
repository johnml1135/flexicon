# fx-10 evidence

Reproduce: `python tools/hc_import_survey.py` (witnessed) and `python tools/hc_import_survey.py --no-witness`
(unwitnessed), with `FLEXICON_LCM_DIR`, `FPC_DIR` (fpc checkout) and `HC_PROJECT_DLL` set. fpc commit for the
runs: `364fdb9ebee3f81aa138b9f875d82b875f4fd46a` (origin/main; hc-project built from it, `dotnet build -c Release`). "before" is the fx-09 importer (plus the survey tooling), "after" is this branch.

| Table | before | after |
|---|---|---|
| 48 witnessed grammars: identical / differ / refused | 37 / 0 / 11 | 37 / 0 / 11 |
| 126 unwitnessed grammars: imported and loaded by HCLoader with 0 diagnostics | 11 | 15 |
| all 174 grammar.xml under fpc: importable | 48 (37 + 11) | 52 (37 + 15) |

The four newly importable grammars are all unwitnessed and each has its process slice compared with
grammar.xml (`tools/hcxml_slice_diff.py`; each process subrule keyed by its rule and ordinal, re-run after that keying was added with the same result): `edge-cases/nullable-copy-partition-ltr` (2),
`edge-cases/nullable-copy-partition-rtl` (2), `edge-cases/affix-optional-parts-late-mismatch` (3),
`edge-cases/syncope-redup-optional-vowel-lattice` (6).
What the slice check does NOT compare: the lexical entry, its gloss and MorphemeId; `isActive`; slot, template
and stratum membership and slot direction; MPR feature groups, head and foot features and stem names; every
non-process subrule and its environments; phonology, natural classes and parts of speech outside the rule's POS
pair; morph types other than the reduplication hint; whatever HCLoader adds. A rule renamed alike on both sides
is not seen. "imported" here therefore means: loaded by HCLoader with 0 diagnostics and the process slice equal to
grammar.xml, not that the grammar equals its projection.
The witnessed survey also applies the slice comparison and finds no process subrule in any of the 48.
No witnessed grammar contains an affix process: the largest refused group among them is not an affix-process
group (see the refusal list in the report), so the unlock is in the unwitnessed table.

Refusal reasons among the 111 still-refused unwitnessed grammars (the first refusal of each, grouped by
keyword over the survey file): strata layout 26, MPR group or feature 14, compounding rule 13, head features 10,
metathesis 6, non-`+`/`#` boundary representation 6, circumfix output 4, optional context in a phonological rule 1,
and 31 one-offs (17 of them refused inside a morphological rule, the rest in entries, classes and phonology). Compounding
and head features, the constructs fx-10 was to import next, account for 23 of the 111,; they were
not started (see the report).
