"""Figures: estimated vs reference k, the metrics, run time / memory, and spatial domain maps."""
import re

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import FancyBboxPatch, Rectangle
from matplotlib.ticker import LogLocator, MaxNLocator, ScalarFormatter

from .registry import METHODS
from .results import as_labels, check_table, read_obs

__all__ = ["plot_k_estimates", "plot_metrics", "plot_runtime", "plot_spatial", "plot_spatial_grid"]


def __dir__():          # tab completion of kdb.pl shows the plots, not the imports
    return __all__


def _successful(summary, *columns):
    """The successful runs of ``summary``, which must be the table of load_results with these columns."""
    check_table(summary, *columns)
    done = summary["success"].astype(bool)      # astype: the column of an empty table is not boolean
    if not done.any():
        raise ValueError("no successful run in the summary")
    return summary[done]


def _ordered(order, summary):
    """``order`` as a list without repeats. Raises for a name that is neither in ``summary`` nor a method."""
    order = list(dict.fromkeys([order] if isinstance(order, str) else order))
    known = set(summary["method"]) | set(METHODS)           # a method that failed or was not run is no typo
    unknown = [name for name in order if name not in known]
    if not order:
        raise ValueError("order is empty")
    if unknown:
        raise ValueError(f"unknown method in order: {', '.join(map(str, unknown))}. The methods of the summary are "
                         f"{', '.join(dict.fromkeys(summary['method'].astype(str)))}")
    return order


def plot_k_estimates(summary, ax=None, k_reference=None, order=None):
    """Plot the estimated k of each method against the reference domain number.

    One row per method and one dot per estimate, laid out as Fig. 2b and 2c of the paper. A
    dashed line marks the reference domain number. A dot is blue when the method returned
    fewer domains than the reference, green when it returned as many, and red when it
    returned more.

    Parameters
    ----------
    summary : pandas.DataFrame
        The table from [load_results][kdomainbench.load_results]. Failed runs are left out.
    ax : matplotlib.axes.Axes, optional
        Axes to draw on. Default: a new figure. The legend is drawn to the right of the axes.
    k_reference : int, optional
        Reference domain number of every run, for a file without an annotation. Default: the
        ``k_reference`` column of ``summary``.
    order : list of str, optional
        The methods to show, in this order, by their names in ``summary``. Give the same list to
        every figure to keep one order. A method without a successful run keeps an empty row.
        Default: every method, sorted by the median of its estimates.

    Returns
    -------
    matplotlib.axes.Axes
        The plot. ``ax.figure.savefig(..., bbox_inches="tight")`` saves it with its legend.

    Raises
    ------
    TypeError
        ``summary`` is not a table.
    KeyError
        ``summary`` lacks a column of the [load_results][kdomainbench.load_results] table.
    ValueError
        ``summary`` has no successful run.

    Notes
    -----
    * Runs of a method at the same place on the x axis share one dot, and its area gives
      their number.
    * When the runs have different reference domain numbers (several datasets), the x axis
      is the k error, estimated k − reference k.
    * Runs without a reference annotation are left out when other runs have one. When no
      run has one, the dots are gray and there is no line.
    * The paper's panels also shade a dot by the size of its error. Here the position on the
      x axis gives the size, and the color only the direction.

    Examples
    --------
    >>> summary = kdb.load_results("kdb_results")
    >>> ax = kdb.pl.plot_k_estimates(summary)
    >>> ax.figure.savefig("k_estimates.png", dpi=150, bbox_inches="tight")
    """
    successful = _successful(summary, "k_estimated")
    k = successful["k_estimated"].astype(float)
    reference = successful.get("k_reference", np.nan) if k_reference is None else k_reference
    error = (k - reference).astype(float)
    scored = error.notna()
    if scored.any():                                    # then the figure is about the runs with a reference
        successful, k, error = successful[scored], k[scored], error[scored]
    references = (k - error).dropna().unique()          # the reference k of each run, recovered as k - error
    several_references = len(references) > 1            # then only the k error is comparable
    runs = successful.assign(x=error if several_references else k, side=np.sign(error))
    if order is None:
        order = list(runs.groupby("method")["x"].median().sort_values(kind="stable").index)
    else:
        order = _ordered(order, summary)
    runs = runs[runs["method"].isin(order)]
    dots = runs.groupby(["method", "x"], as_index=False).agg(side=("side", "first"), runs=("x", "size"))
    max_runs_per_dot = dots["runs"].max()
    area = (60 if max_runs_per_dot == 1 else 170) / max_runs_per_dot   # of one run, in points squared: the largest dot fits its row
    colors = {-1: "#3A6BA5", 0: "#659B72", 1: "#C65A36"}                # of Fig. 2b, by the sign of the k error
    meanings = {-1: "fewer domains", 0: "as many domains", 1: "more domains"}
    ax = ax or plt.subplots(figsize=(5.2, 0.3 * len(order) + 1.2))[1]
    ax.scatter(dots["x"], dots["method"].map(order.index), s=area * dots["runs"], zorder=3, edgecolors="black",
               linewidths=0.6, c=[colors.get(side, "0.55") for side in dots["side"]])     # gray without a reference
    marks, handles, names = list(dots["x"]), [], []
    if len(references):
        line = 0 if several_references else references[0]
        marks.append(line)
        handles.append(ax.axvline(line, ls="--", lw=1, color="0.45", zorder=1))
        names.append("estimated k = reference k" if several_references
                     else f"reference domain number ({references[0]:g})")
        for side in sorted(set(dots["side"])):
            handles.append(Line2D([], [], ls="", marker="o", ms=7, mfc=colors[side], mec="black", mew=0.6))
            names.append(meanings[side])
    if max_runs_per_dot > 1:
        for n in (1, int(max_runs_per_dot)):
            handles.append(ax.scatter([], [], s=area * n, color="0.8", edgecolors="black", linewidths=0.6))
            names.append("1 run" if n == 1 else f"{n} runs")
    if handles:
        ax.legend(handles, names, frameon=False, loc="upper left", bbox_to_anchor=(1.01, 1), borderaxespad=0)
    ax.set_yticks(range(len(order)), order)
    ax.set_ylim(len(order) - 0.4, -0.6)                 # the smallest estimate on top
    span = max(marks) - min(marks)
    pad = max(0.6, 0.06 * span, 1 - span / 2)           # room for the dots, and at least two whole numbers of k
    ax.set_xlim(min(marks) - pad, max(marks) + pad)
    ax.set_xlabel("k error (estimated k − reference k)" if several_references else "estimated number of domains (k)")
    ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    ax.grid(axis="y", color="0.92", lw=0.8)
    ax.set_axisbelow(True)
    return ax


