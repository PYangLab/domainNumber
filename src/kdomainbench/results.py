"""Read cluster_results.csv / run_info.json files and score them against the reference annotation."""
import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

# The twelve metrics of the paper, by the names metric.csv uses: adjusted Rand index, spatially
# aware ARI, normalized mutual information, Fowlkes-Mallows index, adjusted mutual information,
# purity, homogeneity, completeness, percentage of abnormal spots, spatial chaos score, local
# inverse Simpson index, spatial coherence score.
METRICS = ["ARI", "spARI", "NMI", "FM", "AMI", "Purity", "HOM", "COM", "PAS", "CHAOS", "LISI", "SCS"]
_BARCODE_COLUMNS = ("spot_id", "cell_id")       # the second is what iSC.MEB writes
_ACCEPTED = {"clusters": "a run folder, the table from kdb.run or kdb.read_clusters, or a pandas Series indexed by "
                         "spot barcode",
             "reference": "an .h5ad file, an AnnData object, a pandas Series indexed by spot barcode or another run"}


def read_clusters(path):
    """Read the domains of one run.

    Parameters
    ----------
    path : str or path
        A run folder, or its ``cluster_results.csv``.

    Returns
    -------
    pandas.DataFrame
        Indexed by ``spot_id``, with the label (as a string) in ``cluster``. Spots without
        a label are left out.

    Raises
    ------
    FileNotFoundError
        There is no such folder or file, or the run did not finish.
    ValueError
        The file has no ``cluster`` column or no column of barcodes, or it is the input
        ``.h5ad`` file.

    Notes
    -----
    The barcodes are read from the column ``spot_id``, or ``cell_id``, wherever it stands, and
    else from the first column that is not ``cluster``.

    Examples
    --------
    >>> clusters = kdb.read_clusters("kdb_results/SpaGCN/D3_151509_5k_cpu")
    >>> clusters["cluster"].nunique()
    4
    """
    path = Path(path)
    if path.is_dir():
        path = path / "cluster_results.csv"
    if path.suffix == ".h5ad":
        raise ValueError(f"{path} is an input file: read_clusters reads a run folder or its cluster_results.csv")
    if not path.is_file():
        if path.name == "cluster_results.csv" and (path.parent / "run_info.json").is_file():
            raise FileNotFoundError(f"{path.parent} has no cluster_results.csv: the run did not finish, "
                                    f"see {path.parent / 'run.log'}")
        raise FileNotFoundError(f"{path} not found. Give one run folder: kdb.load_results(folder)['out_dir'] "
                                f"lists them")
    table = pd.read_csv(path, dtype=str)                       # barcodes stay text, also when they look like numbers
    barcodes = _barcode_column(table)
    if "cluster" not in table or barcodes is None:
        raise ValueError(f"{path} needs a column of spot barcodes (spot_id) and a 'cluster' column. "
                         f"Its columns: {', '.join(table.columns)}")
    table = table.rename(columns={barcodes: "spot_id"})
    return table[["spot_id", "cluster"]].dropna(subset=["cluster"]).set_index("spot_id")


def _barcode_column(table):
    """The barcode column of a labels file, chosen as the Notes of read_clusters say. None when there is none."""
    for name in _BARCODE_COLUMNS:
        if name in table:
            return name
    others = table.columns.drop("cluster", errors="ignore")
    return others[0] if len(others) else None


def as_labels(clusters, argument="clusters"):
    """The labels of a run as text, indexed by barcode as text, without spots that have none. ``argument``
    names the caller's argument in the error message."""
    if isinstance(clusters, (str, Path)):
        clusters = read_clusters(clusters)
    if isinstance(clusters, pd.DataFrame) and "cluster" in clusters:
        barcodes = next((name for name in _BARCODE_COLUMNS if name in clusters), None)
        if barcodes:                                        # the file of a run, read with pandas
            clusters = clusters.set_index(barcodes)
        clusters = clusters["cluster"]
    if not isinstance(clusters, pd.Series):
        raise TypeError(f"{argument} must be {_ACCEPTED[argument]}, not a {type(clusters).__name__}"
                        + (" without a 'cluster' column" if isinstance(clusters, pd.DataFrame) else ""))
    labels = clusters.dropna().astype(str)
    labels.index = labels.index.astype(str)
    if labels.empty:
        raise ValueError(f"{argument} has no label for any spot")
    if labels.index.has_duplicates:
        raise ValueError(f"a spot barcode occurs twice in {argument}: {labels.index[labels.index.duplicated()][0]}")
    return labels


