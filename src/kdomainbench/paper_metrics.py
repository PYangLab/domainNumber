"""The twelve metrics of the paper, computed by the paper's own code.

``metric_scripts/metrics.R`` (eleven metrics) and ``metric_scripts/scs.py`` (SCS, PASTE's code)
are unchanged copies of the scripts that scored the paper's benchmark. Each runs as a separate
process: the first in R, the second in ``kdb_py``, whose pandas version PASTE's code needs.
"""
import json
import os
import subprocess
import tempfile
from pathlib import Path

import pandas as pd

from . import config
from .results import METRICS, h5ad_file, read_clusters

SCRIPTS = Path(__file__).resolve().parent / "metric_scripts"


class MetricsFailed(RuntimeError):
    """The metric code stopped with an error or returned no value.

    The message names the run's ``metric.log``, which holds the output of the metric code.
    """


def metrics(run, h5ad=None, recompute=False, metrics=None):
    """Compute the metrics of the paper for one finished run: all twelve, or those you name.

    Eleven metrics come from ``metrics.R``, run in your R, and SCS from ``scs.py``, run in
    ``kdb_py``. The result is saved as ``metric.csv`` in the run folder, where
    [load_results][kdomainbench.load_results] picks it up, and a later call reads it back.

    The input file needs pixel coordinates in ``obs["pixel_row"]``, ``obs["pixel_col"]`` and
    ``obsm["spatial"]``, and a reference annotation in ``obs["clusters"]`` with at least two
    domains. Every spot needs both an annotation and a label from the run.

    Parameters
    ----------
    run : str or path
        A run folder with ``cluster_results.csv``.
    h5ad : str or path, optional
        The input file. Default: the path recorded in the run's ``run_info.json``. It is read
        only when the metrics are computed, not when ``metric.csv`` is read back.
    recompute : bool
        ``True`` = discard the ``metric.csv`` of the run folder and compute again, for example
        after the annotation changed. The new file holds what this call computes.
    metrics : str or list of str, optional
        The metrics to return. Default: all twelve. The choice decides which script runs:
        asking for ``ARI`` alone runs ``metrics.R``, saves its eleven values in ``metric.csv``
        and returns ``ARI``. ``scs.py`` runs only when ``SCS`` is asked for, and takes much
        longer than ``metrics.R``. A script whose values are in ``metric.csv`` does not run
        again, so a later call can add ``SCS`` to the other eleven.

    Returns
    -------
    pandas.Series
        ``ARI``, ``spARI``, ``NMI``, ``FM``, ``AMI``, ``Purity``, ``HOM``, ``COM``, ``PAS``,
        ``CHAOS``, ``LISI`` and ``SCS``, or those of ``metrics``, in this order. ``SCS`` is NaN
        for a run with one domain.

    Raises
    ------
    MetricsFailed
        The metric code stopped, for example because a package is missing or a spot has no
        label.
    FileNotFoundError
        ``run`` is not a run folder, or the input file or an environment is missing.
    ValueError
        ``metrics`` names a metric that is not one of the twelve.

    Examples
    --------
    >>> kdb.metrics("kdb_results/DR.SC/D3_151509_5k_cpu").round(4).head(3)
    metric
    ARI      0.2333
    spARI    0.2110
    NMI      0.4826
    Name: value, dtype: float64
    >>> kdb.metrics("kdb_results/DR.SC/D3_151509_5k_cpu", metrics=["PAS", "CHAOS"]).round(4)
    metric
    PAS      0.1331
    CHAOS    0.0610
    Name: value, dtype: float64
    """
    run = Path(run)
    if not (run / "cluster_results.csv").is_file():
        raise FileNotFoundError(f"{run} is not a run folder (a folder with cluster_results.csv). "
                                f"For every run under a folder: kdomainbench metrics <folder>")
    asked = METRICS if metrics is None else [metrics] if isinstance(metrics, str) else list(metrics)
    unknown = [name for name in asked if name not in METRICS]
    if unknown:
        raise ValueError(f"unknown metric {', '.join(map(repr, unknown))}. The metrics: {', '.join(METRICS)}")
    names = [name for name in METRICS if name in asked]         # in the order of the paper
    metric_csv = run / "metric.csv"
    # recompute starts from nothing: a value of an earlier annotation must not stand next to the new ones
    stored = (pd.read_csv(metric_csv, index_col="metric")["value"] if metric_csv.exists() and not recompute
              else pd.Series(dtype=float))
    scripts = [  # (script, the metrics it computes, its interpreter), in the order of the paper's command lists
        ("metrics.R", [name for name in METRICS if name != "SCS"], "metrics"),
        ("scs.py", ["SCS"], "py"),
    ]
    todo = [(script, script_metrics, interpreter_key) for script, script_metrics, interpreter_key in scripts
            if set(script_metrics) & set(names) and not set(script_metrics) <= set(stored.index)]
    if not todo:
        return stored[names]
    if h5ad is None:
        record = run / "run_info.json"
        h5ad = json.loads(record.read_text()).get("h5ad") if record.is_file() else None
        if h5ad is None:
            raise FileNotFoundError(f"{run} has no run_info.json that names its input file: pass h5ad=")
        if not Path(h5ad).is_file():
            raise FileNotFoundError(f"input file not found: {h5ad}. Pass h5ad= (--h5ad FILE) when the input file "
                                    f"is elsewhere")
    h5ad = h5ad_file(h5ad)
    clusters = read_clusters(run)
    log_path = run / "metric.log"
    tables = []
    with tempfile.TemporaryDirectory() as scratch, open(log_path, "w") as log:
        log.write(f"[kdomainbench] metrics of {run} on {h5ad}\n")
        labels_csv = Path(scratch) / "cluster_results.csv"
        clusters.to_csv(labels_csv)                 # spot_id,cluster: the header both scripts read
        for script, _, interpreter_key in todo:
            interpreter = config.interpreter(interpreter_key)   # only for the scripts that run: the eleven need no kdb_py
            env = config.child_env("R", metrics=True) if interpreter_key == "metrics" else config.child_env("Python")
            script_csv = Path(scratch) / f"{script}.csv"
            result = subprocess.run([interpreter, str(SCRIPTS / script), str(h5ad), str(labels_csv), str(script_csv)],
                                    env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            log.write(f"[kdomainbench] {interpreter} {script}\n{result.stdout}")
            log.flush()
            if result.returncode:
                tail = "".join(result.stdout.splitlines(True)[-20:])
                raise MetricsFailed(f"{script} failed (exit {result.returncode}), see {log_path}\n{tail}")
            tables.append(pd.read_csv(script_csv))
    computed = pd.concat(tables, ignore_index=True).set_index("metric")["value"]    # as the paper's merge_scs.py
    # SCS compares the labels with their shuffles, so one domain has none (as in the paper's results).
    undefined = {"SCS"} if clusters["cluster"].nunique() == 1 else set()
    expected = [name for _, script_metrics, _ in todo for name in script_metrics]
    missing = [name for name in expected if pd.isna(computed.get(name)) and name not in undefined]
    if missing:
        hint = " (PASTE's code returns no SCS with pandas 3 or later in kdb_py)" if missing == ["SCS"] else ""
        raise MetricsFailed(f"no value for {', '.join(missing)}{hint}, see {log_path}")
    values = pd.Series({**stored, **computed})      # what an earlier call computed stays
    values = values[[name for name in METRICS if name in values.index]].rename_axis("metric").rename("value")
    values.to_csv(metric_csv.with_suffix(".part"))
    os.replace(metric_csv.with_suffix(".part"), metric_csv)     # a cut-short write never stands as metric.csv
    return values[names]
