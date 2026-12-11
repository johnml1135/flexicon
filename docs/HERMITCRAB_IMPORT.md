# HermitCrab grammar import

`flexicon.importers.hermitcrab.ImportHermitCrabGrammar(grammar_xml, project_dir, name)`
creates a new FieldWorks project from a HermitCrabInput `grammar.xml`.
CLI: `python -m flexicon.importers.hermitcrab <grammar.xml> <out-dir> [--name N]`.
Exit codes: 0 imported, 1 usage, 2 failed (project removed), 7 refused (nothing written).

The import is all or nothing: the grammar is fully parsed and validated first (a refusal
raises before any write); a failure while writing deletes the half-made project folder.
The report holds `counts`, `guid_map` (grammar id to GUID) and `unmapped` (fields ignored).

## Covered

| Construct | Notes |
|---|---|
| Parts of speech, symbolic phonological features | closed features with one symbol per value |
| Phonemes, extra representations, feature values | one CharacterDefinitionTable |
| `+` and `#` boundary markers | seeded by the project |
| Segment and feature natural classes | abbreviation from the name |
| Environments | `/ left _ right` strings, `#` anchors, optional terms |
| Phonological rewrite rules | multi-sub-rule, direction, alpha variables, POS and MPR constraints, boundary conditions |
| Exception (MPR) features | required on MSAs and rules |
| Prefix and suffix morphological rules | one affix entry, alternates from later subrules |
| Affix templates and slots | prefix slots outermost first |
| Derivational affixes | unslotted rules listed by the stratum; need a required POS |
| Stem entries | allomorphs, required environments, gloss or morpheme id |
| Morpheme and allomorph co-occurrence (exclude) | ad hoc prohibitions, adjacency 0-4 |
| Parser parameters | `NoDefaultCompounding`, `AcceptUnspecifiedGraphemes` |

## Refused by name (error path begins `HermitCrabInput/Language/...`)

Strata layouts beyond one main stratum (HCLoader strata defect), Clitics strata, metathesis
rules, optional or iterated contexts in phonological rules, circumfix and other affix-process
outputs (multi-part input), realizational and compounding rules, head features, stem names,
foot features, families, `partial`, `isCliticRule`, `requiredStemName`, `multipleApplication != 1`,
excluded MPR features, `type="require"` co-occurrence, inactive objects, non-`+`/`#` boundary
representations, featureless natural classes in contexts, duplicate ids, and a derivational
rule with no required part of speech.

## Not yet

Affix processes (fx-08 authoring exists but the importer refuses them), compound rules (fx-06),
head features (fx-07), stem names, metathesis, strata layout.

## Verification

`tools/hcxml_norm_diff.py` normalises two HCLoader projections (ids, ordering) and diffs them.
`tests/operations/test_fx09_hermitcrab_import_live.py` imports fpc grammars, projects both the
result and the existing witness with hc-project and compares.