def check_table(summary, *columns):
    """Raise unless ``summary`` is the table of load_results, with these columns."""
    if not isinstance(summary, pd.DataFrame):
        raise TypeError(f"summary must be the table from kdb.load_results, not a {type(summary).__name__}")
    missing = [column for column in ("method", "success", *columns) if column not in summary]
    if missing:
        raise KeyError(f"summary has no column {', '.join(map(repr, missing))}: pass the whole table from "
                       f"kdb.load_results, not a selection of its columns")


def h5ad_file(path, hint=""):
    """The absolute path of an input file. Raises unless it is an ``.h5ad`` file, and ``hint`` ends the
    message about a folder or another kind of file."""
    if hasattr(path, "obs"):
        raise TypeError("expected an .h5ad file, not an AnnData object: save it with adata.write_h5ad(...) first")
    path = Path(path).absolute()
    if path.is_dir():
        raise FileNotFoundError(f"{path} is a folder, not an .h5ad file{hint}")
    if not path.is_file():
        raise FileNotFoundError(f"input file not found: {path}")
    if path.suffix != ".h5ad":
        raise ValueError(f"{path} is not an .h5ad file{hint}")
    return path


def read_obs(h5ad, obsm_key=None):
    """``obs``, and the array ``obsm[obsm_key]``, of an AnnData object or an ``.h5ad`` file."""
    if hasattr(h5ad, "obs"):
        adata = h5ad
    else:
        import anndata
        adata = anndata.read_h5ad(h5ad_file(h5ad), backed="r")
    try:
        if obsm_key is None:
            return adata.obs, None
        if obsm_key not in adata.obsm:
            raise KeyError(f"obsm has no {obsm_key!r} (it has {list(adata.obsm)}): name the spot "
                           f"coordinates with spatial_key=")
        return adata.obs, np.asarray(adata.obsm[obsm_key])
    finally:
        if adata is not h5ad:
            adata.file.close()


def reference_annotation(h5ad, reference_key="clusters"):
    """Read the reference annotation: the annotated domain of each spot.

    Parameters
    ----------
    h5ad : str or path or anndata.AnnData
        The input file, or the data already in memory.
    reference_key : str
        Column of ``obs`` that holds the annotation.

    Returns
    -------
    pandas.Series
        Label (as a string) per spot. Spots without a label are dropped.

    Raises
    ------
    FileNotFoundError
        ``h5ad`` is not a file.
    KeyError
        ``obs`` has no column ``reference_key``. The message lists the columns it has.
    ValueError
        ``h5ad`` is not an ``.h5ad`` file.

    Examples
    --------
    >>> kdb.reference_annotation("data/D3_151509_5k.h5ad").nunique()
    7
    """
    return _annotation(h5ad, reference_key).dropna().astype(str)


def _annotation(h5ad, reference_key):
    """The annotation column of ``obs``: one row per spot of the file, annotated or not."""
    obs, _ = read_obs(h5ad)
    if reference_key not in obs:
        raise KeyError(f"no reference annotation: obs has no column {reference_key!r} "
                       f"(its columns: {', '.join(map(str, obs.columns)) or 'none'})")
    return obs[reference_key]


