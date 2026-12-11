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

Result: 1 passed.
