# Gurobi installation on Linux

This is an installation example retained for experiments using Gurobi 11.0.3. It is not a requirement for the default HiGHS workflow described in [How to use SLO](UserGuide.md).

## Download and extract

Download the Linux package from the [Gurobi download center](https://www.gurobi.com/downloads/gurobi-software/) and extract it under your home directory. For the version used in this example:

```sh
mkdir -p "$HOME/opt"
cd "$HOME/opt"
tar -xzf gurobi11.0.3_linux64.tar.gz
```

## Environment variables

Set the paths to match the extracted directory:

```sh
export GUROBI_HOME="$HOME/opt/gurobi1103/linux64"
export PATH="$GUROBI_HOME/bin:$PATH"
export LD_LIBRARY_PATH="$GUROBI_HOME/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
command -v gurobi_cl
```

To use these settings in subsequent shell sessions, add the export commands to your shell configuration file (for example, `~/.bashrc` for Bash).

## License and Python environment

Follow the licensing instructions for your Gurobi installation. The original workflow used `grbgetkey` for license activation and a Python environment with a matching Gurobi version. Keep the license key and license file out of this repository.

## Installation check

```sh
gurobi_cl "$GUROBI_HOME/examples/data/afiro.mps"
```

This example depends on the installed Gurobi version, the package layout and a valid license. The licensed solver was not reinstalled or tested as part of the documentation revision.