def evaluate(clusters, reference, reference_key="clusters"):
    """Score one run against the reference annotation.

    ``k_estimated`` counts every label the method returned and ``k_reference`` every annotated
    domain. ARI and NMI use the spots that have both a label and an annotation. NMI is
    normalized by the arithmetic mean of the two entropies (the scikit-learn default).

    Parameters
    ----------
    clusters : pandas.DataFrame or pandas.Series or path
        The run's labels, as returned by [run][kdomainbench.run] or
        [read_clusters][kdomainbench.read_clusters], or its run folder. A table of your own has
        the barcodes as its index, or in a column ``spot_id``, and the labels in ``cluster``.
    reference : path or anndata.AnnData or pandas.Series or pandas.DataFrame
        The ``.h5ad`` file or AnnData object, the labels from
        [reference_annotation][kdomainbench.reference_annotation], or another run (its labels
        or its run folder) to see how far two methods agree.
    reference_key : str
        Column of ``obs`` with the reference annotation, when ``reference`` is a file or an
        AnnData object.

    Returns
    -------
    dict
        ``k_estimated``, ``k_reference``, ``k_error`` (estimated − reference), ``ARI`` and
        ``NMI`` (rounded to 4 digits, while [metrics][kdomainbench.metrics] gives full
        precision) and ``n_spots_scored`` (the spots ARI and NMI were computed on).

    Raises
    ------
    FileNotFoundError
        The run folder or the ``.h5ad`` file is missing.
    KeyError
        ``obs`` has no column ``reference_key``.
    TypeError
        ``clusters`` or ``reference`` is not one of the types above.
    ValueError
        No spot has both a label and an annotation (the two do not use the same barcodes),
        ``clusters`` or the annotation has no label at all, a barcode occurs twice, or the file
        is not an ``.h5ad`` file.

    Warns
    -----
    UserWarning
        ``reference`` is a file or an AnnData object, and some labels belong to none of its
        spots. They are not scored.

    Examples
    --------
    >>> kdb.evaluate("kdb_results/SpaGCN/D3_151509_5k_cpu", "data/D3_151509_5k.h5ad")
    {'k_estimated': 4, 'k_reference': 7, 'k_error': -3, 'ARI': 0.4487, 'NMI': 0.5694, 'n_spots_scored': 4786}
    """
    spots = None
    if isinstance(reference, (str, Path)) and Path(reference).is_dir():
        reference = read_clusters(reference)                # another run
    elif isinstance(reference, (str, Path)) or hasattr(reference, "obs"):
        reference = _annotation(reference, reference_key)
        spots = reference.index
    return _score(as_labels(clusters), as_labels(reference, "reference"), spots)


def _score(labels, reference, spots=None, run=None):
    """The scores of evaluate. ``spots``: every barcode of the input file, when the reference is one.
    ``run``: the run folder of the labels, for the warning."""
    from sklearn.metrics import adjusted_rand_score, normalized_mutual_info_score
    common = labels.index.intersection(reference.index)
    if common.empty:
        raise ValueError(f"the clusters and the reference annotation share no spot. Both must be indexed by the "
                         f"same spot barcodes (a label is for {labels.index[0]!r}, an annotation for "
                         f"{reference.index[0]!r})")
    outside_file = 0 if spots is None else len(labels.index.difference(spots.astype(str)))
    if outside_file:
        whose = f"labels of {run}" if run else "labels"
        warnings.warn(f"{outside_file} of {len(labels)} {whose} belong to no spot of the input file and are not "
                      f"scored: the labels and the file may not use the same spot barcodes", stacklevel=3)
    reference_scored, labels_scored = reference.loc[common], labels.loc[common]
    k_estimated, k_reference = int(labels.nunique()), int(reference.nunique())
    return dict(k_estimated=k_estimated, k_reference=k_reference, k_error=k_estimated - k_reference,
                ARI=round(float(adjusted_rand_score(reference_scored, labels_scored)), 4),
                NMI=round(float(normalized_mutual_info_score(reference_scored, labels_scored)), 4),
                n_spots_scored=len(common))


