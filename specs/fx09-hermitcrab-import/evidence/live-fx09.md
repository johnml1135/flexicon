# fx-09 live evidence: HermitCrab grammar import

Commands (run in the fx-09 worktree; `FPC_DIR` is an fpc checkout, `HC_PROJECT_DLL` its built `tools/hc-project`):

    export PATH=<flexicon venv>/bin:$PATH
    export FLEXICON_LCM_DIR=<net8 LCM assemblies, docs/LINUX.md>
    export FPC_DIR=<fpc checkout> HC_PROJECT_DLL=<fpc>/tools/hc-project/bin/Release/net8.0/HcProject.dll
    export FLEXLIBS_REQUIRE_LIVE=1
    python -m pytest tests/operations/test_fx09_hermitcrab_import_live.py -m requires_live_project -q
    python tools/hc_import_survey.py          # the survey below

run_mode: live (`tests/live_status.json` shows `"run_mode": "live"`; the file is gitignored, so the value is recorded here).
Result: 7 passed (5 import-versus-witness projections, refusal writes nothing, injected failure removes the project).

Pre-state: no project. Post-state, read back from a fresh `OpenProject` of each imported project and compared with
the numbers in the grammar.xml itself (not the importer's own counts): phoneme count = `len(model.phonemes)`, LexEntry
count = stem entries + affix rules, natural class count = segment + feature classes. The HCLoader projections of the new
project and of the existing fpc witness are then equal after `tools/hcxml_norm_diff.py`, which now resolves every id
reference to a content key (a mis-wired natural class, MPR feature, allomorph, morpheme or slot rule is a diff, an unresolved
reference an error; `tests/operations/test_fx09_hcxml_norm_diff.py`, 23 tests, no FieldWorks).

## Survey over all 48 fpc grammars with a witness (CLI import, hc-project projection of both, normalised diff)

fpc main 95645415 (`fieldworks-parser-conformance`), flexicon fx-09 head after the fixes. Reproduce with
`python tools/hc_import_survey.py`. **identical 37, differ 0, refused 11, failed 0.**

Refused rows give the construct refused (an element path under `HermitCrabInput/Language/` and the reason, shortened).

| grammar | result | detail |
|---|---|---|
| edge-cases/adhoc-prohibition-affix-environment-copies | refused | `MorphologicalOutput`: a circumfix output is not yet imported (unsupported) |
| edge-cases/adhoc-prohibition-variant-enclitic-first | refused | `Strata/Stratum[Clitics_enclitic-first]`: the grammar has 2 strata besides Surface (Main_enclitic-first, Clitics_enclitic-first); only one is importable: the HC/Strata layout moves items with HCLoader.MoveMatchingItems, which leav |
| edge-cases/adhoc-prohibition-variant-msa-copies | identical |  |
| edge-cases/adhoc-prohibition-whynot | identical |  |
| edge-cases/alias-output-with-features | identical |  |
| edge-cases/allomorph-prohibition-merged-alternatives | identical |  |
| edge-cases/alpha-variable-name-collision | identical |  |
| edge-cases/boundary-narrowing-probe | identical |  |
| edge-cases/class-to-class-voicing-pair-rule | identical |  |
| edge-cases/deep-optional-affix-nesting | identical |  |
| edge-cases/deletion-cells-cascade | refused | `PhonologicalRuleDefinitions/MetathesisRule[swap_sta3]`: metathesis rules are not yet imported (flexicon has no authoring for PhMetathesisRule) (unsupported) |
| edge-cases/deletion-elsewhere-pair-root-recovery | identical |  |
| edge-cases/deletion-reinserted-feature-unapply | identical |  |
| edge-cases/diacritic-segments | identical |  |
| edge-cases/empty-required-template-slot | refused | `MorphologicalPhonologicalRuleFeatureGroup`: group "lexEntryInflTypes" is not importable: HCLoader derives its groups (only exceptionFeatures, all exception features, can be reproduced) (unsupported) |
| edge-cases/epenthesis-fed-merge | identical |  |
| edge-cases/expansion-overlapping-targets | identical |  |
| edge-cases/feature-rule-before-merge | identical |  |
| edge-cases/featureless-target | identical |  |
| edge-cases/fw-metathesis-switch-indices | refused | `MorphologicalPhonologicalRuleFeatureGroup`: group "lexEntryInflTypes" is not importable: HCLoader derives its groups (only exceptionFeatures, all exception features, can be reproduced) (unsupported) |
| edge-cases/geminate-under-merge | identical |  |
| edge-cases/iterative-epenthesis-cascade | identical |  |
| edge-cases/loader-pattern-shapes | identical |  |
| edge-cases/merge-subrules-pos-template | identical |  |
| edge-cases/merge-then-metathesis | refused | `PhonologicalRuleDefinitions/MetathesisRule[mtTS]`: metathesis rules are not yet imported (flexicon has no authoring for PhMetathesisRule) (unsupported) |
| edge-cases/partial-feature-literal-output | identical |  |
| edge-cases/pattern-root-required-environment | identical |  |
| edge-cases/right-to-left-segments-environment | refused | `OptionalSegmentSequence`: an optional or iterated context in a phonological rule is not yet imported (flexicon's rule contexts hold simple contexts only; iteration exists for affix processes) (unsupported) |
| edge-cases/simultaneous-epenthesis-cascade | identical |  |
| edge-cases/simultaneous-partial-segment-focus | identical |  |
| edge-cases/standalone-combining-mark | identical |  |
| edge-cases/strrep-rewrite-unapplication | identical |  |
| edge-cases/template-category-sharing | identical |  |
| edge-cases/two-merges-cascade-env | identical |  |
| edge-cases/unbounded-iterative-quantifier-expansion | refused | `OptionalSegmentSequence`: an optional or iterated context in a phonological rule is not yet imported (flexicon's rule contexts hold simple contexts only; iteration exists for affix processes) (unsupported) |
| languages/suffixing-evidential-adjacency-chain | identical |  |
| stress/edge-cases/affix-edge-environments | identical |  |
| stress/edge-cases/athabaskan-prefix-complex | identical |  |
| stress/edge-cases/bantu-extension-chain | identical |  |
| stress/edge-cases/bantu-extension-required-slot | refused | `Strata/Stratum[Main]`: derivational rule "mrEX1" has no requiredPartsOfSpeech (flexicon's MSA.CreateDerivAff needs the input category) (unsupported) |
| stress/edge-cases/derivation-chain-homophone-roots | refused | `Strata/Stratum[Main]`: derivational rule "mrDR1" has no requiredPartsOfSpeech (flexicon's MSA.CreateDerivAff needs the input category) (unsupported) |
| stress/edge-cases/early-lexicon-agglutinative | refused | `OptionalSegmentSequence`: an optional or iterated context in a phonological rule is not yet imported (flexicon's rule contexts hold simple contexts only; iteration exists for affix processes) (unsupported) |
| stress/edge-cases/excluded-cooccurrence | identical |  |
| stress/edge-cases/prefix-class-density | identical |  |
| stress/edge-cases/required-template-slot | identical |  |
| stress/edge-cases/stem-edge-gating-austronesian-nasal-prefix | identical |  |
| stress/edge-cases/stem-edge-gating-bantu-concord | identical |  |
| stress/edge-cases/stem-edge-gating-zero-allomorphs | identical |  |

## How the numbers were earned

The first complete run with the repaired comparison (ids resolved to content keys, order kept everywhere it was not yet
known to be arbitrary) reported identical 22, differ 15, refused 11. None of the 15 was a mis-wiring. Each was a difference in a
collection whose order is not data, which the old comparison had hidden by sorting everything. Classified by the first differing
line, and confirmed by the single fix that cleared each group:

- the rules held by one template slot (`IMoInflAffixSlot.Affixes` is a reference collection, projected in creation order; in
  diacritic-segments the witness projects `-ta -s` for a grammar.xml that lists `rPl rDim`): 6 grammars (diacritic-segments,
  suffixing-evidential-adjacency-chain, athabaskan-prefix-complex, bantu-extension-chain, excluded-cooccurrence,
  required-template-slot);
- a stratum's `morphologicalRules` list, a set when `morphologicalRuleOrder` is `unordered` (HCLoader makes every stratum
  unordered): 4 grammars (boundary-narrowing-probe and the three stem-edge-gating grammars);
- entries with the same morpheme id or gloss whose tie-break by document order disagreed with the witness: 4 grammars
  (alias-output-with-features, partial-feature-literal-output, merge-subrules-pos-template, adhoc-prohibition-variant-msa-copies);
  fixed by keying an entry by morpheme id, POS and first form;
- two content-identical subrules of one rule (allomorph-prohibition-merged-alternatives: sag and tag each exclude one of two
  identical `+d` subrules, and the witness and the import label the twins in opposite order): 1 grammar; twins are told apart by
  what refers to them, so a swap is not a diff while pointing both prohibitions at one twin is (`TestInterchangeableTwins`).

An earlier, even stricter run also showed that the feature values of one segment come out in guid order (alpha-variable-name-collision
differed between two imports of the same grammar), so feature values are compared as a set.

Deviation from the brief: the order of rules *within a slot* is not compared, because the data model keeps no such order (the
witness itself reverses it). Which rules a slot holds, and the order of the slots in a template, are compared (tests: wrong rule in a
slot, reordered slot). No importer bug was found by the survey; one importer gap was: a `CopyFromInput@index` and an
`InsertSegments@characterDefinitionTable` were read nowhere, and the `MorphologicalPhonologicalRuleFeatureGroup` membership was
dropped; all three are now checked (see `docs/HERMITCRAB_IMPORT.md`). Two grammars that were refused for their Clitics stratum
are now refused earlier for their `lexEntryInflTypes` MPR group, which HCLoader derives and flexicon cannot author.

## Offline gate

`python -m pytest -m "not requires_live_project" -q`: 3689 passed, 37 skipped (includes the new
test_fx09_hcxml_norm_diff, test_fx09_hermitcrab_refusals_offline and test_fx09_hermitcrab_allornothing_offline).
