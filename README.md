# kDomainBench

Benchmark of methods that estimate the **number of spatial domains (k)** in spatial
transcriptomics, behind one interface.

**Documentation and tutorials: <https://pyanglab.github.io/domainNumber/>**

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/PYangLab/domainNumber/blob/main/notebooks/kdomainbench_colab.ipynb) Run three methods on the example sample in Google Colab, score their domains with metrics of the paper and plot the scores, with nothing to install on your computer.

Many spatial clustering methods choose the number of domains themselves, but each needs its
own software, input format and settings, which makes them hard to run and to compare.
kDomainBench runs ten such methods from one Python call or one command, each in the
environment it needs, and compares the k each one estimates with the number of domains in a
manual reference annotation. It is for researchers who want to estimate k for their own 10x
Visium samples, or to compare k-estimation methods. It does not add a method of its own.

```python
import kdomainbench as kdb
h5ad = kdb.example_data()                  # path of the example .h5ad file, downloaded once
clusters = kdb.run("SpaGCN", h5ad)         # one domain label per spot
kdb.evaluate(clusters, h5ad)               # k error, adjusted Rand index (ARI) and normalized
                                           # mutual information (NMI) against the annotation
```

* 10 methods: PRECAST, SC.MEB, BayesSpace, BNPSpace, DR.SC and iSC.MEB in R, and CellCharter,
  DeepST, SpaGCN and SpatialDE2 in Python. CellCharter, DeepST and SpatialDE2 can use a GPU.
* 2 version-locked conda environments for the Python methods, the same on CPU-only and
  GPU machines. The R methods use your own R.
* Results: `kdb.load_results`, `kdb.evaluate`, `kdb.k_accuracy`. Plots: `kdb.pl`.
* `kdb.metrics`: the twelve metrics of the paper, computed by the paper's own R and Python code
  (R ≥ 4.5 with Bioconductor ≥ 3.22).
* The `kdomainbench` command does the same from the shell.

## Installation

The methods run on Linux (x86-64) and need conda or mamba, R ≥ 4.4, a C++ compiler, `cmake`,
`git` and the system libraries of the Installation page:

```bash
pip install kdomainbench                  # into a Python 3.10 or later
kdomainbench install                      # the two conda environments, and the R packages into your R
kdomainbench check                        # checks that every environment starts
```

To score and plot finished runs on macOS or Windows, `pip install kdomainbench` is enough. [Installation](https://pyanglab.github.io/domainNumber/installation.html) has the details.

## Layout

```
src/kdomainbench/                 package (run, results, plotting, CLI)
src/kdomainbench/methods/         one script per method (device is a flag, no CPU/GPU copies)
src/kdomainbench/metric_scripts/  the paper's metric code (metrics.R, scs.py), unchanged
src/kdomainbench/envs/            the two environment files and the R package installer
envs/                             install_envs.sh and the scripts that export the environment files
docs/, mkdocs.yml, snippets/      documentation site (mkdocs-material)
scripts/                          make_results_page.py, make_logo.py, check_docs.py
tests/                            unit tests and their small test files
```