# Fig. 2f of the paper: the four groups of metrics with their colors, in the figure's column order.
_METRIC_GROUPS = {"Concordance": ("#D66713", ["spARI", "ARI", "NMI", "FM", "AMI", "Purity"]),
                  "Completeness": ("#4E88C7", ["HOM", "COM"]),
                  "Spatial coherence": ("#7651A8", ["LISI", "SCS"]),
                  "Stability": ("#4A4A4A", ["PAS", "CHAOS"])}
_LOWER_IS_BETTER = {"LISI", "PAS", "CHAOS"}


def _axis_top(high):
    """A round number at or above ``high``: the right end of a metric's axis."""
    if high <= 0:
        return 1
    step = 10 ** np.floor(np.log10(high)) / 2
    return np.ceil(high / step - 1e-9) * step


def plot_metrics(summary, ax=None, order=None):
    """Plot the metrics of each method as a matrix of bars.

    One row per method and one column per metric, laid out as Fig. 2f of the paper. The length
    of a bar is the value of the metric, on the metric's own axis below the column. The fill is
    the rank of the method among the methods for that metric: the darker, the better. The
    arrow above a column says whether higher or lower is better.

    Parameters
    ----------
    summary : pandas.DataFrame
        The table from [load_results][kdomainbench.load_results]. The columns of the twelve
        metrics are there for the runs scored with [metrics][kdomainbench.metrics]. A method
        whose runs were not scored has ``n/a`` in the other columns, and a table without any
        scored run shows ``ARI`` and ``NMI`` only. Failed runs are left out.
    ax : matplotlib.axes.Axes, optional
        Axes to draw on, about 8 by 5 inches for ten methods. Default: a new figure.
    order : list of str, optional
        The methods to show, in this order, by their names in ``summary``. Give the same list to
        every figure to keep one order. A method without a successful run keeps an empty row.
        Default: every method, in the order of its first successful run in ``summary``.

    Returns
    -------
    matplotlib.axes.Axes
        The plot. ``ax.figure.savefig(..., bbox_inches="tight")`` saves it.

    Raises
    ------
    TypeError
        ``summary`` is not a table.
    KeyError
        ``summary`` lacks a column of the [load_results][kdomainbench.load_results] table.
    ValueError
        ``summary`` has no successful run, or none of its runs has a metric value.

    Notes
    -----
    * With several runs per method, a bar is the mean over the runs that have a value, and
      the whisker is their standard deviation. Filter ``summary`` first to compare within one
      dataset or device. In the paper the datasets of each data source are averaged first, and
      a bar is the mean over the five sources.
    * An axis runs from 0 to a round number above the highest value, and from below 0 when a
      value is negative. The axes of the paper's panel are set by hand and do not all start
      at 0.
    * Methods with the same value share the better rank. ``n/a`` marks a metric without a
      value, such as SCS of a run with one domain.

    Examples
    --------
    >>> summary = kdb.load_results("kdb_results")
    >>> ax = kdb.pl.plot_metrics(summary)
    >>> ax.figure.savefig("metrics.png", dpi=150, bbox_inches="tight")
    """
    successful = _successful(summary)
    groups = {}
    for group, (color, names) in _METRIC_GROUPS.items():
        names = [name for name in names if name in successful and successful[name].notna().any()]
        if names:
            groups[group] = color, names
    if not groups:
        raise ValueError("no run in the summary has a metric value. kdb.metrics(run) computes them, "
                         "or from the shell: kdomainbench metrics <folder>")
    methods = list(dict.fromkeys(successful["method"])) if order is None else _ordered(order, summary)
    y = np.arange(len(methods))[::-1]                           # the first method on top
    # Layout, in data units. x: one unit per metric, of which a bar's cell takes `width`, and `gap` more
    # between two groups. y: one unit per method. Above the matrix: the arrows (top + 0.36) and the group
    # titles (from top + 0.75). Below it: each metric's axis (-0.8), its tick labels (-1.0) and its name
    # (from -1.55), then the key (from -3.4). When one of these moves, set_ylim at the end must follow.
    width, gap, pad = 0.84, 0.6, 0.08       # pad: the margin around the matrix
    x = 0                                   # the left edge of the next cell
    right = sum(len(names) for _, names in groups.values()) + gap * (len(groups) - 1) - pad
    shades = {group: LinearSegmentedColormap.from_list(group, ["#F7F7F7", color])
              for group, (color, _) in groups.items()}
    key_width = 7.4                         # of the key below the matrix, which a narrow matrix must not cut
    ax = ax or plt.subplots(figsize=(0.52 * max(right, key_width) + 1.2, 0.3 * len(methods) + 2.4))[1]
    ax.barh(y[1::2], right + 2 * pad, left=-pad, height=1, color="#F0F0F0", zorder=0)     # every second row
    top = len(methods) - 0.5                # the upper edge of the matrix
    whiskers = False                        # True once a method has several runs
    for group, (color, names) in groups.items():
        one_column = len(names) == 1
        extra = 0.3 if one_column else 0                        # a title is wider than one column
        ax.add_patch(FancyBboxPatch((x - extra, top + 0.75), len(names) - 1 + width + 2 * extra, 0.95, fc=color,
                                    ec="none", boxstyle="round,pad=0,rounding_size=0.15", clip_on=False))
        ax.text(x + (len(names) - 1 + width) / 2, top + 1.22, group.replace(" ", "\n"), color="white", ha="center",
                va="center", fontsize="x-small" if one_column else "small", linespacing=0.95)
        for metric in names:
            runs = successful[metric].astype(float).groupby(successful["method"])
            # 12 decimals: means that differ only by floating-point rounding share one rank
            mean, deviation = runs.mean().reindex(methods).round(12), runs.std().reindex(methods)
            lower = metric in _LOWER_IS_BETTER
            rank = (mean if lower else -mean).rank(method="min")
            fill = shades[group](1 - (rank - 1) / max(rank.count() - 1, 1))
            spread = deviation.fillna(0)
            low, high = min((mean - spread).min(), 0), _axis_top((mean + spread).max())

            def at(value):                          # where a value lies on the metric's axis, inside its cell
                return x + width * (value - low) / (high - low)
            has_value = mean.notna().to_numpy()
            ax.barh(y[has_value], (at(mean) - at(0))[has_value], left=at(0), height=width, color=fill[has_value],
                    edgecolor="black", linewidth=0.6, zorder=2)
            has_deviation = deviation.notna().to_numpy()
            whiskers = whiskers or has_deviation.any()
            ax.errorbar(at(mean)[has_deviation], y[has_deviation],
                        xerr=(at(mean + deviation) - at(mean))[has_deviation], fmt="none",
                        ecolor="black", elinewidth=0.8, capsize=2, zorder=3)
            for row in y[~has_value]:
                ax.text(x + width / 2, row, "n/a", ha="center", va="center", fontsize="x-small", color="0.45")
            ax.text(x + width / 2, top + 0.36, "↓" if lower else "↑", ha="center", va="center",
                    color="#C0392B" if lower else "black", fontweight="bold")
            # the metric's axis under its column, with a tick at 0 and at its end
            ax.hlines(-0.8, x, x + width, color="black", lw=0.6)
            ax.vlines([at(0), x + width], -0.88, -0.72, color="black", lw=0.6)
            ax.text(at(0), -1.0, "0", ha="left", va="top", fontsize="x-small")
            ax.text(x + width, -1.0, f"{high:g}", ha="right", va="top", fontsize="x-small")
            ax.text(x + width / 2, -1.55, metric, ha="right", va="top", rotation=45, rotation_mode="anchor")
            x += 1
        x += gap
    ax.add_patch(Rectangle((-pad, -0.5), right + 2 * pad, len(methods), fill=False, ec="black", lw=0.6, zorder=4))
    # the key, below the matrix: one ramp per group, then the arrows and the whisker
    ax.text(0, -3.4, "Rank among the methods", va="center", fontsize="small", fontweight="bold")
    for i, group in enumerate(groups):
        ax.pcolormesh(np.linspace(0, 3, 51), [-3.98 - 0.3 * i, -3.76 - 0.3 * i], np.linspace(0, 1, 50)[None],
                      cmap=shades[group], rasterized=True)
    below = -3.8 - 0.3 * len(groups)                            # under the last ramp
    ax.text(0, below, "worst", ha="left", va="top", fontsize="small")
    ax.text(3, below, "best", ha="right", va="top", fontsize="small")
    shown = {metric for _, names in groups.values() for metric in names}
    notes = []                                                  # (text, color)
    if shown - _LOWER_IS_BETTER:
        notes.append(("↑  higher is better", "black"))
    if shown & _LOWER_IS_BETTER:
        notes.append(("↓  lower is better", "#C0392B"))
    notes.append(("bar: mean over the runs" if whiskers else "bar: value of the metric", "black"))
    if whiskers:
        notes.append(("whisker: standard deviation", "black"))
    for i, (text, color) in enumerate(notes):
        ax.text(3.9, -3.4 - 0.55 * i, text, va="center", fontsize="small", color=color)
    ax.set_xlim(-pad, max(right + pad, key_width))
    ax.set_ylim(min(-4.35 - 0.3 * len(groups), -3.15 - 0.55 * len(notes)), top + 1.75)
    ax.set_yticks(y, methods)
    ax.set_xticks([])
    ax.tick_params(length=0)
    ax.spines[:].set_visible(False)
    return ax


