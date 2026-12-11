# HermitCrab grammar import

`flexicon.importers.hermitcrab.ImportHermitCrabGrammar(grammar_xml, project_dir, name)`
creates a new FieldWorks project from a HermitCrabInput `grammar.xml`.
CLI: `python -m flexicon.importers.hermitcrab <grammar.xml> <out-dir> [--name N]`.
Exit codes: 0 imported, 1 usage, 2 failed (project removed), 7 refused (nothing written).

The import is all or nothing: the grammar is fully parsed and validated first (a refusal
raises before any write); a failure while writing deletes the half-made project folder.
The save is part of the contract: if closing the project fails it is removed like a failed
write, and a cleanup error never replaces the original one (it is logged and added to it as a
note). The report holds `counts`, `guid_map` (grammar id to GUID) and `unmapped` (notes about
imported-but-invisible values, for example an inactive co-occurrence rule imported as Disabled);
the CLI also prints each `unmapped` entry to stderr as `NOTE unmapped: ...`.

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
excluded MPR features, `type="require"` co-occurrence, inactive objects (`isActive="no"` anywhere
except a co-occurrence rule, which becomes Disabled),
`AffixTemplate@final="false"` (flexicon has no setter for `IMoInflAffixTemplate.Final`, which
HCLoader.cs:1678 reads), `Stratum@phonologicalRuleOrder="simultaneous"` and
`MorphologicalRule@blockable="false"` (HCLoader never sets either, so a projected project always
holds the default), an MPR group other than the all-features `exceptionFeatures` group (HCLoader
derives its groups), a `CopyFromInput@index` or `InsertSegments@characterDefinitionTable` that
names something other than the rule's own stem or table, non-`+`/`#` boundary
representations, featureless natural classes in contexts, duplicate ids, and a derivational
rule with no required part of speech.

## Not yet

Affix processes (fx-08 authoring exists but the importer refuses them), compound rules (fx-06),
head features (fx-07), stem names, metathesis, strata layout.

Every attribute the DTD allows on a covered element is either read, mapped, or refused by named
path (`UNMAPPED_DEFAULTS` and the `audit_attributes` catch-all in `hermitcrab_parse.py`). The offline
test `test_no_attribute_is_silently_dropped` changes each one in turn and fails if the model does not
change and the grammar is not refused.

## Verification

`tools/hcxml_norm_diff.py` normalises two HCLoader projections and diffs them. Every id and
IDREF(S) value is resolved to a content key (name, gloss, form or MorphemeId; an index only breaks
ties between identical elements, which are then told apart by what refers to them), so a rule that
points at the wrong natural class, MPR feature, allomorph, morpheme or slot rule is a diff, and a
reference that resolves to nothing is an error. Order is kept for ordered lists (template slots,
subrules, contexts, a stratum's phonological rules, co-occurrence member lists); only unordered
collections are sorted, each named with its reason in the file: feature values, symbols, class
members, MPR features, entries and rules as collections, the rules held by one slot
(`IMoInflAffixSlot.Affixes` is an LCM reference collection, so its order is creation order, not
data) and a stratum's `morphologicalRules` when its order is `unordered`. The tool is tested offline
by `tests/operations/test_fx09_hcxml_norm_diff.py` (mis-wired MPR feature, natural class,
co-occurrence allomorphs and morphemes, reversed direction, wrong rule in a slot, reordered slot).

`tools/hc_import_survey.py` reproduces the all-grammars table (see
`specs/fx09-hermitcrab-import/evidence/live-fx09.md`):

    export FLEXICON_LCM_DIR=...  FPC_DIR=<fpc checkout>  HC_PROJECT_DLL=<built tools/hc-project HcProject.dll>
    python tools/hc_import_survey.py

`tests/operations/test_fx09_hermitcrab_import_live.py` imports fpc grammars, projects both the
result and the existing witness with hc-project and compares.
