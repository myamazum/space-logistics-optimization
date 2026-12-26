"""Run the SLO portion of the exact, CPN-owned verification registry."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def read_lock():
    return json.loads((ROOT / "requirements/cpn-source-lock.json").read_text())


def validate_inputs(cpn, lock):
    """Read original CPN inputs at the pinned identities; no copied oracle."""
    for rel, expected in lock["cpn"]["input_blobs"].items():
        data = (cpn / rel).read_bytes()
        actual = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
        if actual != expected:
            raise ValueError(f"CPN verification input differs from the locked source: {rel}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpn", type=Path, required=True, help="Locked CPN source directory")
    parser.add_argument("--out", type=Path, default=ROOT / "verification-output")
    args = parser.parse_args()
    cpn = args.cpn.resolve()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    report = out / "slo-verification.json"
    xml = out / "slo.xml"
    xml.unlink(missing_ok=True)
    result = {"status": "incomplete"}
    try:
        lock = read_lock()
        result["lock"] = lock
        validate_inputs(cpn, lock)
        versions = {n: importlib.metadata.version(n) for n in (
            "cpn-z3-solver", "gmcnf-interface", "space-logistics-optimization",
            "pytest", "z3-solver", "pyomo", "pyscipopt", "highspy", "numpy", "pandas")}
        if versions["cpn-z3-solver"] != lock["cpn"]["version"] or versions[
            "gmcnf-interface"] != lock["interface"]["version"]:
            raise ValueError("installed CPN-Z3 or interface version differs from lock")
        result["versions"] = versions
        # Use the original registry and result validation; not a second list
        # that might silently omit a mandatory item. This import does not
        # affect the child solver process or its package resolution.
        sys.path.insert(0, str(cpn / "scripts"))
        from verification_plan import MANIFEST, SCOPE, plan, read
        from run_verification_suite import source_digest, validate_report
        scope = read(SCOPE)
        spec = plan(read(MANIFEST), [1, 2, 3], True, scope=scope)["slo"]
        declared = set(spec["files"]) | set(scope["excluded"]["slo"])
        actual = {p.relative_to(ROOT).as_posix() for p in (ROOT / "tests").rglob("test_*.py")}
        if actual != declared:
            raise ValueError(f"SLO test inventory differs: unclassified={sorted(actual-declared)}, missing={sorted(declared-actual)}")
        result.update(active_files=spec["files"], required=len(spec["required"]),
                      exclusions=scope["excluded"]["slo"], source=source_digest(ROOT))
        # The code and test data are installed normally. Only the two explicit
        # input locations are exported; no source compatibility patch.
        env = dict(os.environ, CPN_VERIFICATION_ROOT=str(cpn), MPLBACKEND="Agg",
                   SARTON_CH4_ROUTE_TABLE=str(cpn / "config/v4/sarton/canonical/sarton_ch4_route_opportunities.csv"))
        env.pop("PYTHONPATH", None)  # Do not resolve a caller-selected solver checkout.
        command = [sys.executable, "-m", "pytest", "-q", "--import-mode=importlib",
                   "-o", "addopts=", f"--junitxml={xml}", *spec["paths"]]
        result["command"] = command
        with (out / "slo.log").open("w") as log:
            subprocess.run(command, cwd=ROOT, env=env, stdout=log,
                           stderr=subprocess.STDOUT, check=True)
        result.update(validate_report(xml, spec["required"], spec["files"]))
        validate_inputs(cpn, lock)
        if result["source"] != source_digest(ROOT):
            raise ValueError("SLO sources changed during verification")
        result["status"] = "passed"
    except Exception as exc:
        result.update(status="failed", error=str(exc))
        raise
    finally:
        report.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(f"SLO verification: {result['executed']} passed; {result['required']} mandatory")


if __name__ == "__main__":
    main()
