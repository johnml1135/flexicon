# Live evidence: fx-07 head features and stem names (Linux)

Feature: MSA head-feature writers, POS stem-name create/update/delete with
regions, `POS.SetDefaultInflectionClass`, with the existing
`Allomorphs.SetStemName` / `SetRequiredFeatures`.

Platform: Linux (WSL2), CoreCLR + net8 SIL.LCModel via `FLEXICON_LCM_DIR`
(docs/LINUX.md). Windows live run: not run.

Command:

    FLEXLIBS_REQUIRE_LIVE=1 python -m pytest tests/test_fx07_head_features_stem_names_live.py -m requires_live_project -q

run_mode (tests/live_status.json): "live"

Pre-state: blank project from `FLExProject.CreateProject` in a pytest tmp dir,
no features, no stem names.

Writes: closed features tense (past, present) and number (singular, plural);
POS Verb; stem name "short" (abbreviation "sh") created with one region and
given a second; a stem name created, renamed and deleted; inflection class
Class1 set as the Verb default; stem entry "run" with a stem MSA carrying
number=plural and its stem allomorph assigned stem name "short"; suffix "-s"
with an inflectional MSA carrying tense=present and an affix allomorph
requiring number=plural. Project saved by `CloseProject`.

Read back after reopening read-only (objects re-fetched by GUID):
- Verb has exactly one stem name "short" (deleted one gone), abbreviation "sh",
  two regions (tense=past, tense=present); no leftover empty region.
- `DefaultInflectionClassRA` is Class1.
- Stem MSA `GetStemFeatures` == {number: plural}; allomorph `GetStemName` is "short".
- Inflectional MSA `GetInflAffFeatures` == {tense: present}; affix allomorph
  `GetRequiredFeatures` == {number: plural}.

Finding: LCM seeds a new IMoStemName with one empty region; `CreateStemName`
drops it when regions are supplied.

Result (first test): 1 passed.

## Second live test (review fixes): test_derivational_clear_replace_nested_regions_and_refusal

Same command; both tests: 2 passed (Linux, FLEXLIBS_REQUIRE_LIVE=1).
Blank project "Fx07LiveB"; features tense (past, present), number
(singular, plural), complex feature agr.

Values read back (GUIDs as returned by the library):
- tense = 2d151d4f-bdcd-403d-9f59-5dd24a7a270d (past 67dc6f41-..., present b61da0d2-...);
  number = efffd0fc-1028-45ec-9b34-a5d0f1f6ce0b (singular 0953d2dc-...);
  agr = 2b560a38-01e1-4a69-a1e5-7cef599f2c2e.
- Stem-name regions after SetStemNameRegions([past, present, number=plural]),
  RemoveStemNameRegion(2), AddStemNameRegion({tense: past, number: singular}):
  [{tense: past}, {tense: present}, {tense: past, number: singular}].
  `CreateStemName(regions=[])` gave 0 regions.
- Nested spec read back: {agr: {number: singular}}.
- Replace: SetFeatures {number: plural} then {tense: past} read back exactly
  {tense: past}; ClearFeatures read back empty.
- Deriv MSA: From features {tense: present}, To features {number: plural}
  (read after reopen); SetDerivFromStemName held the stem name.
- Deleting the stem name (reopened writable) cleared the stem allomorph
  StemNameRA and the deriv MSA FromStemNameRA (both read back None after
  reopen read-only).
- Refusals, each leaving GetFeatures == {number: singular}: a POS GUID as a
  feature, a value of another feature (past under number), and
  case-duplicate feature keys. All raised FP_ParameterError.

Windows: not run.