def load_results(root="kdb_results", reference_key="clusters", score=True, h5ad=None):
    """Collect every run under a folder into one table.

    Reads each ``run_info.json`` under ``root``, at any depth. Each successful run is scored
    against the reference annotation of its own ``.h5ad`` file.

    Parameters
    ----------
    root : str or path
        Folder that holds the run folders.
    reference_key : str
        Column of ``obs`` with the reference annotation.
    score : bool
        ``False`` = only collect the run records, without scoring.
    h5ad : str or path or dict, optional
        Where the input file is now, when the runs were made elsewhere: one file when all
        runs are of one dataset, else ``{dataset: file}``. Default: the path recorded in each
        ``run_info.json``.

    Returns
    -------
    pandas.DataFrame
        One row per run, always with ``method``, ``dataset``, ``device_requested``,
        ``device_used``, ``kmax``, ``k_estimated``, ``k_reference``, ``k_error``, ``ARI``,
        ``NMI``, ``wall_time_s``, ``peak_rss_mb``, ``success``, ``n_spots_scored``,
        ``score_error`` and ``out_dir`` (the run folder), then the other fields of
        ``run_info.json`` except ``command`` (``n_spots`` is the number of labeled spots). A run
        that could not be scored, for example because its file has no annotation, has the
        reason in ``score_error`` and no ``k_reference``, ``k_error``, ``ARI`` or ``NMI``. With
        ``reference_key="clusters"``, a run with a ``metric.csv`` from
        [metrics][kdomainbench.metrics] also has the other metrics of its ``metric.csv`` as columns.
        The table is empty, with the columns above, when ``root`` holds no run.

    Raises
    ------
    FileNotFoundError
        ``root`` is not a folder, or a file given as ``h5ad`` does not exist or is a folder.
    TypeError
        ``h5ad`` is an AnnData object, not a file.
    ValueError
        A file given as ``h5ad`` is not an ``.h5ad`` file, ``h5ad`` is one file and the runs
        are of several datasets, or ``h5ad`` names a dataset that has no run under ``root``.

    Warns
    -----
    UserWarning
        Successful runs could not be scored, for example because their input file is not
        found, or labels of a run belong to no spot of its input file. A file without an
        annotation gives no warning.

    Examples
    --------
    >>> summary = kdb.load_results("kdb_results")
    >>> summary[["method", "k_estimated", "k_error", "ARI"]].head(3)
            method  k_estimated  k_error     ARI
    0     BNPSpace            2       -5  0.0480
    1   BayesSpace            4       -3  0.3745
    2  CellCharter            2       -5  0.3657
    """
    if not Path(root).is_dir():
        raise FileNotFoundError(f"no such folder: {root}")
    if h5ad is not None:
        for file in h5ad.values() if isinstance(h5ad, dict) else [h5ad]:
            h5ad_file(file)
    rows = []
    for info_file in sorted(Path(root).rglob("run_info.json")):
        try:
            info = {"success": False, **json.loads(info_file.read_text())}      # a record made by hand may lack it
        except (ValueError, TypeError):         # a record cut short, e.g. by a full disk, or not a JSON object
            info = dict(success=False, score_error=f"run_info.json cannot be read: {info_file.parent}")
        info["out_dir"] = str(info_file.parent)
        info.pop("command", None)               # a long list, of no use as a table column
        rows.append(info)
    datasets = sorted({info["dataset"] for info in rows if "dataset" in info})
    if isinstance(h5ad, dict):
        unknown = sorted(set(h5ad) - set(datasets))
        if unknown:
            raise ValueError(f"h5ad names a dataset without a run under {root}: {', '.join(unknown)}. The runs are "
                             f"of {', '.join(datasets)}")
    elif h5ad is not None and len(datasets) > 1:    # one file would score them all
        raise ValueError(f"the runs under {root} are of {len(datasets)} datasets ({', '.join(datasets)}): "
                         f"pass h5ad={{dataset: file}}")
    references, unscored = {}, []
    for info in rows:
        if info.get("success") and score:
            if isinstance(h5ad, dict):
                file = h5ad.get(info.get("dataset"), info.get("h5ad"))
            else:
                file = h5ad or info.get("h5ad")
            try:
                labels = as_labels(info["out_dir"])
                info["k_estimated"] = int(labels.nunique())     # also for a record made by hand, which has none
                if file is None:
                    raise ValueError("run_info.json names no input file")
                if file not in references:
                    references[file] = _annotation(file, reference_key)
                info.update(_score(labels, as_labels(references[file], "reference"), references[file].index,
                                   info["out_dir"]))
            except KeyError as e:               # a file without annotation: no score, and nothing to warn of
                info["score_error"] = e.args[0]
            except (OSError, ValueError) as e:
                info["score_error"] = str(e)
                unscored.append(str(e))
            metric_csv = Path(info["out_dir"]) / "metric.csv"
            if reference_key == "clusters" and metric_csv.exists():   # metrics.R scores against obs["clusters"]
                metric = pd.read_csv(metric_csv, index_col="metric")["value"]
                info.update(metric.drop(["ARI", "NMI"], errors="ignore"))                # the same two as evaluate's
    if unscored:
        warnings.warn(f"successful runs without a score: {len(unscored)} (the score_error column says why). "
                      f"The first: {unscored[0]}. Pass h5ad= when the input file is elsewhere", stacklevel=2)
    first = ["method", "dataset", "device_requested", "device_used", "kmax", "k_estimated", "k_reference",
             "k_error", *METRICS, "wall_time_s", "peak_rss_mb", "success", "n_spots_scored", "score_error", "out_dir"]
    table = pd.DataFrame(rows)
    optional = set(METRICS) - {"ARI", "NMI"}        # the ten metrics that need a metric.csv
    for column in first:
        if column not in table and column not in optional:
            table[column] = pd.NA
    for column in ("k_estimated", "k_reference", "k_error", "n_spots", "n_spots_scored"):
        if column in table:
            table[column] = table[column].astype("Int64")       # integers, also when some runs have none
    present = [column for column in first if column in table]
    others = [column for column in table if column not in first]
    return table[present + others]


