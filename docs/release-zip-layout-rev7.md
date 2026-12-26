# Rev7 Archive Layout (historical)

The Rev7 release archive extracts to the following root directory:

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
Rev8 and later use the research archive built by the shared interface repository:

```bash
make research-release
```

The Rev8 archive contains one source snapshot and wheel per package, representative inputs and results, `manifest.json`, and `SHA256SUMS`. It omits unselected notebook and solver outputs, caches, LP files, duplicate source archives, and historical materials.
