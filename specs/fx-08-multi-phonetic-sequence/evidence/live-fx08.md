# Live evidence: fx-08 affix processes (multi-part input, every output kind)

Command (Linux, WSL2):
    export FLEXICON_LCM_DIR=/home/johnm/.local/share/flexicon/lcm
    FLEXLIBS_REQUIRE_LIVE=1 python -m pytest tests/operations/test_fx08_affix_process_live.py -m requires_live_project -q

run_mode (tests/live_status.json, gitignored; reproduce by running the command above): live
Result: 1 passed

Pre-state: blank project from FLExProject.CreateProject; phoneme set and the two boundary markers ensured;
phonemes a, i, t; segment class Vowels {a, i}; feature class Voiced; two affix entries (prefix, infix); no
affix processes; PhonologicalDataOA.ContextsOS empty.

Written, then saved (CloseProject) and read back from the LCM after reopen:
- Reduplication-style process on the prefix entry: InputOS = [PhVariable]; OutputOS = [MoCopyFromInput(part 1),
  MoInsertPhones(a), MoCopyFromInput(part 1)]; MorphTypeRA = the entry's prefix type.
- Infix-style process on the infix entry: InputOS = [PhSequenceContext(t, Vowels), PhVariable,
  PhIterationContext(a, 0..2), PhSimpleContextBdry(+)]; OutputOS = [Copy(1), InsertPhones(i, +), Copy(2),
  InsertNC(Vowels), ModifyFromInput(3, Voiced)] (1-based in prose, 0-based in the API). Sequence and iteration
  members were in ContextsOS (3 members) before and after save.
- Refusals (7 invalid specs incl. missing part, empty insert, word boundary, non-feature ModifyInput, alpha
  constraint, wrong class, empty input; stem morph type; dangling kept output; removing an input part still in
  use): each raised FP_ParameterError and left AlternateFormsOS count, ContextsOS count and the process's
  input/output sizes unchanged.
- Input-only SetAffixProcess keeps the outputs: on a process with outputs [Copy(0), InsertPhones(i), Modify(1, Voiced)],
  SetAffixProcess(input_parts=[Seg(t), AnyPart()]) left the same three actions (same classes, indexes 0/1, phoneme
  and class targets) on the new input; ContextsOS count returned to its prior value after Delete. (Before the fix
  this cleared OutputOS.)
- Reorder: output part moved 0 -> 4; input part moved 1 -> 0 and the output copy that named it now names part 0;
  MoveAlternate moved a second process to index 0 of AlternateFormsOS.
- SetAffixProcess replaced input and output; the sequence/iteration members left ContextsOS (3 -> 0).
- After a second reopen: the process read back with 1 input and 1 output part; a new 2-member sequence process put
  2 members in ContextsOS and Delete removed process and members (2 -> 0); Delete of the prefix process removed it
  from the entry.

Finding: LCM seeds a new MoAffixProcess with InputOS = [PhVariable] and OutputOS = [MoCopyFromInput of it]
(observed live on a blank project); CreateAffixProcess clears both before building.

Not run: Windows; HermitCrab loading of the authored result (fx-09).
