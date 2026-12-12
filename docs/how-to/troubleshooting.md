# Troubleshooting

Most sections start with the message you see in Python. From the command line the same text
follows `kdomainbench: error:`, `[kdomainbench]` or `not scored`. A failed run keeps its whole
output in `run.log` in its run folder, and a failed metric call in `metric.log`.

## A method stopped

```text
MethodFailed: <method> failed (exit <code>), see <run folder>/run.log
```

The method itself stopped. The message ends with the last 20 lines of its log, which usually
name the cause. For a missing package, run `kdomainbench check`.

## An environment is not found

```text
FileNotFoundError: conda env 'kdb_py' not found: create it with 'kdomainbench install py' ...
FileNotFoundError: Rscript not found: install R 4.4 or later, or load it ...
```

Create the environment ([Installation](../installation.md#step-2-create-the-environments)), or
point kDomainBench to it with the matching variable
([Environment variables](../reference/setup.md#environment-variables)).

When the environments exist already in a folder of their own, a new shell or a job has lost
`KDB_ENVS_DIR`. The same holds for `KDB_R_LIB` when `kdomainbench check` misses R packages that
are installed. Put both `export` lines into `~/.bashrc` or the job script.

## A module is not found

```text
ModuleNotFoundError: No module named 'kdomainbench'
ModuleNotFoundError: No module named 'scanpy'
```

The Python you are in lacks the package. `kdomainbench` is in the Python of
[Installation, step 1](../installation.md#step-1-install-the-package), scanpy in `kdb_py`.
Switch with `conda activate`, or `pip install scanpy` into the Python that has `kdomainbench`.

## A variable points to the wrong file

```text
FileNotFoundError: KDB_PY_PYTHON points to <path>, which is not an interpreter
```

The variable holds a path that does not exist or cannot be executed. It must be the
environment's `python` (or `Rscript` for `KDB_RSCRIPT`), not its folder.

## The labels and the annotation share no spot

```text
ValueError: the clusters and the reference annotation share no spot. Both must be indexed by the same spot barcodes (a label is for 'AAACAAGTATCTCCCA-1', an annotation for 'AAACAAGTATCTCCCA-1.2')
```

The labels and the annotation use different spot barcodes, for example with and without a
suffix. The message shows one barcode of each. Both must be indexed by the `obs_names` of the
input file.

## Runs are not scored, or only some of their spots

```text
UserWarning: successful runs without a score: 2 (the score_error column says why). The first: input file not found: ...
UserWarning: 1287 of 4786 labels belong to no spot of the input file and are not scored: ...
```

The first: the runs were made on another machine, or the input file was moved. Name the file
as it is here with `h5ad=` (`--h5ad` on the command line). The second: some labels and the
file do not use the same spot barcodes, for example with and without the `-1` suffix.

## The file has no annotation

```text
KeyError: no reference annotation: obs has no column 'clusters' (its columns: ...)
```

The input file has no `obs["clusters"]`. Add the annotation
([Your own data](own_data.md#4-if-you-have-an-annotation)), or name the column that holds it
with `reference_key=` (`--reference-key` on the command line).

## BNPSpace and `kmax`

```text
ValueError: BNPSpace accepts kmax up to 30
```

BNPSpace's own code allows at most 30 domains. Run it with `kmax=30` (`-k 30`) or less.

## The stack limit

```text
[kdomainbench] could not raise the stack limit ...
```

PRECAST and iSC.MEB need more stack memory than most systems allow by default, and
kDomainBench raises the limit for them (`ulimit -s unlimited`). This line in their log means
your system forbids it. The method may then stop with a stack error. Ask your administrator to
raise the hard stack limit (`ulimit -Hs` shows it).

## The first R run is slow, or fails without internet

zellkonverter reads `.h5ad` files through a Python environment that basilisk downloads on first
use into `~/.cache/R/basilisk`, several hundred MB. `kdomainbench check` triggers the download,
so run it once where there is internet. `BASILISK_EXTERNAL_DIR` moves the folder.

## Installing `louvain` fails

SpaGCN needs `louvain`, which has no prebuilt package (wheel) for Python 3.12, so `pip` builds it
from source. That needs a C++ compiler and `cmake` on `PATH`.

## An R package does not build

```text
Packages that did not build, with the reason from their build output. ...
  curl: * deb: libcurl4-openssl-dev (Debian, Ubuntu, etc)
  ...
Error: not installed: Seurat, PRECAST, ...
```

A system library or its header files are missing. Install the ones the lines name, or load
their module ([System libraries](../installation.md#system-libraries)), and run
`kdomainbench install r` or `kdomainbench install metrics` again. A package without a line of
its own most often failed because a package it needs did. Its full build output is further up.

## BayesSpace is installed but does not load

```text
BayesSpace is installed but does not load: namespace 'xgboost' 3.2.1.1 is being loaded, but < 2.0.0 is required
```

The BayesSpace of Bioconductor 3.21 asks for an xgboost that CRAN no longer has. Update
Bioconductor, which needs R 4.5, and install again:

```bash title="terminal"
Rscript -e 'BiocManager::install(version = "3.22")'
kdomainbench install r
```

## A method uses too many cores

PRECAST forks workers. `PRECAST_CORES` caps them (default 4). CellCharter, DeepST and SpaGCN use
every core of the machine unless `OMP_NUM_THREADS` says how many, and SpaGCN also reads
`NUMBA_NUM_THREADS` ([Run on a cluster](cluster.md#2-submit-one-job-per-method)).

## The twelve metrics fail

```text
MetricsFailed: metrics.R failed (exit 1), see <run folder>/metric.log
MetricsFailed: no value for SCS (PASTE's code returns no SCS with pandas 3 or later in kdb_py), see <run folder>/metric.log
```

The first is most often a missing R package: install them as in
[The metric packages](../installation.md#the-metric-packages) and run
`kdomainbench check --metrics`. The second means the Python that runs `scs.py` has pandas 3 or
later. It must be `kdb_py`, or a Python named in `KDB_PY_PYTHON` with pandas below 3.

More questions: [FAQ](../faq.md).
