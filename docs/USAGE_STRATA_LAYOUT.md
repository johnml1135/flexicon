# Strata Layout for HermitCrab Usage Guide

**PAUSED.** `SetHCLayout` currently refuses every layout (`FP_StrataHCLoaderDefectError`): FieldWorks HCLoader's `MoveMatchingItems` adds then removes each moved item, and SIL.Machine nulls `Stratum` on remove, so moved entries throw at parse and save. See `/home/johnm/work/_briefs/conformance/hcloader-strata-defect.md` for the run-verified repro; the fix is Remove before Add.

## Overview

FieldWorks has no stratum object that the HermitCrab parser reads.
`HCLoader` always builds three strata -- Morphology, Clitics, Surface -- all
unordered, sharing one character table. The `HC/Strata` string in
`MorphologicalDataOA.ParserParameters` moves items out of Morphology and
Clitics into new strata **by name**. `project.Strata.SetHCLayout` authors
that string and refuses, by name, every layout the string cannot express.

(`Strata.Create` and friends manage `IMoStratum` objects; HCLoader does not
read them.)

## What HCLoader builds

- Each parenthesised group is one stratum, named after its first member,
  inserted **before Clitics** in group order, always unordered.
- A name moves every item of that name from Morphology and Clitics.
- Names: stem entries and affix rules by `ShortName` of the entry; phonological
  rules and affix templates by `Name.BestAnalysisAlternative.Text`. Flexicon
  reads them back from the project; you never type them.
- An inflectional affix rule with slots is in **no** stratum (it belongs to its
  template). Unslotted rules are in the stratum of their name.
- Empty strata are dropped; anything not listed stays in Morphology.

## Usage

```python
project.OpenProject("my project", writeEnabled=True)
text = project.Strata.SetHCLayout(
    [
        {"entries": [root_a], "rules": [nominalizer]},
        {"entries": [root_b], "phonological_rules": [assimilation], "templates": [verb_template]},
    ],
    set_no_default_compounding=True,
)
# text == "(kitab, -an), (mesa, Assimilation, Verb)"
```

Every non-clitic stem entry, unslotted affix rule, affix template and
phonological rule HCLoader loads must be listed exactly once.

## Refusals (all in `flexicon.code.exceptions`, subclasses of `FP_StrataLayoutError`)

| Error | Cause |
|---|---|
| `FP_StrataOrderError` | `order` other than `"unordered"`, or `cyclic=True` |
| `FP_StrataTableError` | a stratum asks for its own character table |
| `FP_StrataCliticsNotLastError` | a `{"label": "Clitics"}` stratum is not last |
| `FP_StrataCliticItemError` | a clitic entry or rule is listed (they stay in Clitics) |
| `FP_StrataSlottedRuleError` | a slotted rule is listed |
| `FP_StrataItemKindError` | a listed object is not a loaded item of that kind |
| `FP_StrataDuplicateItemError` | an item is listed twice |
| `FP_StrataUnlistedItemError` | an item would stay in a stray Morphology stratum |
| `FP_StrataNameClashError` | two strata, or a stratum and Clitics, share a name |
| `FP_StrataNameError` | empty, edge-spaced, comma/parenthesis or reserved (`Morphology`, ...) name |
| `FP_StrataEmptyError` | no strata, or an empty stratum |
| `FP_StrataHCLoaderDefectError` | PAUSED: every layout, until HCLoader's Add-then-Remove is fixed |
| `FP_StrataCompoundingError` | enabled compound rules, or default compounding not switched off |

Nothing is written on a refusal. Default compounding: HCLoader adds default
compounding rules to Morphology unless `HC/NoDefaultCompounding` is true, so
`set_no_default_compounding=True` is required (and changes the parse).

## Limits

Which items count as "loaded" mirrors `HCLoader.Load` conservatively (FieldWorks
936ae91fe7); an item the loader would skip but that looks loadable is refused
as unlisted. The planner is pure logic (`flexicon/code/Grammar/strata_layout.py`),
tested without FieldWorks in `tests/test_strata_layout.py`.
