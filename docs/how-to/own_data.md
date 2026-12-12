# Your own data

This guide takes one 10x Visium sample from its Space Ranger folder to spatial domains on the
tissue. It needs no annotation. If you have one, the last step also scores the methods.
[Key terms](../quickstart.md#key-terms) explains the words used here, such as `kmax`.

!!! tip "Summary"
    ```python
    import kdomainbench as kdb
    h5ad = "my_sample.h5ad"                         # built in step 1

    results = kdb.run_all(h5ad, methods=["DR.SC", "SpaGCN", "iSC.MEB"], out_root="my_results/")
    summary = kdb.load_results("my_results/")       # the k of each method
    kdb.pl.plot_k_estimates(summary)
    kdb.pl.plot_spatial_grid(results, h5ad)         # their domains on the tissue
    ```

## 1. Make the input file

Space Ranger writes one `outs/` folder per sample. Run this step in the `kdb_py` environment
(`conda activate kdb_py`, or `conda activate $KDB_ENVS_DIR/kdb_py` when `KDB_ENVS_DIR` is set),
which has scanpy, and turn the folder into one `.h5ad` file:

```python
import scanpy as sc

adata = sc.read_visium("path/to/sample/outs")     # reads filtered_feature_bc_matrix.h5 and spatial/
adata.var_names_make_unique()
adata = adata[adata.obs["in_tissue"] == 1].copy()

adata.obs["pixel_row"] = adata.obsm["spatial"][:, 1]
adata.obs["pixel_col"] = adata.obsm["spatial"][:, 0]
adata.obs["array_row"] = adata.obs["array_row"].astype(int)
adata.obs["array_col"] = adata.obs["array_col"].astype(int)

adata.write_h5ad("my_sample.h5ad")
print(adata)
# AnnData object with n_obs × n_vars = <spots> × <genes>
#     obs: 'in_tissue', 'array_row', 'array_col', 'pixel_row', 'pixel_col'
#     var: 'gene_ids', 'feature_types', 'genome'
#     uns: 'spatial'
#     obsm: 'spatial'
```

The file now holds the raw counts and the three sets of coordinates the methods read
([Inputs](../tutorials/run.md#inputs)). Keep the counts raw. The method scripts expect them and
do their own normalization.

??? note "If you already have an `.h5ad` file"
    Check three things. `X` must hold the raw counts. The coordinates must be there under the
    four `obs` names above and in `obsm["spatial"]`. And kDomainBench reads `obs["clusters"]` as
    the reference annotation, so rename that column when it holds something else, such as
    clusters from scanpy.

## 2. Run methods

Go back to the Python that has `kdomainbench` (Installation, step 1). After an install
[from the repository](../installation.md#step-1-install-the-package), `kdb_py` has both, so you
can stay there.

Start with three methods to see that everything works. DR.SC and iSC.MEB run in your R and
SpaGCN in `kdb_py`, so the three test both set-ups:

```python
import kdomainbench as kdb

h5ad = "my_sample.h5ad"
results = kdb.run_all(h5ad, methods=["DR.SC", "SpaGCN", "iSC.MEB"], out_root="my_results/")
```

Each method prints its output and, when it finishes, one line with its estimated k. A method
that fails is reported as `failed` or `not run` and does not stop the others
([Run several methods](../tutorials/run.md#run-several-methods)).

Each call runs the methods it names and leaves the other runs in `my_results/` alone, so more
methods can follow later, for example `methods=["PRECAST", "SC.MEB"]`. Without `methods`, all
ten run.

## 3. Read the result

`kdb.load_results` collects every run of the folder, in this session or a later one:

```python
summary = kdb.load_results("my_results/")
summary[["method", "k_estimated"]]
#     method  k_estimated
# 0    DR.SC           15
# 1   SpaGCN            4
# 2  iSC.MEB            3

finished = summary[summary["success"]]
results = {method: kdb.read_clusters(run_dir)
           for method, run_dir in zip(finished["method"], finished["out_dir"])}
```

Without an annotation the `k_error`, `ARI` and `NMI` columns are empty, and the `score_error`
column says `no reference annotation`.

Plot the estimates and the domains, and save the figures:

```python
ax = kdb.pl.plot_k_estimates(summary)                      # one dot per method
ax.figure.savefig("k_estimates.png", dpi=150, bbox_inches="tight")

fig = kdb.pl.plot_spatial_grid(results, h5ad)              # one map per method
fig.savefig("domains.png", dpi=150)

kdb.pl.plot_spatial(results["SpaGCN"], h5ad, legend=True)  # one method, with its labels named
```

### The domains on the tissue image

This draws the domains on the histology image. It needs scanpy: run it in `kdb_py`, or
`pip install scanpy` into the Python that has `kdomainbench`:

```python
import matplotlib.pyplot as plt
import scanpy as sc

adata = sc.read_h5ad(h5ad)
for name, domains in results.items():
    adata.obs[name] = domains["cluster"].reindex(adata.obs_names).astype("category")
sc.pl.spatial(adata, color=["SpaGCN", "DR.SC"], show=False)    # add a gene name to see a marker gene
plt.savefig("domains_on_image.png", dpi=150, bbox_inches="tight")
```

## 4. If you have an annotation

A manual annotation, for example exported from Loupe Browser as a CSV file with one row per
barcode, becomes the reference annotation in `obs["clusters"]`. An annotation of only some
regions works too: only the annotated spots are scored, and `n_spots_scored` says how many.
Leave the other spots empty, because a label such as `Unknown` counts as a domain.

```python
import anndata as ad
import pandas as pd

adata = ad.read_h5ad("my_sample.h5ad")
annotation = pd.read_csv("annotation.csv", index_col=0, dtype=str).iloc[:, 0]  # barcode, label
annotation.index.isin(adata.obs_names).mean()                       # 1.0: every barcode is a spot of the file
adata.obs["clusters"] = annotation.reindex(adata.obs_names)         # spots without a label stay empty
adata.write_h5ad("my_sample.h5ad")
```

The runs need not be repeated. `load_results` reads the annotation from the file and now scores
each run:

```python
summary = kdb.load_results("my_results/")
summary[["method", "k_estimated", "k_reference", "k_error", "ARI", "NMI"]]
kdb.k_accuracy(summary)
```

[Evaluate a run](../tutorials/evaluate.md) explains the scores. The twelve metrics of the
paper (`kdb.metrics`) need an annotation of every spot, also for the four spatial ones. With an annotation of only
some regions, use `kdb.evaluate` and leave out `kdb.metrics`. Labels from another tool are
scored and plotted the same way ([FAQ](../faq.md#can-i-score-labels-from-another-tool)).