def k_accuracy(summary):
    """Summarize how well each method estimates k.

    Each method is summarized over all its runs in ``summary``. Filter the table first to
    compare within one dataset or device. Failed runs and runs without a reference
    annotation are left out.

    Parameters
    ----------
    summary : pandas.DataFrame
        The table from [load_results][kdomainbench.load_results].

    Returns
    -------
    pandas.DataFrame
        One row per method, best first (smallest mean absolute k error, then highest mean ARI):
        ``runs``, ``mean_abs_k_error``, ``exact_rate`` (fraction of runs with exactly the
        reference k) and ``mean_ARI``, the three rounded to 4 digits. Empty when no run has a
        reference annotation.

    Raises
    ------
    TypeError
        ``summary`` is not a table, for example a folder name.
    KeyError
        ``summary`` lacks a column of the [load_results][kdomainbench.load_results] table.

    Warns
    -----
    UserWarning
        There are successful runs, but none of them could be scored. The warning quotes
        the first ``score_error``.

    Examples
    --------
    >>> kdb.k_accuracy(kdb.load_results("kdb_results")).head(3)
             runs  mean_abs_k_error  exact_rate  mean_ARI
    method
    PRECAST     1               2.0         0.0    0.2615
    DeepST      1               3.0         0.0    0.5416
    SpaGCN      1               3.0         0.0    0.4487
    """
    check_table(summary, "k_reference", "k_error", "ARI")
    done = summary[summary["success"].astype(bool)]
    scored = done[done["k_reference"].notna()]
    if len(done) and scored.empty:
        reason = done.get("score_error", pd.Series(dtype=object)).dropna()     # a table made by hand may lack it
        warnings.warn("no successful run could be scored" + (f": {reason.iloc[0]}" if len(reason) else ""),
                      stacklevel=2)
    return (scored.assign(abs_k_error=scored["k_error"].abs(), exact=scored["k_error"].eq(0))
            .groupby("method")
            .agg(runs=("k_error", "size"), mean_abs_k_error=("abs_k_error", "mean"),
                 exact_rate=("exact", "mean"), mean_ARI=("ARI", "mean"))
            .round(4)
            .sort_values(["mean_abs_k_error", "mean_ARI"], ascending=[True, False]))
