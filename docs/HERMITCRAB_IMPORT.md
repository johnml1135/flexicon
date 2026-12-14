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
| Head features (fx-11) | `HeadFeatures`: symbolic features as closed features of the syntactic feature system (`MsFeatureSystemOA`), complex features as complex features; see below |
| Head feature structures (fx-11) | entry `AssignedHeadFeatures`, derivational rule `RequiredHeadFeatures` / `OutputHeadFeatures`, slotted rule `RequiredHeadFeatures`, affix subrule `RequiredHeadFeatures`; see below |
| Stem names (fx-11) | `StemNames` with one region per `Region/AssignedHeadFeatures`, an allomorph's `stemName`, a derivational rule's `requiredStemName`; see below |
| Compound rules (fx-12) | endocentric (head first or last) and exocentric rules, with member parts of speech, member exception features, result part of speech, repeat limit and `isActive`; see below |
| Affix templates and slots | prefix slots outermost first |
| Derivational affixes | unslotted rules listed by the stratum; need a required POS |
| Stem entries | allomorphs, required environments, gloss or morpheme id |
| Morpheme and allomorph co-occurrence (exclude) | ad hoc prohibitions, adjacency 0-4 |
| Parser parameters | `NoDefaultCompounding`, `AcceptUnspecifiedGraphemes` |

## Refused by name (error path begins `HermitCrabInput/Language/...`)

Strata layouts beyond one main stratum (HCLoader strata defect), Clitics strata, metathesis
rules, optional or iterated contexts in phonological rules, a circumfix output (one input
part, insert-copy-insert; HCLoader reads a circumfix from an entry's prefix and suffix
allomorphs, not from a process), an affix process with an environment, realizational rules,
foot features (everywhere), families, `partial`, `isCliticRule`, `requiredStemName` on a slotted rule or naming a stem name of another part of speech (see below), `multipleApplication != 1`,
excluded MPR features, `type="require"` co-occurrence, inactive objects (`isActive="no"` anywhere
except a co-occurrence rule, which becomes Disabled),
`AffixTemplate@final="false"` (flexicon has no setter for `IMoInflAffixTemplate.Final`, which
HCLoader.cs:1678 reads), `Stratum@phonologicalRuleOrder="simultaneous"` and
`MorphologicalRule@blockable="false"` (HCLoader never sets either, so a projected project always
holds the default), an MPR group HCLoader does not build or a feature outside its group (see MPR feature groups, fx-13), a `CopyFromInput@index` or `InsertSegments@characterDefinitionTable` that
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

## Head features and stem names (fx-11)

Authored with the fx-07 API. Each mapping cites the HCLoader line that reads it back.

| grammar.xml | flexicon | HCLoader reads it as |
|---|---|---|
| `HeadFeatures/SymbolicFeature` and its `Symbol`s | `InflectionFeatures.Create` + `CreateValue` (name = abbreviation = the grammar's text) | every feature of `MsFeatureSystemOA` (2699-2713; the POS's inflectable features are not read) |
| `HeadFeatures/ComplexFeature` | `InflectionFeatures.Create(type="complex")`; a `FeatureValue` of it nests other head features | `ComplexFeature`, nested `LoadFeatureStruct` (2549-2578) |
| `LexicalEntry/AssignedHeadFeatures` | `MSA.SetStemFeatures` | stem MSA `MsFeaturesOA` (758-759) |
| derivational rule `RequiredHeadFeatures` | `MSA.SetDerivFromFeatures` | `FromMsFeaturesOA`, the rule's required structure (982-983) |
| derivational rule `OutputHeadFeatures` | `MSA.SetDerivToFeatures` | `ToMsFeaturesOA`, the rule's output structure (990-991) |
| slotted (inflectional) rule `RequiredHeadFeatures` | `MSA.SetInflAffFeatures` | `InflFeatsOA`, read as the REQUIRED structure (1037-1038) |
| affix subrule `RequiredHeadFeatures` | `Allomorphs.SetRequiredFeatures` | affix allomorph `MsEnvFeaturesOA` (1174-1175) |
| `StemNames/StemName` | `POS.CreateStemName(pos, name, regions=[...])`, one region per `Region/AssignedHeadFeatures` | `IMoStemName.RegionsOC`, non-empty regions only (219-236) |
| `Allomorph@stemName` | `Allomorphs.SetStemName` | `StemNameRA` (880-882) |
| derivational rule `requiredStemName` | `MSA.SetDerivFromStemName` | `FromStemNameRA` (1009-1011) |

