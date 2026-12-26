# Windows And WSL Installation

Linux or WSL2 is the supported route for the V7 research release. Native
Windows installations may work, but solver wheels and native libraries vary by
platform.

In WSL2, create a Python 3.11 environment and use the tested V7 constraints:

```bash
conda create -y --name slpy python=3.11 pip
conda activate slpy
python -m pip install \
  --constraint requirements/rev7-dev-constraints.txt \
  -e '.[dev,solver,visualization]'
python -m pip check
python -m pytest -q tests/library tests/artifacts tests/solver
```

SCIP is the reference open-source solver for the maintained MILP tests. See
`docs/scip_installation_on_linux.md` for native solver notes. Gurobi remains an
optional commercial backend and requires a valid local license.

Any failed dependency check or scientific test is a failed installation; do not
ignore it based on numerical tolerance without investigating the specific
solver test and its documented tolerance.
