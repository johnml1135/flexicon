#!/usr/bin/env bash
# publish-lcm.sh -- build the directory flexicon loads on Linux (FLEXICON_LCM_DIR).
#
# Usage:
#   scripts/linux/publish-lcm.sh OUT_DIR [--icu-dir DIR | --icu-deb FILE | --icu-download]
#
# OUT_DIR receives:
#   * the net8 SIL.LCModel (+ .Core, .Utils, SIL.Core, SIL.WritingSystems, icu.net,
#     dependencies) assemblies,
#   * Flexicon.Headless.dll (precompiled HeadlessThreadedProgress; the C# is extracted
#     from flexicon/code/headless_ui.py so the two cannot drift),
#   * libMono.Unix.so (a pythonnet-hosted CoreCLR has no deps.json, so the NuGet
#     runtimes/linux-x64/native probing never happens; the library must sit beside the DLLs),
#   * SIL ICU 70 (libicu{data,uc,i18n,io,tu}.so.70) and IcuData/ (SIL normalization data),
#   * flexicon.runtimeconfig.json for pythonnet.load("coreclr", ...).
#
# Where SIL ICU 70 comes from (exactly one source is required; there is no default guess):
#   --icu-dir DIR     a directory that already holds libicu*.so.70 -- for example Motif's
#                     staged copy (grammars-rig/bin/motif-*/), or the lib dir of an
#                     extracted libicu70-fw deb.
#   --icu-deb FILE    a libicu70-fw .deb (extracted with dpkg-deb).
#   --icu-download    download the pinned libicu70-fw .deb from SIL's package repository
#                     (sha256-checked; the pin is the one in Motif's tools/icu-payload.json,
#                     see Motif ADR 0016).
#
# Requires: dotnet SDK 8+, python (any), and for --icu-deb/--icu-download dpkg-deb (+ curl).
# Run under `stile admit --jobs 2` and `nice -n 10 ionice -c 3` on a shared machine.
set -euo pipefail

ICU_DEB_URL="http://linux.lsdev.sil.org/ubuntu/pool/main/i/icu-fw/libicu70-fw_70.1.0.nightly20220714T065237Z.107d90bbc5-1+jammy1_amd64.deb"
ICU_DEB_SHA256="b3b44b28904ad13ebeaf4907a28d723dc8ac20e425a279566713d6d6b807a6fb"
LCM_CORE_VERSION="11.0.0-beta0182"
ICU_LIBS="libicudata.so.70 libicuuc.so.70 libicui18n.so.70 libicuio.so.70 libicutu.so.70"

die() { echo "[ERROR] $*" >&2; exit 1; }
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$(cd "$here/../.." && pwd)"

[ $# -ge 1 ] || die "usage: $0 OUT_DIR [--icu-dir DIR | --icu-deb FILE | --icu-download]"
out="$1"; shift
icu_mode=""; icu_arg=""; icu_license=""
while [ $# -gt 0 ]; do
  case "$1" in
    --icu-dir) icu_mode=dir; icu_arg="${2:-}"; shift 2 ;;
    --icu-license) icu_license="${2:-}"; shift 2 ;;
    --icu-deb) icu_mode=deb; icu_arg="${2:-}"; shift 2 ;;
    --icu-download) icu_mode=download; shift ;;
    *) die "unknown argument: $1" ;;
  esac
done
[ -n "$icu_mode" ] || die "no ICU source given. SIL ICU 70 is required (the system ICU is not compatible). Fix: pass --icu-dir DIR (e.g. Motif's staged copy), --icu-deb FILE (libicu70-fw), or --icu-download."

command -v dotnet >/dev/null || die "dotnet SDK not found. Fix: install the .NET 8 SDK (https://dotnet.microsoft.com/download) and put it on PATH."
dotnet --list-sdks | grep -q . || die "dotnet is installed but has no SDK (runtime only). Fix: install the .NET 8 SDK."
command -v python3 >/dev/null || command -v python >/dev/null || die "python not found (needed to extract the C# source from headless_ui.py)."
py="$(command -v python3 || command -v python)"

# --- ICU source ----------------------------------------------------------
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
case "$icu_mode" in
  dir)
    [ -d "$icu_arg" ] || die "--icu-dir '$icu_arg' is not a directory."
    icu_src="$icu_arg" ;;
  deb|download)
    command -v dpkg-deb >/dev/null || die "dpkg-deb not found (needed to unpack the libicu70-fw deb). Fix: apt install dpkg, or use --icu-dir."
    if [ "$icu_mode" = download ]; then
      command -v curl >/dev/null || die "curl not found (needed for --icu-download)."
      # The deb is cached by sha256 (CI caches this directory too).
      cache="${XDG_CACHE_HOME:-$HOME/.cache}/flexicon"
      icu_arg="$cache/libicu70-fw-$ICU_DEB_SHA256.deb"
      if ! { [ -f "$icu_arg" ] && echo "$ICU_DEB_SHA256  $icu_arg" | sha256sum -c --quiet - 2>/dev/null; }; then
        mkdir -p "$cache"
        curl -fsSL "$ICU_DEB_URL" -o "$icu_arg.part" || die "could not download $ICU_DEB_URL. Fix: download it by hand and use --icu-deb FILE."
        echo "$ICU_DEB_SHA256  $icu_arg.part" | sha256sum -c --quiet - || { rm -f "$icu_arg.part"; die "sha256 mismatch for the downloaded libicu70-fw deb (expected $ICU_DEB_SHA256)."; }
        mv "$icu_arg.part" "$icu_arg"
      fi
    fi
    [ -f "$icu_arg" ] || die "--icu-deb '$icu_arg' is not a file."
    dpkg-deb -x "$icu_arg" "$work/icu-deb"
    icu_src="$(dirname "$(find "$work/icu-deb" -name 'libicuuc.so.70' -print -quit)")"
    [ -n "$icu_src" ] && [ -d "$icu_src" ] || die "libicuuc.so.70 not found inside the deb '$icu_arg'."
    icu_license="$work/icu-deb/usr/share/doc/libicu70-fw/copyright"
    ;;
