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
| Affix processes (fx-10) | a subrule with several input parts and/or an output other than "insert the form, copy the stem": one `MoAffixProcess` allomorph per subrule, see below |
| Affix templates and slots | prefix slots outermost first |
| Derivational affixes | unslotted rules listed by the stratum; need a required POS |
| Stem entries | allomorphs, required environments, gloss or morpheme id |
| Morpheme and allomorph co-occurrence (exclude) | ad hoc prohibitions, adjacency 0-4 |
| Parser parameters | `NoDefaultCompounding`, `AcceptUnspecifiedGraphemes` |

## Refused by name (error path begins `HermitCrabInput/Language/...`)

Strata layouts beyond one main stratum (HCLoader strata defect), Clitics strata, metathesis
rules, optional or iterated contexts in phonological rules, a circumfix output (one input
part, insert-copy-insert; HCLoader reads a circumfix from an entry's prefix and suffix
allomorphs, not from a process), an affix process with an environment, realizational and compounding rules, head features, stem names,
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

## Affix processes (fx-10)

A morphological subrule is a *process* when it is not "one input part and an output that is the
inserted form plus a copy of that part". flexicon authors it with
`AllomorphOperations.CreateAffixProcess`; the parser's `process_subrule` cites each HCLoader line.

| grammar.xml | flexicon spec | HCLoader reads it as |
|---|---|---|
| `OptionalSegmentSequence min=0 max=-1` over a featureless class | `AnyPart` | `IPhVariable`, `AnyStar` (HCLoader.cs 1383-1407) |
| one context (segment, feature or segment class, `+`) | that element | `LoadPatternNode` (2362-2440) |
| several contexts in one part | a list | the same, in order |
| `OptionalSegmentSequence min=m max=n` over one context | `IterationPart` | a quantified node |
| `CopyFromInput index` | `CopyInput(part)` | `IMoCopyFromInput`, named by its part's 1-based position (1409-1470) |
| `InsertSegments` | `InsertPhones` | the first code of each member, concatenated and re-segmented (1437-1456) |
| `InsertSimpleContext` | `InsertNC` | `IMoInsertNC` |
| `ModifyFromInput` with a feature class | `ModifyInput` | `IMoModifyFromInput` |
| `MorphologicalOutput@redupMorphType` prefix or suffix | the entry's morph type | `ReduplicationHint` (1472-1486) |

The subrule that comes last becomes the entry's lexeme form and the earlier ones its alternates
in order (HCLoader enumerates `AlternateFormsOS.Concat(LexemeFormOA)`, so the order the importer
authors them in is the order HCLoader loads them; the importer asserts it after writing).

Refused, each by element path: a `RequiredEnvironments` on a process (HCLoader reads none from a
process allomorph, so the environment would be lost); a bad `redupMorphType`; a copy or modify
`index` that names no input part; duplicate or missing part ids; min other than 0 (or a bound
other than -1) of any-material; a single featureless context; an iterated group of several
contexts; a word boundary or alpha variables in an input part; a modification by a segment class;
an empty or unreadably segmented inserted shape (it must have exactly one segmentation that the
first codes of its members reproduce); a process with one part and one action (HCLoader
does not load it: `IsValidRuleForm`, 549-553); a process in a slot whose direction the
subrules do not give, or a slot mixing directions.

**No witness.** No fpc grammar that has an affix process has a FieldWorks witness, so the import
of these cannot be compared with the whole-project witness the other constructs use. What is
checked instead, strictly, is the slice HCLoader reads back verbatim: `tools/hcxml_slice_diff.py`
compares the process subrules of the imported project's HCLoader projection with the same
subrules of the grammar.xml (ids and references resolved to content keys by the same normaliser;
a copy or modify index becomes the position of the part it names). Each process subrule is keyed
by its rule (the rule's resolved key, from its name with the `-` affix marks HCLoader adds to an affix rule's name removed on both sides) and its ordinal
among that rule's subrules, so a process moved to another rule, inserted texts swapped between
same-POS rules, and reordered subrules are differences. The tool is calibrated offline
(`test_fx10_hcxml_slice_diff.py`: a changed part class, repetition bound, inserted text,
copy target, action order, a missing subrule, texts swapped between rules, a subrule moved to
another rule, reordered subrules and a renamed rule) and the survey applies it to every grammar
it imports.

What the slice check does **not** compare: the lexical entry, its gloss and MorphemeId (a projection has none on a rule, so only the rule name identifies it);
`isActive`; slot, template and stratum membership and slot direction; MPR feature groups, head
and foot features and stem names on the rule or MSA; every non-process subrule and its
environments (plain affix forms in a process rule); phonology, natural classes and parts of
speech outside the rule's POS pair; morph types other than the prefix/suffix reduplication hint;
and anything HCLoader adds (strata, boundary quantifiers around stem patterns, head features,
its natural class "Any"), so a whole grammar.xml cannot equal its projection. A rule renamed
alike on both sides is not seen. These grammars are therefore *importable and loadable, with
their process slice equal to grammar.xml*; they are not witnessed until a FieldWorks witness is
built (epic #164).

## Not yet

Circumfixes (the one witnessed grammar with one, `adhoc-prohibition-affix-environment-copies`, is a
cross product of prefix and suffix allomorphs of a circumfix entry, a different mechanism from a
process), compound rules (fx-06), head features (fx-07), stem names, metathesis, strata layout. The
compound rules, head features and stem names were scoped for fx-10 and not done in this pull request. Head features and stem names
need a head-feature system (`HeadFeatures`, stem names defined over feature structures) that the
importer does not read, and no fpc grammar that uses head features, stem names or compounding has
a FieldWorks witness to check an attempt against.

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
`tests/operations/test_fx10_affix_process_live.py` imports the fpc grammars that carry affix
processes, reads each process back from the saved project with `GetAffixProcess` (counts of input
parts and output actions against the grammar.xml) and runs the slice comparison.

`python tools/hc_import_survey.py --no-witness` surveys the fpc grammars that have no witness:
each is imported, then loaded with HCLoader (status `imported` = 0 diagnostics, process slice
equal to grammar.xml (see "No witness" for what that leaves uncompared); `loaddiag`, `differ`, `refused`, `failed`). These are the candidates for new
witnesses.
