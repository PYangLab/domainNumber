"""Run the ten k-estimation methods, compute their metrics and summarize the runs.

  kdomainbench install                        create the environments, install the R packages
  kdomainbench check                          do the environments start?
  kdomainbench run -m all -i sample.h5ad      one run folder per method under kdb_results/
  kdomainbench metrics                        the twelve metrics of the paper for every run
  kdomainbench summarize --csv summary.csv    the runs, scored against the reference annotation

Exit status: 0 done, 1 an error, 2 the command line cannot be parsed.

Documentation: https://pyanglab.github.io/domainNumber/
"""
import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

from . import __version__, config
from .paper_metrics import MetricsFailed, metrics
from .plotting import plot_k_estimates
from .registry import METHODS, get_method
from .results import METRICS, k_accuracy, load_results
from . import runner


def _methods(_):
    print(f"{'method':<12}{'language':<9}{'env':<11}{'GPU':<5}uses kmax")
    for method in METHODS.values():
        gpu = "yes" if method.gpu else "-"
        uses_kmax = "yes" if method.uses_kmax else "no (auto)"
        print(f"{method.name:<12}{method.language:<9}{method.env:<11}{gpu:<5}{uses_kmax}")


_CHECKS = {
    "py": "import torch, cellcharter, deepstkit, SpaGCN; print('torch', torch.__version__, '| CUDA available:', torch.cuda.is_available())",
    "spatialde": "import SpatialDE, tensorflow as tf; print('tensorflow', tf.__version__, '| GPUs:', len(tf.config.list_physical_devices('GPU')))",
    # R: every package the method scripts load is there, and an .h5ad file can be read
    # (zellkonverter fetches its reader on first use, which needs internet once)
    "r": """args <- commandArgs(trailingOnly = TRUE)
packages <- strsplit(args[2], ",")[[1]]
absent <- packages[!vapply(packages, requireNamespace, logical(1), quietly = TRUE)]
broken <- intersect(absent, rownames(installed.packages()))
shown <- c("PRECAST", "SC.MEB", "BayesSpace", "DR.SC", "iSC.MEB", "zellkonverter")
for (package in setdiff(intersect(shown, packages), absent))
  cat(package, as.character(packageVersion(package)), "\n")
if (length(broken)) stop("R packages that are installed but do not load: ", paste0(broken, " (", vapply(
  broken, function(package) tryCatch({loadNamespace(package); ""}, error = conditionMessage), ""), ")",
  collapse = ", "))
if (length(absent)) stop("missing R packages: ", paste(absent, collapse = ", "),
                         ". Install them with 'kdomainbench install r', or set KDB_R_LIB to the library that ",
                         "holds them (", args[3], ")")
x <- suppressMessages(zellkonverter::readH5AD(args[1]))
cat("reads .h5ad files:", ncol(x), "spots\n")""",
}
_NO_GPU = 3     # exit code of the two snippets below
_NEEDS_GPU = {
    "py": f"; import sys; sys.exit(0 if torch.cuda.is_available() else {_NO_GPU})",
    "spatialde": f"; import sys; sys.exit(0 if tf.config.list_physical_devices('GPU') else {_NO_GPU})",
}


_LINUX_ONLY = "the methods and their environments are for Linux (x86-64). Finished runs can be scored and " \
              "plotted on this system"


def _install(args):
    parts = list(dict.fromkeys(args.part or ["py", "spatialde", "r"]))
    unknown = [part for part in parts if part not in ("py", "spatialde", "r", "metrics")]
    if unknown:
        sys.exit(f"kdomainbench: error: install takes py, spatialde, r or metrics, not {', '.join(unknown)}")
    if sys.platform != "linux":
        sys.exit(f"kdomainbench: error: {_LINUX_ONLY}")
    envs_dir = os.environ.get("KDB_ENVS_DIR")
    if envs_dir:
        envs_dir = config.absolute_from_cwd(envs_dir)
    script = str(config.ENV_FILES / "install_r_packages.R")
    steps, r_library = [], None                 # every command is settled before the first one runs
    for part in parts:
        if part in config.DEFAULT_ENV_NAMES:
            try:
                existing = config.interpreter(part)
            except FileNotFoundError:
                existing = None
            if existing:                        # conda would overwrite it, or stop to ask
                print(f"[kdomainbench] {part} is there already: {existing}")
                continue
            conda = shutil.which("mamba") or shutil.which("conda")
            if os.environ.get("CONDA"):
                conda = shutil.which(os.environ["CONDA"]) or conda
            if not conda:
                sys.exit("kdomainbench: error: conda or mamba not found on PATH: load its module, install Miniforge "
                         "(https://conda-forge.org/download/), or set CONDA=/path/to/conda")
            name = config.DEFAULT_ENV_NAMES[part]
            target = ["-p", os.path.join(envs_dir, name)] if envs_dir else ["-n", name]
            # without ~/.local and PYTHONPATH, whose packages pip would count as installed
            # CONDA_ALWAYS_YES answers mamba 2's "Confirm changes", not -y, which conda 23 env create rejects
            steps.append((part, [conda, "env", "create", *target, "-f", str(config.ENV_FILES / f"{name}.yml")],
                          {**config.child_env("Python"), "CONDA_ALWAYS_YES": "true"}))
        else:
            for_metrics = part == "metrics"
            library = config.r_lib(metrics=for_metrics)
            r_library = r_library or library
            steps.append((part, [config.interpreter(part), script,
                                 *(["--metrics"] if for_metrics else []), *([library] if library else [])],
                          config.child_env("R", metrics=for_metrics)))
    for part, command, env in steps:
        print("[kdomainbench] " + shlex.join(command), flush=True)
        # stdin closed: no step can wait for an answer in a notebook or a batch job
        if subprocess.run(command, env=env, stdin=subprocess.DEVNULL).returncode:
            sys.exit(f"kdomainbench: error: installing {part} failed")
    if envs_dir:
        print(f"[kdomainbench] keep KDB_ENVS_DIR={envs_dir} set: kdomainbench looks for the environments there")
    if r_library:
        print(f"[kdomainbench] keep KDB_R_LIB={r_library} set: the R methods look for their packages there")


