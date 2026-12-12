# Changelog

Changes that users of kdomainbench notice, newest first. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## Unreleased

### Changed

- `kmax` that is not a number now gives the message "kmax must be a whole number".
- "Your own data" says which Python each step runs in and how to read an annotation of only
  some regions.
- "Run on a cluster" runs every `.h5ad` file of a folder, keeps the GPU runs in a folder of
  their own and shows the k of each method for each file as one table.
- Troubleshooting has a section on `ModuleNotFoundError`, and the code examples use clearer
  names.

## 0.1.4 (2026-12-06)

### Added

- `kdb.metrics(run, metrics=[...])` and `kdomainbench metrics --metrics` compute the metrics you
  name. `SCS`, which takes much longer than the other eleven, is then computed only when asked
  for, and a later call adds it to `metric.csv`.

### Changed

- The Colab notebook runs three methods (CellCharter, DeepST, SpaGCN) and compares them on
  eleven of the metrics, and is a page of the site: Tutorials, "Compare methods in Google Colab".

## 0.1.3 (2026-12-06)

### Fixed

- `kdomainbench install r` and `kdomainbench install metrics` no longer use the GitHub API. The
  four packages from GitHub (iSC.MEB, lisi, SPARK, SpatialPCA) are downloaded as the archive of
  their commit, so an outdated `GITHUB_PAT` or the request limit of GitHub no longer stops the
  install. The remotes package is no longer needed.

### Added

- A failed `kdomainbench install r` or `install metrics` ends with the packages that did not
  build and the lines of their build output that name a missing system library.
- Installation lists the system libraries the R packages need (libcurl, OpenSSL, GMP,
  ImageMagick), and Troubleshooting has "An R package does not build".
- The Colab notebook also scores the run with the twelve metrics of the paper
  (`kdb.metrics`) and draws them (`kdb.pl.plot_metrics`).

## 0.1.2 (2026-12-01)

### Fixed

- `kdomainbench install` no longer waits for an answer from conda or mamba, so it also runs in a
  notebook or a batch job. mamba 2 asked "Confirm changes: [Y/n]" and waited there.

### Added

- A Google Colab notebook in the repository, linked from the README and the Quickstart. It
  installs kDomainBench, runs a method on the example sample and draws its domains next to the
  reference annotation.

## 0.1.1 (2026-12-01)

### Added

- `order=` on `kdb.pl.plot_k_estimates`, `plot_metrics` and `plot_runtime`: a list of method
  names that gives the figures one order.
- `run_info.json` records `NUMBA_NUM_THREADS`, the second thread pool of SpaGCN. Run on a
  cluster sets it together with `OMP_NUM_THREADS`.
- `kdomainbench summarize` prints the `kmax` of each run, a line that names the failed runs,
  and the files it wrote. `--csv` saves the `env` column as JSON.
- Benchmark: how to compare two settings and how to draw the maps of finished runs. Run on a
  cluster follows the install with pip.

### Changed

- A labels file takes its barcodes from the column `spot_id` or `cell_id` wherever it stands,
  else from its first column that is not `cluster`. So a file that has such a column and keeps
  its barcodes in another one is now read by that column.
- A record made by hand gets its `k_estimated` from its labels, also on a file without an
  annotation.
- Method names are looked up without case, dots, dashes and underscores (`sc_meb`, `dr-sc`),
  and `kdb.run` and `kdb.run_all` accept a `Method` record. `kdb.run_all` runs a method named
  twice once, and `kdomainbench run -m all` may stand among other names.
- `kdb.run` and `kdb.run_all` reject a `kmax` that is not a whole number and warn about a
  `gpu_id` without `device="gpu"`.
- Messages: a missing environment names `KDB_ENVS_DIR` and `KDB_R_LIB`, labels and annotation
  that share no spot show one barcode of each, labels without any label say so, a repeated
  barcode is named, a wrong `reference` says what to pass, `kdb.metrics` says to pass `h5ad=`
  for an input file that is elsewhere, and `plot_spatial_grid` names the run it could not draw.
