# Installation on Windows using WSL

The current SLO verification environment uses Linux. On Windows, use Windows
Subsystem for Linux (WSL2) with the corresponding Python environment. Follow
the installation steps in the [How-to guide](UserGuide.md), including the
specified commits of gmcnf-interface and CPN-Z3.

The Rev7 installation used Python 3.11 and
`requirements/rev7-dev-constraints.txt`. The current verification procedure
uses `requirements/verification-constraints.txt`.

SCIP and HiGHS are available through the package's solver dependencies.
Gurobi is an optional commercial solver and requires a valid license.
Additional installation notes are available in the [documentation index](README.md).

The current SLO tests have not established compatibility with native Windows.
If `pip check` or a regression test fails, consult the reported dependency
or solver error before interpreting the results.
