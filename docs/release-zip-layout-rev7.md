# Rev7 Release Zip Layout (historical)

Release archives must expand to a single predictable root directory:

```text
space-logistics-optimization-rev7-final/
```

For example:

```text
space-logistics-optimization-rev7-final.zip
  space-logistics-optimization-rev7-final/
    src/
    tests/
    tools/
    notebooks/
    docs/
    requirements/
```

This page documents the layout used for the closed V7 artifact. The dedicated
Rev7 packager and audit commands have been retired from the active codebase.
Rev8 and later use the shared flat research release instead:

```bash
make research-release
```

The current artifact contains one source snapshot and wheel per package,
representative configs/results, `manifest.json`, and `SHA256SUMS`. It excludes
generated notebook/solver outputs that are not selected evidence, caches,
`*.lp`, nested source archives, and staged historical material.