- Shorter messages for a missing environment, a missing run folder and a wrong `clusters`.
  The closing warning of `kdb.run_all` names each method that was not run in one short line.
- `kdomainbench install` runs on Linux only and reminds to keep `KDB_R_LIB` set. The R
  installer names a package that is installed but does not load, with R's reason.
  `kdomainbench check` prints R's own error message, also for a package that is installed but
  does not load.
- `kdb.pl.plot_spatial_grid` uses one row for fewer runs than `ncols`.
- Installation and Troubleshooting: R 4.5 needs Bioconductor 3.22 or later for BayesSpace.
- `kdomainbench metrics` says whether it computes the metrics of a run or reads its
  `metric.csv`.
- `kdb.k_accuracy` rounds its three means to 4 digits.

## 0.1.0 (2026-11-30)

First release on PyPI: ten methods behind `kdb.run`, `kdb.run_all` and `kdomainbench run`, scoring
with `kdb.evaluate`, `kdb.load_results` and `kdb.k_accuracy`, the twelve metrics of the paper in
`kdb.metrics`, and the plots in `kdb.pl`.

The entries below are the changes since the GitHub version of 2 November 2026.

### Added

- `kdb.metrics` and `kdomainbench metrics`: the twelve metrics of the paper, computed by the
  paper's own `metrics.R` and `scs.py`. `kdomainbench check --metrics` tests them, and
  `kdomainbench install metrics` installs their R packages.
- A run folder records the package version and the settings that change a method
  (`run_info.json` fields `kdomainbench` and `env`), and the packages of the method's
  environment (`packages.txt`).
- `kdb.run_all` ends with one warning that names every method that did not finish.
- `load_results(h5ad=)` and `kdomainbench summarize --h5ad` score runs made on another machine.
  On the command line each file scores the runs of the dataset of its name, and `--h5ad` can
  be repeated. `summarize --reference-key` scores against another `obs` column.
- `kdb.pl.plot_metrics`: the metrics of every run as a matrix of bars, laid out as Fig. 2f of
  the paper.
- `kdomainbench install`: creates the conda environments and installs the R packages from files
  that now come with the package (`src/kdomainbench/envs/`). `KDB_ENVS_DIR` and `KDB_R_LIB` say
  where. `kdb.example_data()` downloads the example file.
- `kdomainbench --version`.
- `run_info.json` records `OMP_NUM_THREADS`, and Run on a cluster says how to keep CellCharter,
  DeepST and SpaGCN to the cores of a job.
- `kdb.evaluate`, `kdb.reference_annotation` and the plots accept an AnnData object for the
  input file and a run folder for the labels. `kdb.evaluate` also compares two runs.
- `kdomainbench check` looks for every R package the method scripts load and reads an `.h5ad`
  file from R. `check --gpu` fails when no GPU is visible.
- Pages: the how-to guides Your own data, Run on a cluster and Troubleshooting, the Command
  line reference, FAQ, Citation, Contributing and Changelog.
- `CONTRIBUTING.md`, and a GitHub Actions workflow that runs the tests and builds the site.
- `kdb.evaluate` and `kdb.load_results` warn when labels of a run belong to no spot of the input
  file, and `kdb.load_results` warns when successful runs could not be scored. A file without
  an annotation gives no warning.
- A run's `cluster_results.csv` read with `pd.read_csv` is accepted as the labels of a run.
  Barcodes that look like numbers need `dtype=str` there.
- A run folder made by hand needs only `method`, `dataset`, `h5ad` and `"success": true` in its
  `run_info.json` to be listed and scored.
- `kdb.evaluate(clusters, h5ad, reference_key=...)` scores against another `obs` column.
- The messages about a missing environment give the address of the installation page.

### Changed

- Breaking: `kdb.run` takes `out_root` instead of `out_dir`, with the folder layout of
  `kdb.run_all` and `kdomainbench run -o`: `<out_root>/<method>/<dataset>_<device>`.