Refused, each by element path: foot features anywhere; `outputObligatoryFeatures` and
`obligatoryHeadFeatures` (no field HCLoader reads); `OutputHeadFeatures` on a slotted rule
(an inflectional affix has one structure, and HCLoader gives the rule no output structure);
`requiredStemName` on a slotted rule (HCLoader reads it only from a derivational affix); `RequiredHeadFeatures`
on an affix process subrule (only a `MoAffixAllomorph` carries `MsEnvFeaturesOA`); a stem name on
several parts of speech (FieldWorks owns a stem name by one), a region with no head features or a
stem name with no region (HCLoader drops them), an allomorph or rule naming a stem name of another
part of speech than its own (the API, like FieldWorks, accepts only the own POS's or an ancestor's;
the importer's parts of speech are flat); a closed value with several symbols, a complex value
with no nested values or with symbols, a value of a feature that is not a head feature, two values
for one feature, a duplicate feature name or a duplicate symbol text, `defaultSymbol`, an empty structure.

Stem names count as verified against FieldWorks only once a second real stem-name grammar imports. So far one importable fpc grammar has stem names, plus a synthetic grammar; until then the claim is model == grammar.xml.
The importer has no feature hierarchy: a complex feature takes values of any other head feature.

### Verification: the head-feature / stem-name slice

No grammar that uses these has a FieldWorks witness (no witnessed fpc grammar has a head feature), so the whole-project
comparison does not apply. `tools/hcxml_slice_diff.py` (`diff_head`, `diff_all`) compares, between grammar.xml and the HCLoader
projection of the imported project, these facts: each head feature (name, kind, symbols), each stem name (name, part of
speech, set of regions), and for every rule, subrule, entry and allomorph its head structures and stem-name references.
Every fact is keyed by its OWNER (an entry by gloss, part of speech and forms; a rule by gloss and inserted shapes; a subrule or
allomorph by that plus its position and shape; a stem name by name and part of speech) and its references are resolved to content keys with
`hcxml_norm_diff` (the same resolver the whole-project comparison uses), so a structure on the wrong rule or entry, a stem name on
the wrong allomorph, swapped structures and a changed value or region are all differences.

What it proves: the loaded model says what grammar.xml says, owner by owner, for exactly these constructs. What it does not prove:
that FieldWorks (its parser, its UI, a FLEx-authored project) treats the authored structures as this importer wrote them (no witness exists); anything
outside the list (the process slice and `hcxml_norm_diff` cover other parts); the order of regions and of feature values (sets in LCM);
owners with identical keys are told apart only as a multiset; the part-of-speech structure HCLoader adds to each stem-name region; foot features and
complex-feature type declarations (refused or not written). It is calibrated offline by `test_fx11_hcxml_head_slice_diff.py`: 29 mutations,
each of which must produce a diff (wrong owner of a required, output, entry, subrule, allomorph and stem-name fact; swapped entry structures; changed values, regions,
names, parts of speech, symbols and features).

## Compound rules (fx-12)

Authored with the fx-06 API (`MorphRuleOperations.CreateCompoundRule`). HCLoader never reads the
grammar's compounding subrule: it builds one of its own, a head and a non-head member that are each
"one or more of anything" (`Any+`), and an output that is the two members in order with one `+`
boundary between them (HCLoader.cs 1947-1959, 2008-2020, 2024-2049). So the only choices a
FieldWorks project can make are the rule's part-of-speech and restriction settings, the head side
and the repeat limit; the importer maps exactly those and refuses a subrule that says more.

| grammar.xml | flexicon | HCLoader reads it as |
|---|---|---|
| a `CompoundingRule` | `CreateCompoundRule(endocentric=True)` (`IMoEndoCompound`) | `LoadEndoCompoundingRule` (1891-1960) |
| two adjacent rules, same name, mirrored members and restrictions, same output, no cap | `CreateCompoundRule(endocentric=False)` (`IMoExoCompound`) | `LoadExoCompoundingRule` (1971-2049): the right member heads the first rule, the left the second |
| output copies the non-head, then the head | `head_last=True`: the head is the right member | `HeadLast` (1896-1919, 1955-1957) |
| output copies the head, then the non-head | `head_last=False`: the head is the left member | the else branch (1908-1919) |
| `headPartsOfSpeech` / `nonHeadPartsOfSpeech` | the left or right MSA's part of speech, by the head side | `RequiredSyntacticFeatureStruct`, `PartOfSpeechRA` (1899-1913, 1974-1979) |
| `outputPartOfSpeech` | the overriding MSA (endo) or the to-MSA (exo) | the output structure (1923-1924, 1982-1983) |
| `headProdRestrictionsMprFeatures` / `nonHeadProdRestrictionsMprFeatures` | the head / non-head member's exception features (`head_prod_restrictions`, `nonhead_prod_restrictions`) | `HeadProdRestrictionsMprFeatures` and `NonHead...` from `ProdRestrictRC` (1903-1917, 1987-1990) |
| `multipleApplication` 2 to 9, endocentric only | `ParserParameters` `CompoundRules` entry keyed by the rule's guid | `MaxApplicationCount` (1944-1945); an exocentric rule never reads one |
| `isActive="no"` | `SetDisabled`; noted in `unmapped` | HCLoader skips a disabled rule (254-263), so the rule is invisible in the projection |
| an inserted `+` between the copies, or none | not stored | HCLoader always inserts `+` (1956, 2017, 2044) |

**Linker and output restrictions.** `LinkerOA` is never read (HCLoader always writes `+`) and
`ToProdRestrict`-style output restrictions are never set, so no grammar.xml construct maps to
either; flexicon's `SetLinker` is not called, and `outputProdRestrictionsMprFeatures` is refused.

**HCLoader's default compounding rules.** HCLoader adds two POS-less rules ("Default Left Head
Compounding", "Default Right Head Compounding") only when the project has NO compound rule and
`NoDefaultCompounding` is unset (HCLoader.cs 248-250). The importer always sets `NoDefaultCompounding`
(`build_parameters`), so a grammar with no compound rule gets none, and a grammar that spells
default-shaped rules (fpc `edge-cases/fieldworks-default-compounding`) gets exactly those, as authored
rules; a disabled rule still counts toward "has a compound rule". The slice check below holds the
projection to the grammar's exact rule multiset on both sides, so a default rule that slipped in is a
difference.

Refused, each by element path: more than one part of speech on a member or the result (an MSA holds
one); an unknown part of speech or exception feature; `multipleApplication="0"` or above 9 (the dialog
accepts 1 to 9) and any cap that would need an exocentric rule to keep one; `blockable="false"`;
subcategorization attributes and overrides, foot features, `HeadRequiredHeadFeatures`,
`NonHeadRequiredHeadFeatures` and `OutputHeadFeatures` (a compound reads parts of speech and
exception features only; fpc `fieldworks-cannot-say` row 24), `outputProdRestrictionsMprFeatures`,
`outputObligatoryFeatures`; `MPRFeatures` on the output other than exactly one inflection class (fx-13: the result class); `requiredMPRFeatures`/`excludedMPRFeatures` on the head
input (row 10); a subrule other than exactly one, with variables, an inactive one; a member that is
not one featureless "one or more" run (a grammar.xml FieldWorks wrote also wraps each member in
HCLoader's own optional null-boundary runs, `PrefixNull` first and `SuffixNull` last, cs 2330-2353:
exactly those two, each an optional run of the null boundary then the morpheme boundary, or the
reverse, are accepted and dropped; any other optional boundary run is refused); an output that is not the head and non-head once each with at
most one inserted `+` (any other inserted text is fpc row 30); a rule not listed in the stratum, or
listed in an ordered stratum; a compound rule named by a slot or a co-occurrence rule.

**Known limits (review P3).** An author who wrote two same-name mirrored endocentric rules gets one
`IMoExoCompound` (one rule object and `CRuleID`, not two); the projection is identical. The live
tests reach an exocentric pair and a disabled rule only through synthetic grammars: no importable fpc
grammar has either. The live re-import test (`test_a_projection_hcloader_wrote_re_imports_...`)
imports a compound grammar, re-imports its HCLoader projection (null-boundary runs round every
member; the projection's derived `lexEntryInflTypes` group, empty Clitics stratum and `Properties`
blocks are removed first, since the importer refuses them for reasons outside compounding) and holds
the second projection's compound slice equal to the first. A whole FieldWorks-written grammar.xml
still refuses in those other places.

An exocentric pair and two endocentric rules that mirror each other load identically; the importer
reads a same-name mirrored adjacent pair as one `IMoExoCompound` and anything else as endocentric
rules, so a pair of mirrored rules with different names stays two `IMoEndoCompound`s.

**No witness.** No fpc grammar that has a compound rule has a FieldWorks witness (the PanGloss
`author` cannot write one), so these are verified by a slice check, not a whole-project comparison:
`tools/hcxml_slice_diff.py` (`diff_compound`, `diff_all`) compares each compound rule of the
grammar.xml with those of the HCLoader projection as a multiset keyed by the rule's name and facts
(head and non-head part of speech, output part of speech, head and non-head restrictions, repeat
limit, member shape, output order and boundary text), after dropping HCLoader's null-boundary runs (only the first and last run of a member, shaped null then morpheme boundary and the reverse, by the table's own boundary ids) and a disabled rule from the grammar
side and adding the `+` HCLoader always writes. It does **not** compare: stratum or rule order; the
grammar's own `+` (a grammar that omits it compares as if it had it, as HCLoader writes it either
way); the linker; whether FieldWorks' own parser and UI agree. It is calibrated offline by
`test_fx12_hcxml_compound_slice_diff.py`: 36 mutations of a faithful projection (head side flipped,
a part of speech or restriction changed, moved to another rule or swapped, repeat limit changed,
rule renamed, dropped or duplicated, half of an exocentric rule dropped, a default rule slipped in,
boundary changed, an extra, misplaced, wrong-order or wrong-marker null-boundary run, member narrowed, a stray output MPR, a second subrule), each of which must produce a
diff.