def _r_packages():
    """Every package the R method scripts load: library(x), x::f and Rcpp::depends(x)."""
    names = set()
    for script in runner.METHODS_DIR.rglob("*"):
        if script.suffix == ".R":
            text = script.read_text()
            names.update(re.findall(r"^[^#\n]*\b(?:library|require)\(\"?([A-Za-z][\w.]*)", text, flags=re.M))
            names.update(re.findall(r"^[^#\n]*?\b([A-Za-z][\w.]*)::", text, flags=re.M))
        elif script.suffix == ".cpp":
            names.update(re.findall(r"Rcpp::depends\((\w+)\)", script.read_text()))
    return sorted(names)


def _check(args):
    passed = True
    with tempfile.TemporaryDirectory() as scratch:
        for key, code in _CHECKS.items():
            try:
                interpreter = config.interpreter(key)
            except FileNotFoundError as e:
                print(f"[{key}] MISSING: {e}")
                passed = False
                continue
            if key == "r":
                import anndata           # slow to import, and needed by `check` only
                h5ad = Path(scratch) / "check.h5ad"
                anndata.AnnData(np.ones((3, 2), dtype="float32")).write_h5ad(h5ad)
                command = [interpreter, "-e", code, str(h5ad), ",".join(_r_packages()),
                           f"{config.DOCS}/installation.html"]
            else:
                command = [interpreter, "-c", code + (_NEEDS_GPU[key] if args.gpu else "")]
            env = runner.build_env("R" if key == "r" else "Python", "gpu" if args.gpu else "cpu", args.gpu_id)
            done = subprocess.run(command, env=env, capture_output=True, text=True)
            lines = done.stdout.strip().splitlines()
            if done.returncode == _NO_GPU:
                lines.append("no GPU visible")
            elif done.returncode:
                errors = done.stderr.strip().splitlines()
                error_line = next((i for i, line in enumerate(errors) if line.startswith("Error")), None)
                # R's message from its "Error" line on, else the last three lines of a Python traceback
                lines += ["FAILED"] + (errors[-3:] if error_line is None else errors[error_line:])
            print(f"[{key}] {interpreter}\n    " + "\n    ".join(lines))
            passed &= done.returncode == 0
        if args.metrics:
            passed &= _check_metrics(Path(scratch))
    if not passed and sys.platform != "linux":
        print(f"[kdomainbench] {_LINUX_ONLY}")
    sys.exit(0 if passed else 1)