- Breaking, to the terms of the paper: `ground_truth` is now `reference_annotation` (its `key`
  is `reference_key`), `k_true` is `k_reference`, `truth_key` is `reference_key`,
  `evaluate(truth=)` is `evaluate(reference=)`, and the `n_spots` of `evaluate` is
  `n_spots_scored`. `plot_k_estimates(k_true=)` is
  `plot_k_estimates(k_reference=)`.
- `kdb.pl.plot_k_estimates` has one row per method and colors each dot by its distance from
  the reference k, as Fig. 2b of the paper. Runs of several datasets are drawn as k errors.
  Breaking: `k_reference` takes one number, not a list.
- `gpu_id` defaults to the GPUs a scheduler names in `CUDA_VISIBLE_DEVICES`, else GPU 0.
- `kmax` is checked before any method starts: at least 2 for every method, also for DeepST and
  SpaGCN, which do not use it, and at most 30 for BNPSpace.
- A run that is stopped or fails stays on record with `"success": false`, and labels or
  metrics of an earlier run in the same folder are deleted first.
- `load_results` raises `FileNotFoundError` for a folder that does not exist and always returns
  the score columns. It raises `ValueError` when one `h5ad` file is given for runs of several
  datasets.
- `kdb.run` and `kdb.run_all` stop before any method starts when the input is a folder or not
  an `.h5ad` file.
- `kdomainbench summarize` prints the main columns, and each reason a run was not scored once.
  `--csv` keeps every column. Warnings print without Python's source line.
- `kdomainbench run`, `metrics` and `summarize` exit with an error code when a method did not
  finish, a metric could not be computed or no run succeeded.
- A fatal error of `kdomainbench` is one line that starts with `kdomainbench: error:`, and a
  method named twice runs once.
- `kdb.read_clusters`, `kdb.load_results(h5ad=)`, `kdb.k_accuracy` and the plots say what is
  wrong with their input: a run that did not finish, an input file that does not exist, a
  table without the columns of `load_results`.
- `kdb.pl.plot_spatial_grid` titles each map `<method> (k = n)`.
- `drsc.R` no longer reads `obs["clusters"]`, so it runs on files without an annotation.
- Breaking: `envs/install_r_packages.R`, `envs/kdb_py.yml` and `envs/kdb_spatialde.yml` moved to
  `src/kdomainbench/envs/`. Use `kdomainbench install r` in place of
  `Rscript envs/install_r_packages.R`.
- `KDB_ENVS_DIR` is also read when a method starts: the environments are looked for in that
  folder first.
- An interpreter or an R library named by a relative path (`KDB_PY_PYTHON`, `KDB_R_LIB`,
  `kdb.set_env`) is counted from the folder you work in, not from the run folder.
- `load_results(h5ad=)` checks the files it is given before it reads any run: a folder or a
  file that is not `.h5ad` raises at once. Messages about an input file give its full path.
- The dependencies have lower bounds: numpy 1.23, pandas 1.5, matplotlib 3.6, scikit-learn 1.2,
  anndata 0.9. The tests pass on these versions with Python 3.10.
- The license is stated as GPL-3.0-only AND MIT in the package metadata. MIT is the license of
  the BNPSpace code in `methods/bnpspace_R/`.
- `envs/install_envs.sh` and `kdomainbench install` keep the packages of `~/.local` and
  `PYTHONPATH` out of sight while the environments are created.
- The R package installer stops at once when R is older than the packages need, installs the
  CRAN and Bioconductor packages in one pass, and builds up to four packages at a time.
- iSC.MEB is no longer on CRAN. The installer takes its release 1.0 from its authors' GitHub
  repository, at a fixed commit. SC.MEB 1.1 is built as C++14, which the current RcppArmadillo
  needs.
- An AnnData object where only a file will do (`kdb.run`, `kdb.run_all`, `load_results(h5ad=)`)
  raises a `TypeError` that says to save it first.
- `kdb.run_all` prints the last lines of a failed method's log once, not twice.
- `dir(kdb)` lists the public names only.
- Python 3.10 or later.

### Removed

- The `docs` extra of `pyproject.toml`. Use `docs/requirements.txt`.
- cowplot from `envs/install_r_packages.R`: no method script loads it.