## MPR feature groups (fx-13)

HCLoader builds three groups of MPR features (HCLoader.cs 181-205) and names every feature by the
FieldWorks object's `ShortName`. The importer reads each group as the object it comes from and
authors that object, so HCLoader derives the group again:

| group (matchType) | FieldWorks object | importer |
|---|---|---|
| `inflClasses` (any) | `IMoInflClass` of a part of speech (subclasses are expanded in grammar.xml too, so classes are authored flat) | `InflectionFeatures.InflectionClassCreate` under the part of speech of the entries that carry it (entries must agree; a class no entry carries goes to the first part of speech) |
| `exceptionFeatures` (all) | `ProdRestrict` possibilities | `ExceptionFeatureCreate` (unchanged) |
| `lexEntryInflTypes` (all) | `ILexEntryInflType` | the project's variant types: a same-named default type is reused, other defaults deleted (`Variants.DeleteType`), missing ones created (`Variants.CreateInflType`) |

A FLEx project always starts with three inflectional variant types ("Irregular Inflectional Variant",
"Past Variant", "Plural Variant"), so a grammar with no `lexEntryInflTypes` group keeps them and the
slice expects them. A grammar with the group gets exactly its types. We author the types (rather than
accept the group as derived) so that a declared-only group reproduces exactly; their use sites are
named refusals below. The DTD default `matchType` is "any"; a group with another matchType than the
one HCLoader builds, a duplicate group, an unknown group name (`exceptionFeatures_ns`), an unknown
or repeated member and a feature in no group are refused by name.

