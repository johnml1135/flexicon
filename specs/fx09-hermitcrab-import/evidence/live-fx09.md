# fx-09 live evidence: HermitCrab grammar import

Command:

    export FLEXICON_LCM_DIR=/home/johnm/.local/share/flexicon/lcm
    export FLEXLIBS_REQUIRE_LIVE=1 HC_PROJECT_DLL=<built tools/hc-project of fpc vendor-hcloader> FPC_DIR=<fpc checkout>
    python -m pytest tests/operations/test_fx09_hermitcrab_import_live.py -m requires_live_project -q

run_mode: live (tests/live_status.json)
Result: 7 passed in 55s (5 import-versus-witness projections, refusal writes nothing, injected failure removes the project).

Pre-state: no project. Post-state read back from a fresh OpenProject: phoneme count and LexEntry count equal the
report's counts for each grammar; HCLoader projections of the new project and of the existing fpc witness are identical
after normalisation (tools/hcxml_norm_diff.py).

## Survey over all 48 fpc witness-bearing grammars (CLI import, project, normalised diff)

Imported and projection-identical to the witness: 37. Refused by name: 11. Imported-but-different: 0. Import failures: 0.

Refused (first refusal per grammar): circumfix output (adhoc-prohibition-affix-environment-copies), Clitics stratum or
more than one main stratum (adhoc-prohibition-variant-enclitic-first, empty-required-template-slot,
early-lexicon-agglutinative), metathesis (deletion-cells-cascade, fw-metathesis-switch-indices, merge-then-metathesis),
optional/iterated context (right-to-left-segments-environment, unbounded-iterative-quantifier-expansion),
derivational rule without requiredPartsOfSpeech (bantu-extension-required-slot, derivation-chain-homophone-roots).

Pass: all 7 live tests. Offline gate: 3473 passed, 37 skipped.