def plot_runtime(summary, metric="wall_time_s", ax=None, log=True, order=None):
    """Plot run time or memory per method, CPU and GPU runs side by side.

    Parameters
    ----------
    summary : pandas.DataFrame
        The table from [load_results][kdomainbench.load_results]. Failed runs are left out.
    metric : str
        ``"wall_time_s"`` (run time, s), ``"peak_rss_mb"`` (peak host memory, MB), or another
        numeric column of ``summary``.
    ax : matplotlib.axes.Axes, optional
        Axes to draw on. Default: a new figure.
    log : bool
        Log-scale y axis.
    order : list of str, optional
        The methods to show, in this order, by their names in ``summary``. Give the same list to
        every figure to keep one order. A method without a successful run keeps an empty row.
        Default: every method, sorted by its mean over the devices, the smallest first.

    Returns
    -------
    matplotlib.axes.Axes
        The plot.

    Raises
    ------
    TypeError
        ``summary`` is not a table.
    KeyError
        ``summary`` has no column ``metric``.
    ValueError
        ``summary`` has no successful run, or none with a value in ``metric``.

    Notes
    -----
    * A bar is the mean over the runs of a method on one device (``device_used``). A method
      without GPU code has only a CPU bar, also for runs made with ``device="gpu"``.

    Examples
    --------
    >>> summary = kdb.load_results("kdb_results")
    >>> ax = kdb.pl.plot_runtime(summary)
    >>> ax.figure.savefig("runtime.png", dpi=150, bbox_inches="tight")
    >>> ax = kdb.pl.plot_runtime(summary, metric="peak_rss_mb", log=False)
    """
    successful = _successful(summary, "device_used")
    if metric not in successful:
        raise KeyError(f"summary has no column {metric!r}: metric= names a numeric column of the table, "
                       f"for example 'wall_time_s' or 'peak_rss_mb'")
    if not successful[metric].notna().any():
        raise ValueError(f"no successful run has a value in {metric!r}")
    means = successful.pivot_table(index="method", columns="device_used", values=metric, aggfunc="mean")
    if order is None:
        order = means.mean(axis=1).sort_values().index
    else:
        order = _ordered(order, summary)
    means = means.reindex(order)
    ax = ax or plt.subplots(figsize=(max(5, 0.6 * len(means) + 2), 3.5))[1]
    means.plot.bar(ax=ax, width=0.8, logy=log)
    if log:                                         # plain numbers at 1, 2 and 5 per decade
        ax.yaxis.set_major_locator(LogLocator(subs=(1, 2, 5)))
        ax.yaxis.set_major_formatter(ScalarFormatter())
        ax.minorticks_off()
    ax.set_ylabel({"wall_time_s": "run time (s)", "peak_rss_mb": "peak memory (MB)"}.get(metric, metric))
    ax.set_xlabel("")
    ax.set_xticklabels(ax.get_xticklabels(), rotation=45, ha="right")
    ax.legend(title="device")
    return ax