| use site | how HCLoader reads it | importer |
|---|---|---|
| stem entry `ruleFeatures` | `GetInflClass` (one class), `ProdRestrictRC` (cs 746-749) | one class (`SetInflectionClass`) plus exception features; two classes refused |
| inflectional affix `requiredMPRFeatures` | allomorph `InflectionClassesRC` (cs 1104-1172, only for `MoInflAffMsa`), `ProdRestrictRC` on the MSA (1042-1050) | classes per allomorph (`Allomorphs.AddInflectionClass`), exceptions on the MSA |
| derivational affix `requiredMPRFeatures` / output `MPRFeatures` | `FromInflectionClassRA` (+ subclasses), `FromProdRestrictRC`; `ToInflectionClassRA`, `ToProdRestrictRC` (995-1007) | one from class, one to class (`MSA.SetDerivInflectionClass`, new), exception features either side; subrules must agree |
| phonological rule `requiredMPRFeatures` / `excludedMPRFeatures` | `LoadMprFeatures` (2659-2670): classes with subclasses, possibilities | classes and exception features as written (the rule's own list) |
| compound output `MPRFeatures` | `OverridingMsa.InflectionClassRA` (1949-1950, 2011, 2038) | exactly one class through `SetCompoundMsa(..., inflection_class=)`; an exocentric pair must agree |

Named refusals: a variant-type feature at any use site (an entry: needs a variant entry and the
glosses of the type, cs 782-795; an affix: needs type slots, 1751-1832; a phonological rule:
`LoadMprFeatures` drops it, 2659-2670), `excludedMPRFeatures` on an affix (as before), output
`MPRFeatures` on an inflectional affix (HCLoader writes none), a class in a compound member
restriction, an exception feature as a compound result, two classes where the FieldWorks object holds
one, a class on entries of two parts of speech, two classes of one name (case-folded) under one part of speech.

**API added for this slice:** `MSA.SetDerivInflectionClass`, `Variants.CreateInflType`,
`Variants.DeleteType`.

**Verification.** `tools/hcxml_slice_diff.py` gains an MPR slice (`diff_mpr`, `count_mpr`): groups
(name, matchType, members) and use sites (entries, affix subrules' required/excluded/output features,
phonological rules, compound restrictions and outputs), all by feature name. Calibrated offline by
`test_fx13_hcxml_mpr_slice_diff.py` (each mutation must produce a diff). Not proved: that FieldWorks'
own parser agrees (no witness has an inflection class).

The process slice writes a variable input part (one optional run, min 0 max -1, of a featureless
class: `ProcPart("any")`) the way HCLoader loads it, `AnyStar()` (cs 1340-1345, 2306-2312): the null
boundary run, HCLoader's own class "Any", the null boundary run, whatever the grammar named the
class. A hand-written grammar omits that wrap; one HCLoader wrote already carries it and is left
alone. This is what `edge-cases/same-form-allomorphs-by-class` needed (review P2-2): its folded
`Any_fe` input differed only by the wrap and the class name.

**Limits of the MPR groups (review P3).** Two choices are not read from grammar.xml, which gives a
class no part of speech and says nothing about the default variant types:

- A class no entry carries goes to the grammar's first part of speech. Two classes whose names match
  without case under one part of speech (carried by entries of it, or both unused) are refused by
  name, because FieldWorks holds one class of a name per part of speech (`InflectionClassCreate`).
- A grammar that declares `lexEntryInflTypes` gets exactly its types, so the three default
  inflectional variant types a FieldWorks project starts with (Irregular, Past, Plural) are deleted
  unless the group names them. The project then lacks FieldWorks' shipped default list items (their
  well-known GUIDs); `DeleteType` refuses when an entry still uses the type, and in a new project
  nothing does. A grammar with no such group keeps the three.

## Not yet

Circumfixes (the one witnessed grammar with one, `adhoc-prohibition-affix-environment-copies`, is a
cross product of prefix and suffix allomorphs of a circumfix entry, a different mechanism from a
process), metathesis,
strata layout, uses of `ILexEntryInflType` features (variant entries, type slots).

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