esac
for l in $ICU_LIBS; do
  [ -f "$icu_src/$l" ] || die "SIL ICU 70 is incomplete: $icu_src/$l is missing. Fix: use SIL's libicu70-fw build (not a distro ICU)."
done

[ -f "$icu_license" ] || die "no ICU licence text. The ICU/Unicode licence must ship with the libraries. Fix: pass --icu-license FILE (the libicu70-fw 'copyright' file), or use --icu-deb / --icu-download, which include it."

# --- Generate the C# helper from headless_ui.py ------------------------------
build="$work/build"; mkdir -p "$build"
cp "$here/lcm-publish/Flexicon.Headless.csproj" "$build/"
"$py" -I - "$repo/flexicon/code/headless_ui.py" "$build/HeadlessProgress.cs" <<'PY'
import ast, sys
src = open(sys.argv[1], encoding="utf-8").read()
for node in ast.parse(src).body:
    if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "_HEADLESS_PROGRESS_CS" for t in node.targets):
        open(sys.argv[2], "w", encoding="utf-8").write(ast.literal_eval(node.value))
        break
else:
    sys.exit("_HEADLESS_PROGRESS_CS not found in " + sys.argv[1])
PY

# --- Publish ------------------------------------------------------------
mkdir -p "$out"; out="$(cd "$out" && pwd)"
echo "[INFO] dotnet publish -> $out"
dotnet publish "$build/Flexicon.Headless.csproj" -c Release -o "$out" -v quiet -nologo \
  || die "dotnet publish failed. Fix: check network access to NuGet (SIL.LCModel $LCM_CORE_VERSION) or a populated NuGet cache."
[ -f "$out/SIL.LCModel.dll" ] || die "publish finished but SIL.LCModel.dll is not in $out."
[ -f "$out/Flexicon.Headless.dll" ] || die "publish finished but Flexicon.Headless.dll is not in $out."

# libMono.Unix.so (see header)
mono_so="$out/runtimes/linux-x64/native/libMono.Unix.so"
[ -f "$mono_so" ] || die "libMono.Unix.so not found at $mono_so after publish. Fix: the Mono.Posix.NETStandard package did not restore; check NuGet."
cp "$mono_so" "$out/libMono.Unix.so"

# SIL ICU 70 libs
for l in $ICU_LIBS; do cp -L "$icu_src/$l" "$out/$l"; done

# IcuData: SIL normalization data from the SIL.LCModel.Core package
pkgs="$(dotnet nuget locals global-packages -l | sed 's/^global-packages: //')"
icudata="$pkgs/sil.lcmodel.core/$LCM_CORE_VERSION/contentFiles/IcuData"
[ -d "$icudata" ] || die "IcuData not found at $icudata. Fix: re-run restore so SIL.LCModel.Core $LCM_CORE_VERSION is in the NuGet cache."
rm -rf "$out/IcuData"; cp -r "$icudata" "$out/IcuData"
[ -f "$out/IcuData/icudt70l/nfc_fw.nrm" ] || die "IcuData copied but icudt70l/nfc_fw.nrm is missing."

# Licence texts for what is redistributed here (see docs/LINUX.md, Licences)
lic="$out/LICENSES"; rm -rf "$lic"; mkdir -p "$lic"
cp "$icu_license" "$lic/ICU-libicu70-fw-copyright.txt"
cp "$repo/LICENSE.txt" "$lic/flexicon-LGPL-2.1.txt"
for pkg in sil.lcmodel sil.lcmodel.core sil.lcmodel.utils sil.writingsystems sil.core icu.net; do
  for ns in "$pkgs/$pkg"/*/"$pkg.nuspec"; do
    case "$ns" in *"$LCM_CORE_VERSION"*|*18.0.0-beta0043*|*3.0.2*) [ -f "$ns" ] && cp "$ns" "$lic/$pkg.nuspec" ;; esac
  done
  [ -f "$lic/$pkg.nuspec" ] || die "licence metadata (nuspec) for $pkg not found in the NuGet cache $pkgs."
done
cat > "$lic/README.txt" <<'TXT'
Licences for the files in this directory.
- libicu*.so.70, IcuData/: ICU, SIL's libicu70-fw build; ICU-libicu70-fw-copyright.txt (ICU and Unicode licences).
- SIL.* assemblies and icu.net: the *.nuspec files record each package's declared licence
  (the packages declare MIT; the upstream liblcm repository is LGPL-2.1; check
  https://github.com/sillsdev/liblcm before redistributing).
- flexicon itself: flexicon-LGPL-2.1.txt.
TXT

# Runtime config for pythonnet.load("coreclr", runtime_config=...)
cat > "$out/flexicon.runtimeconfig.json" <<'JSON'
{"runtimeOptions":{"tfm":"net8.0","rollForward":"Major","framework":{"name":"Microsoft.NETCore.App","version":"8.0.0"}}}
JSON

echo "[OK] flexicon LCM directory ready: $out"
echo "     export FLEXICON_LCM_DIR=$out"