def plot_spatial(clusters, h5ad, ax=None, title=None, s=8, spatial_key="spatial", legend=False):
    """Plot the spatial domains of one run on the tissue.

    Parameters
    ----------
    clusters : pandas.DataFrame or pandas.Series or path
        Labels indexed by spot: what [run][kdomainbench.run] returns, a Series, or a run
        folder.
    h5ad : str or path or anndata.AnnData
        The input file or the data in memory. Its ``obsm[spatial_key]`` gives the spot
        positions.
    ax : matplotlib.axes.Axes, optional
        Axes to draw on. Default: a new figure.
    title : str, optional
        Default ``"k = <number of domains>"``.
    s : float
        Marker size.
    spatial_key : str
        Key of the coordinates in ``obsm``.
    legend : bool
        Name the domains in a legend beside the map.

    Returns
    -------
    matplotlib.axes.Axes
        The map.

    Raises
    ------
    FileNotFoundError
        The run folder or the ``.h5ad`` file is missing.
    KeyError
        ``obsm`` has no ``spatial_key``.
    TypeError
        ``clusters`` holds several runs. [plot_spatial_grid][kdomainbench.plotting.plot_spatial_grid]
        draws those.
    ValueError
        No label belongs to a spot of the file: the two do not use the same barcodes.

    Examples
    --------
    >>> kdb.pl.plot_spatial("kdb_results/SpaGCN/D3_151509_5k_cpu", "data/D3_151509_5k.h5ad")
    """
    if isinstance(clusters, dict):
        raise TypeError("clusters holds several runs: kdb.pl.plot_spatial_grid draws them")
    obs, coordinates = read_obs(h5ad, spatial_key)
    return _draw_domains(as_labels(clusters), obs, coordinates, ax, title, s, legend)


