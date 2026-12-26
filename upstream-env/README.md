# Upstream software environment

`pyproject.toml`, `poetry.lock` and `poetry.toml` in this directory are preserved
from upstream commit bf29ce2. The current SLO package has a separate
configuration in the repository root.

For the original Poetry installation and mission planning examples, use
a separate checkout of bf29ce2 and follow the [upstream README](../docs/upstream/README.md).
The upstream source and original tests are also retained on `dev`.
The current GMCNF/MILP verification tests do not cover the full upstream
environment or its solver installations.