def _check_metrics(scratch):
    """Compute the twelve metrics on a small made-up sample: the real test of the metric code."""
    import anndata
    row, column = np.divmod(np.arange(200), 20)            # a 10 x 20 grid of spots
    obs = pd.DataFrame({"clusters": np.where(column < 10, "left", "right"), "pixel_row": row * 10.0,
                        "pixel_col": column * 10.0}, index=[f"spot{i}" for i in range(200)])
    adata = anndata.AnnData(np.ones((200, 2), dtype="float32"), obs=obs)
    adata.obsm["spatial"] = obs[["pixel_col", "pixel_row"]].to_numpy()
    adata.write_h5ad(scratch / "sample.h5ad")
    (scratch / "run").mkdir()
    labels = pd.DataFrame({"spot_id": obs.index, "cluster": row // 4})
    labels.to_csv(scratch / "run" / "cluster_results.csv", index=False)
    try:
        values = metrics(scratch / "run", scratch / "sample.h5ad")
    except (MetricsFailed, FileNotFoundError) as e:
        print("[metrics] FAILED\n    " + str(e).strip().replace("\n", "\n    "))
        return False
    print(f"[metrics] {config.interpreter('metrics')} and {config.interpreter('py')}\n"
          f"    compute the {len(values)} metrics on a test sample")
    return True


def _run(args):
    if "all" in [name.lower() for name in args.method]:
        methods = None                              # run_all's default: all ten
    else:                                           # each method once, under its own name: the count below needs it
        methods = list(dict.fromkeys(get_method(name).name for name in args.method))
    finished = runner.run_all(args.input, kmax=args.kmax, device=args.device, methods=methods,
                              out_root=args.out, gpu_id=args.gpu_id)
    asked = len(METHODS) if methods is None else len(methods)
    if len(finished) < asked:                       # run_all's warning has named the others
        sys.exit(1)


def _inputs(args):
    """``--h5ad`` files as ``{dataset: file}``: each scores the runs of the dataset of its name."""
    return {Path(file).stem: file for file in args.h5ad or []}


def _metrics(args):
    files = _inputs(args)
    # h5ad= is passed only to be checked: a missing file, a dataset without a run
    runs = load_results(args.root, score=False, h5ad=files)
    runs = runs[runs["success"].astype(bool)]
    if runs.empty:
        sys.exit(f"kdomainbench: error: no successful run under {args.root!r} (looked for run_info.json files)")
    names = args.metrics or METRICS
    rows, failed = {}, []
    for run in runs.itertuples():
        name = os.path.relpath(run.out_dir, args.root)        # unique, also for two runs of one method
        metric_csv = Path(run.out_dir, "metric.csv")            # as kdb.metrics decides: each script writes all its metrics
        cached = not args.force and metric_csv.exists() and set(names) <= set(pd.read_csv(metric_csv)["metric"])
        print(f"[kdomainbench] {'reading metric.csv of' if cached else 'computing the metrics of'} {name}", flush=True)
        try:
            rows[name] = metrics(run.out_dir, h5ad=files.get(run.dataset), recompute=args.force, metrics=names)
        except (MetricsFailed, FileNotFoundError) as e:
            print(f"[kdomainbench] {e}")
            failed.append(name)
    if rows:
        print("\n" + pd.DataFrame(rows).T.round(4).to_string())
    if failed:
        sys.exit(f"kdomainbench: error: no metrics for: {', '.join(failed)}")


def _summarize(args):
    with warnings.catch_warnings():
        # summarize prints each reason itself, below
        warnings.filterwarnings("ignore", message="successful runs without a score")
        summary = load_results(args.root, reference_key=args.reference_key, h5ad=_inputs(args))
    if summary.empty:
        sys.exit(f"kdomainbench: error: no run under {args.root!r} (looked for run_info.json files)")
    shown = ["method", "dataset", "device_used", "kmax", "k_estimated", "k_reference", "k_error", "ARI", "NMI",
             "wall_time_s", "peak_rss_mb", "success"]                # the CSV has every column
    print(summary[shown].to_string(index=False))
    failed = summary.loc[~summary["success"].astype(bool), "out_dir"]
    if len(failed):
        print(f"failed ({len(failed)} of {len(summary)}): {', '.join(failed)}")
    for reason, n in summary["score_error"].dropna().value_counts().items():
        print(f"not scored ({n} of {len(summary)}): {reason}")
    if summary["score_error"].notna().any():
        print("--h5ad FILE gives an input file that is elsewhere, --reference-key COLUMN another annotation column")
    written = []
    if args.csv:
        table = summary
        if "env" in table:                      # as JSON, which R and other tools read back
            table = table.assign(env=table["env"].map(lambda env: json.dumps(env) if isinstance(env, dict) else env))
        table.to_csv(args.csv, index=False)
        written.append(args.csv)
    if args.plot and summary["success"].any():
        matplotlib.use("Agg")
        plot_k_estimates(summary).figure.savefig(args.plot, dpi=150, bbox_inches="tight")
        written.append(args.plot)
    if summary["k_error"].notna().any():    # else the lines above say why no run was scored
        print("\n" + k_accuracy(summary).to_string())
    for file in written:
        print(f"[kdomainbench] wrote {file}")
    if not summary["success"].any():
        sys.exit(f"kdomainbench: error: no successful run under {args.root!r}")


def parser():
    """The argument parser of the ``kdomainbench`` command."""
    top = argparse.ArgumentParser(prog="kdomainbench", description=__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
    top.add_argument("--version", action="version", version=f"kdomainbench {__version__}")
    commands = top.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "methods", help="list the methods",
        description="Print one line per method: language, environment, GPU support and use of kmax.",
    ).set_defaults(function=_methods)

    install = commands.add_parser(
        "install", help="create the conda environments and install the R packages",
        description="Create the two conda environments and install the R packages, on Linux (x86-64), from the "
                    "files that come with the package. With KDB_ENVS_DIR set, the environments go to that folder. With "
                    "KDB_R_LIB set, the R packages go to that library.")
    install.add_argument("part", nargs="*", metavar="{py,spatialde,r,metrics}",
                         help="what to install: the conda environment kdb_py (py) or kdb_spatialde (spatialde), "
                              "the R packages of the methods (r), or those of the metric code (metrics). "
                              "Default: py spatialde r")
    install.set_defaults(function=_install)

    check = commands.add_parser(
        "check", help="check that the three environments start",
        description="Start each of the three environments once and print its key packages. "
                    "Exits 1 when one is missing or fails.")
    check.add_argument("--gpu", action="store_true", help="check with the GPU visible, and fail when none is")
    check.add_argument("--gpu-id", metavar="N",
                       help="GPU to make visible with --gpu (default: those in CUDA_VISIBLE_DEVICES, else 0)")
    check.add_argument("--metrics", action="store_true",
                       help="also compute the twelve metrics on a small test sample")
    check.set_defaults(function=_check)

    run = commands.add_parser(
        "run", help="run methods on an .h5ad file",
        description="Run methods on an .h5ad file, one after another, each into its own run folder. "
                    "Exits 1 when a method did not finish.")
    run.add_argument("-m", "--method", nargs="+", required=True, metavar="METHOD",
                     help="method names as 'kdomainbench methods' prints them (case, dots, dashes and "
                          "underscores do not count), or 'all' for all ten")
    run.add_argument("-i", "--input", required=True, metavar="FILE", help="input .h5ad file")
    run.add_argument("-k", "--kmax", type=int, default=30,
                     help="largest number of domains a method may consider, at least 2 (default: %(default)s). "
                          "BNPSpace accepts at most 30, and DeepST and SpaGCN do not use it")
    run.add_argument("-d", "--device", choices=["cpu", "gpu"], default="cpu",
                     help="device. A method without GPU code runs on the CPU and warns (default: %(default)s)")
    run.add_argument("--gpu-id", metavar="N",
                     help="GPU for -d gpu (default: those in CUDA_VISIBLE_DEVICES, else 0)")
    run.add_argument("-o", "--out", default="kdb_results", metavar="DIR",
                     help="results folder. Each run goes to DIR/<method>/<dataset>_<device> and replaces a run "
                          "already there (default: %(default)s)")
    run.set_defaults(function=_run)

    root = dict(nargs="?", default="kdb_results", help="results folder (default: %(default)s)")
    inputs = dict(action="append", metavar="FILE",
                  help="input file named <dataset>.h5ad, for runs whose recorded input file is not on this "
                       "machine. Repeat it for several datasets")
    paper_metrics = commands.add_parser(
        "metrics", help="compute the twelve metrics of every finished run",
        description="Print the twelve metrics of the paper for every finished run under root. "
                    "A run whose metric.csv lacks one of them is computed first.")
    paper_metrics.add_argument("root", **root)
    paper_metrics.add_argument("--h5ad", **inputs)
    paper_metrics.add_argument("--force", action="store_true",
                               help="discard the metric.csv of every run and compute again")
    paper_metrics.add_argument("--metrics", nargs="+", choices=METRICS, metavar="NAME",
                               help=f"the metrics to compute, given after root (default: all). SCS takes much longer "
                                    f"than the others. One or more of: {', '.join(METRICS)}")
    paper_metrics.set_defaults(function=_metrics)

    summarize = commands.add_parser(
        "summarize", help="score every run and print the tables",
        description="Print the table of the runs under root, why runs were not scored, and the "
                    "k accuracy of each method.")
    summarize.add_argument("root", **root)
    summarize.add_argument("--h5ad", **inputs)
    summarize.add_argument("--reference-key", default="clusters", metavar="COLUMN",
                           help="obs column with the reference annotation (default: %(default)s)")
    summarize.add_argument("--csv", metavar="FILE",
                           help="also save the table of runs, with every column, as a CSV file")
    summarize.add_argument("--plot", metavar="FILE",
                           help="also save the k-estimate figure. The extension gives the format (png, pdf, svg)")
    summarize.set_defaults(function=_summarize)
    commands.metavar = "{" + ",".join(commands.choices) + "}"     # else a bare "kdomainbench" asks for "command"
    return top


def main(argv=None):
    args = parser().parse_args(argv)
    with warnings.catch_warnings():     # a warning prints as one message, without Python's source line
        warnings.showwarning = lambda message, *_: print(f"kdomainbench: warning: {message}", file=sys.stderr)
        try:
            args.function(args)
        except (ValueError, OSError) as e:      # a wrong argument or a missing file: one line, no traceback
            sys.exit(f"kdomainbench: error: {e}")


if __name__ == "__main__":
    main()
