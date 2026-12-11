#
#   hc_import_survey.py
#
#   Tool: survey the HermitCrab importer over every fpc grammar that has a
#         FieldWorks witness. For each grammar: import grammar.xml with
#         flexicon.importers.hermitcrab (CLI, so each run is isolated),
#         project the new project and the witness with hc-project, and compare
#         with tools/hcxml_norm_diff.py. Prints a markdown table and the
#         counts identical / differ / refused / failed.
#
#         Needs FieldWorks (FLEXICON_LCM_DIR on Linux), a built fpc
#         tools/hc-project (HC_PROJECT_DLL) and an fpc checkout (FPC_DIR).
#
#   Usage:  python tools/hc_import_survey.py --fpc-dir DIR --hc-dll DLL [--only SUBSTR] [--keep]
#
#   Platform: Python.NET
#   Copyright 2026
#

import argparse
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hcxml_norm_diff  # noqa: E402


def grammars(fpc_dir):
    """Relative paths of every grammar directory holding grammar.xml and a witness."""
    out = []
    for dirpath, _dirs, files in os.walk(fpc_dir):
        if os.path.basename(dirpath) == "fieldworks" and "project.fwdata" in files:
            gdir = os.path.dirname(dirpath)
            if os.path.exists(os.path.join(gdir, "grammar.xml")):
                out.append(os.path.relpath(gdir, fpc_dir))
    return sorted(out)


def project_with_hc(hc_dll, fwdata, out_xml):
    """Project a .fwdata with hc-project, on a copy (it writes lock files)."""
    tmp = tempfile.mkdtemp()
    try:
        dst = os.path.join(tmp, "p")
        shutil.copytree(os.path.dirname(fwdata), dst)
        env = dict(os.environ, DOTNET_ROLL_FORWARD="Major")
        r = subprocess.run(
            ["dotnet", hc_dll, "project", os.path.join(dst, os.path.basename(fwdata)),
             out_xml, "--name", "x"], capture_output=True, text=True, env=env)
        if r.returncode != 0:
            raise RuntimeError(r.stdout + r.stderr)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def survey_one(fpc_dir, hc_dll, rel, work):
    """Return (status, detail): identical | differ | refused | failed."""
    gdir = os.path.join(fpc_dir, rel)
    name = rel.replace("/", "_").replace("-", "")[-40:]
    projects = os.path.join(work, "Projects")
    env = dict(os.environ, FLEXICON_PROJECTS_DIR=projects)
    r = subprocess.run(
        [sys.executable, "-m", "flexicon.importers.hermitcrab",
         os.path.join(gdir, "grammar.xml"), projects, "--name", name],
        capture_output=True, text=True, env=env)
    if r.returncode == 7:
        return "refused", r.stderr.strip().splitlines()[0].replace("REFUSED ", "")
    if r.returncode != 0:
        return "failed", (r.stderr.strip().splitlines() or ["exit %d" % r.returncode])[-1]
    ours = os.path.join(work, name + "-ours.xml")
    theirs = os.path.join(work, name + "-witness.xml")
    try:
        project_with_hc(hc_dll, os.path.join(projects, name, name + ".fwdata"), ours)
        project_with_hc(hc_dll, os.path.join(gdir, "fieldworks", "project.fwdata"), theirs)
        d = hcxml_norm_diff.diff(theirs, ours)
    except Exception as e:  # noqa: BLE001 - an unresolved reference is a result too
        return "failed", "compare: %s" % str(e).strip().splitlines()[0]
    if d:
        return "differ", "%d diff lines; first: %s" % (
            len(d), next((x for x in d[2:] if x[:1] in "+-" and x[:3] not in ("+++", "---")), ""))
    return "identical", ""


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--fpc-dir", default=os.environ.get("FPC_DIR"))
    ap.add_argument("--hc-dll", default=os.environ.get("HC_PROJECT_DLL"))
    ap.add_argument("--only", help="only grammars whose path contains this text")
    ap.add_argument("--keep", action="store_true", help="keep the work folder")
    a = ap.parse_args(argv)
    if not a.fpc_dir or not os.path.isdir(a.fpc_dir):
        print("set --fpc-dir / FPC_DIR to a fieldworks-parser-conformance checkout", file=sys.stderr)
        return 1
    if not a.hc_dll or not os.path.exists(a.hc_dll):
        print("set --hc-dll / HC_PROJECT_DLL to the built tools/hc-project HcProject.dll",
              file=sys.stderr)
        return 1
    work = tempfile.mkdtemp(prefix="hcsurvey-")
    os.makedirs(os.path.join(work, "Projects"))
    counts = {"identical": 0, "differ": 0, "refused": 0, "failed": 0}
    rows = []
    try:
        for rel in grammars(a.fpc_dir):
            if a.only and a.only not in rel:
                continue
            status, detail = survey_one(a.fpc_dir, a.hc_dll, rel, work)
            counts[status] += 1
            rows.append((rel, status, detail))
            print("| %s | %s | %s |" % (rel, status, detail.replace("|", "/")), flush=True)
    finally:
        if a.keep:
            print("work folder kept: %s" % work)
        else:
            shutil.rmtree(work, ignore_errors=True)
    print("\nTotal %d: identical %d, differ %d, refused %d, failed %d" % (
        len(rows), counts["identical"], counts["differ"], counts["refused"], counts["failed"]))
    return 0 if not counts["differ"] and not counts["failed"] else 3


if __name__ == "__main__":
    sys.exit(main())
