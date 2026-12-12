# Benchmark the ten methods

This tutorial runs all ten methods on sample 151509 and asks how close each one gets to the
reference domain number (reference k). [Key terms](../quickstart.md#key-terms) explains the
words used here.

!!! tip "Summary"
    ```python
    import kdomainbench as kdb
    h5ad = "data/D3_151509_5k.h5ad"

    results = kdb.run_all(h5ad, kmax=30, device="cpu", out_root="bench/")
    summary = kdb.load_results("bench/")
    kdb.k_accuracy(summary)
    kdb.pl.plot_k_estimates(summary)
    kdb.pl.plot_spatial_grid(results, h5ad)
    ```

## 1. The data

`D3_151509_5k.h5ad` is sample 151509 ([Example data](../installation.md#example-data)).
Its reference annotation has 7 domains, six cortical layers and white matter: **k = 7**.

```python
import kdomainbench as kdb

h5ad = "data/D3_151509_5k.h5ad"
reference = kdb.reference_annotation(h5ad)
kdb.pl.plot_spatial(reference, h5ad, title="Reference annotation (k = 7)", legend=True)
```

![Reference annotation of sample 151509: six cortical layers and white matter](../assets/reference_annotation.png){ width="400" }

## 2. Run every method

```python
results = kdb.run_all(h5ad, kmax=30, device="cpu", out_root="bench/")
```

`run_all` runs all ten with `kmax = 30` and otherwise as their
[method scripts](../overview.md#method-scripts) set them. It returns a dict of method name →
labels, as `kdb.run` returns them, and writes each run to `bench/<method>/D3_151509_5k_cpu/`.

## 3. Estimated k and accuracy

```python
summary = kdb.load_results("bench/")
best_first = kdb.k_accuracy(summary).index      # smallest k error first, then highest ARI
summary.set_index("method").loc[best_first, ["k_estimated", "k_error", "ARI", "NMI"]].round(2)
```

--8<-- "results_table.md"

The methods are sorted by the size of their *k error* (estimated k − reference k), then by
ARI. ARI and NMI compare the domains with the annotated ones
([Evaluate a run](evaluate.md#what-each-score-measures)). The raw numbers are in
[`summary_5k.csv`](../assets/summary_5k.csv).

```python
ax = kdb.pl.plot_k_estimates(summary)
ax.set_title("Estimated k on D3_151509_5k (kmax = 30)")
```

![Estimated k of each method on sample 151509, with the reference k of 7 as a dashed line](../assets/k_estimates.png){ width="620" }

Blue dots are below the reference k and red ones above. A dot on it would be green.

Each figure sorts the methods its own way. `order=` takes a list of method names and gives
them one order, for example `kdb.pl.plot_k_estimates(summary, order=list(best_first))`.

## 4. The domains on the tissue

```python
# results is what run_all returned. In a later session, name the run folders instead:
# finished = summary[summary["success"]]
# results = dict(zip(finished["method"], finished["out_dir"]))
fig = kdb.pl.plot_spatial_grid(results, h5ad)
```

![Spatial domains of the ten methods on sample 151509](../assets/spatial_domains.png)

Compare each map with the reference annotation above. Colors follow the sorted label names, so
the same color in two maps does not mean the same domain.

## 5. The twelve metrics

`kdb.metrics` scores a run with the twelve metrics of the paper, and `kdb.pl.plot_metrics`
draws them. It needs the metric R packages
([Installation](../installation.md#the-metric-packages)):

```python
for run in summary.loc[summary["success"], "out_dir"]:
    kdb.metrics(run)                      # saved as metric.csv in the run folder
summary = kdb.load_results("bench/")      # read again, now with the metrics
kdb.pl.plot_metrics(summary)
```

![The twelve metrics of the ten methods on sample 151509 as a matrix of bars](../assets/metrics.png)

A darker bar is a better rank among the ten methods
([Evaluate a run](evaluate.md#plot-the-metrics) explains the figure).

## Compare two settings

A run replaces the earlier run of its method, dataset and device, so runs with another setting
go to another results folder. The `kmax`, `device_requested` and `device_used` columns tell them
apart:

```python
import pandas as pd

kdb.run_all(h5ad, kmax=20, out_root="bench_kmax20/")
both = pd.concat([kdb.load_results("bench/"), kdb.load_results("bench_kmax20/")])
for kmax, runs in both.groupby("kmax"):
    print(f"kmax = {kmax}", kdb.k_accuracy(runs), sep="\n")
    kdb.pl.plot_k_estimates(runs, order=list(best_first)).set_title(f"kmax = {kmax}")
```

## From the shell

```bash title="terminal"
kdomainbench run --method all --input data/D3_151509_5k.h5ad --out bench/
kdomainbench metrics bench/
kdomainbench summarize bench/ --csv summary.csv --plot k.png
```

The first command runs the methods one after another, and the second needs the metric packages
([Installation](../installation.md#the-metric-packages)). The maps of the domains and the figure
of the metrics are drawn from Python.