def _draw_domains(labels, obs, coordinates, ax, title, s, legend):
    """The map of plot_spatial: ``labels`` on the spots of ``obs`` at their ``coordinates``."""
    labels = labels.reindex(obs.index.astype(str))                  # spots without a label are not drawn
    if labels.isna().all():
        raise ValueError("no label belongs to a spot of the file. Both must use the same spot barcodes")
    ax = ax or plt.subplots(figsize=(4, 4))[1]
    # natural order: 2 before 10, Layer1 ... Layer6 before WM
    domains = sorted(labels.dropna().unique(),
                     key=lambda name: [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", name)])
    colors = plt.get_cmap("tab10").colors
    if len(domains) > 10:                       # 40 distinct colors: enough for kmax = 30
        colors = plt.get_cmap("tab20").colors + plt.get_cmap("tab20b").colors
    for i, domain in enumerate(domains):
        spots = (labels == domain).to_numpy()
        ax.scatter(coordinates[spots, 0], coordinates[spots, 1], s=s, color=colors[i % len(colors)],
                   label=domain, linewidths=0)
    ax.set_aspect("equal")
    ax.invert_yaxis()
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_title(title or f"k = {len(domains)}")
    if legend:
        ax.legend(loc="center left", bbox_to_anchor=(1, 0.5), frameon=False, markerscale=2)
    return ax


def plot_spatial_grid(results, h5ad, ncols=5, s=4, spatial_key="spatial"):
    """Plot the spatial domains of several runs in a grid.

    Parameters
    ----------
    results : dict
        Name -> clusters or run folder, as [run_all][kdomainbench.run_all] returns. For
        finished runs: ``{name: folder}``.
    h5ad : str or path or anndata.AnnData
        The input file or the data in memory.
    ncols : int
        Maps per row, at least 1. Fewer runs than that fill one row.
    s : float
        Marker size.
    spatial_key : str
        Key of the coordinates in ``obsm``.

    Returns
    -------
    matplotlib.figure.Figure
        The grid. ``fig.savefig(...)`` saves it.

    Raises
    ------
    FileNotFoundError
        A run folder or the ``.h5ad`` file is missing.
    KeyError
        ``obsm`` has no ``spatial_key``.
    TypeError
        ``results`` is not a dict of runs.
    ValueError
        ``results`` is empty, or the labels of a run do not use the barcodes of the file. The
        message starts with the name of that run.

    Examples
    --------
    >>> results = kdb.run_all("data/D3_151509_5k.h5ad")
    >>> kdb.pl.plot_spatial_grid(results, "data/D3_151509_5k.h5ad").savefig("domains.png")

    For finished runs:

    >>> summary = kdb.load_results("kdb_results")
    >>> ok = summary[summary["success"]]
    >>> runs = dict(zip(ok["method"], ok["out_dir"]))
    >>> fig = kdb.pl.plot_spatial_grid(runs, "data/D3_151509_5k.h5ad")
    """
    if not isinstance(results, dict):
        raise TypeError(f"results must be {{name: clusters}}, as kdb.run_all returns, not a {type(results).__name__}")
    if not results:
        raise ValueError("no runs to plot: results is empty")
    if ncols < 1:
        raise ValueError("ncols must be at least 1")
    obs, coordinates = read_obs(h5ad, spatial_key)
    n = len(results)
    ncols = min(ncols, n)
    nrows = int(np.ceil(n / ncols))
    fig, axes = plt.subplots(nrows, ncols, figsize=(3 * ncols, 3 * nrows), squeeze=False)
    for ax, (name, clusters) in zip(axes.flat, results.items()):
        try:
            labels = as_labels(clusters)
            _draw_domains(labels, obs, coordinates, ax, f"{name} (k = {labels.nunique()})", s, legend=False)
        except TypeError as e:                  # which of the runs it is
            plt.close(fig)
            raise TypeError(f"{name}: {e}") from None
        except ValueError as e:
            plt.close(fig)
            raise ValueError(f"{name}: {e}") from None
    for ax in list(axes.flat)[n:]:
        ax.axis("off")
    fig.tight_layout()
    return fig
