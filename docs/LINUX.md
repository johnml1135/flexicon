# flexicon on Linux

flexicon runs on Windows (FieldWorks 9 install, .NET Framework) and on Linux
(no FieldWorks install: pythonnet on CoreCLR with the net8 build of
SIL.LCModel). The Windows path is unchanged; the Linux path is selected by
`sys.platform`.

## What works on Linux

Everything that goes through LCM: the Grammar, Lexicon, Texts, Notebook, Lists
and System Operations, opening existing `.fwdata` projects, saving.

Not available on Linux (they need FieldWorks itself and raise a clear error):
`OpenProjectInFW`, `BuildGotoURL` (FLEx deep links), the HermitCrab/XAmple
`Parser` operations (FieldWorks' WordWorks assembly), and the interactive
`FwLcmUI` / `ProgressDialogWithTask` WinForms classes.

## Setup

1. Install Python 3.8+ and a .NET 8 (or newer) runtime; the SDK is needed once,
   to build the directory below.
2. `pip install pyflexicon` (pythonnet 3.0.3 to 3.1.x).
3. Build the LCM directory:

   ```
   scripts/linux/publish-lcm.sh ~/flexicon-lcm --icu-download
   export FLEXICON_LCM_DIR=~/flexicon-lcm
   ```

   The directory holds the net8 SIL.LCModel assemblies, `Flexicon.Headless.dll`
   (the precompiled no-UI `IThreadedProgress`), `libMono.Unix.so`, SIL ICU 70
   and the SIL normalization data (`IcuData/`).

   SIL ICU 70 is SIL's own build (`libicu70-fw`), not the distro ICU. Choose its
   source with one of `--icu-download` (pinned deb from SIL's package
   repository, sha256-checked), `--icu-deb FILE`, or `--icu-dir DIR` (a directory
   already holding `libicu*.so.70`, for example Motif's staged copy). It needs
   glibc >= 2.34 and libstdc++ >= 12.

4. Optional: `FLEXICON_PROJECTS_DIR` (default
   `~/.local/share/fieldworks/Projects`) and `FLEXICON_TEMPLATES_DIR`.

If anything is missing, `import flexicon` raises `FLExLinuxRuntimeError` that
names the missing piece and the fix. There is no degraded mode.

## Test

```
export FLEXICON_LCM_DIR=~/flexicon-lcm
python -m pytest tests/test_linux_smoke.py -q
python -m pytest -m "not requires_live_project" -q
```

The smoke test makes a blank project with raw LCM, adds a phoneme, a part of
speech and an entry through flexicon's Operations, saves, reopens and reads
them back. The `requires_live_project` tests need the Windows Target/Sena 3
fixtures and do not run on Linux.

## Licences

`publish-lcm.sh` redistributes third-party files into `FLEXICON_LCM_DIR` and
copies their licence texts to `FLEXICON_LCM_DIR/LICENSES/`.

- **SIL ICU 70** (`libicu*.so.70`, `IcuData/`): SIL's build of ICU, under the
  ICU licence and the Unicode licences in the libicu70-fw package's
  `copyright` file. The script refuses to publish without that text
  (`--icu-license FILE` with `--icu-dir`).
- **SIL.LCModel, SIL.LCModel.Core, SIL.LCModel.Utils, SIL.Core,
  SIL.WritingSystems, icu.net**: the NuGet packages declare an MIT licence
  expression (their `.nuspec` files are copied); the upstream liblcm
  repository is LGPL-2.1. Check upstream before redistributing the directory.
- flexicon is LGPL-2.1-or-later (`LICENSE.txt`).

The directory is a build output; do not commit it. `NOTICE` lists these
components.

The publish step does not use a NuGet lock file: package versions are pinned
exactly in `scripts/linux/lcm-publish/Flexicon.Headless.csproj` instead.
