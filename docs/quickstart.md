# Quickstart

Five steps take you from finding a method to a figure of its domains. Only step 3 runs a
method. It needs Linux and the environments from [Installation](installation.md). The example
is sample 151509 ([Example data](installation.md#example-data)). [Key terms](#key-terms) at the
end of this page explains the words used on this site.

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/PYangLab/domainNumber/blob/main/notebooks/kdomainbench_colab.ipynb) The Colab tutorial runs steps 2 to 5 in Google Colab for three methods, with
nothing to install on your computer, and adds metrics of the paper and their figure
([Compare methods in Google Colab](tutorials/colab.ipynb)).

Run the code in Python or in Jupyter ([FAQ](faq.md#can-i-use-jupyter)), in the Python that has
`kdomainbench`.

```python
import kdomainbench as kdb

# 1. the methods, and which can use a GPU
kdb.list_methods()                  # ['PRECAST', 'SC.MEB', ..., 'SpaGCN', 'SpatialDE2']
kdb.list_methods(gpu_only=True)     # ['CellCharter', 'DeepST', 'SpatialDE2']

# 2. the example data: DLPFC sample 151509, reference k = 7
h5ad = kdb.example_data()           # path of the .h5ad file data/D3_151509_5k.h5ad, downloaded once

# 3. run a method
clusters = kdb.run("SpaGCN", h5ad)  # a table: one domain label per spot, in column "cluster"
clusters["cluster"].nunique()       # 4, the estimated k

# 4. score it against the reference annotation
kdb.evaluate(clusters, h5ad)
# {'k_estimated': 4, 'k_reference': 7, 'k_error': -3,
#  'ARI': 0.4487, 'NMI': 0.5694, 'n_spots_scored': 4786}

# 5. plot its domains and save the figure
ax = kdb.pl.plot_spatial(clusters, h5ad, title="SpaGCN")
ax.figure.savefig("spagcn.png", dpi=150, bbox_inches="tight")
```

With finished runs from another machine, replace step 3 by
`clusters = kdb.read_clusters("kdb_results/SpaGCN/D3_151509_5k_cpu")`. Steps 4 and 5 then run on
any system.

Each step has its own page:

* Step 1: [Discover methods](tutorials/discover.md), the method table and how each method picks k.
* Step 3: [Run a method](tutorials/run.md), the arguments, the run folder, the input file and
  the GPU.
* Step 4: [Evaluate a run](tutorials/evaluate.md), what each score measures and how to compare
  many runs.
* Step 5: [Figures](reference/plot.md), every plot and its options.

## Command line

Steps 1 to 4 from the shell:

```bash title="terminal"
kdomainbench methods                                     # the method table
python -c "import kdomainbench as kdb; kdb.example_data()"   # the example file, to data/
kdomainbench run --method SpaGCN --input data/D3_151509_5k.h5ad   # writes kdb_results/SpaGCN/D3_151509_5k_cpu/
kdomainbench summarize --csv summary.csv --plot k.png    # scores every run, saves the table and the k figure
```

## Next steps

* [Benchmark the ten methods](tutorials/benchmark.md): every method on sample 151509,
  with the table and the figures.
* [Your own data](how-to/own_data.md): from a Space Ranger folder to domains on the tissue.
* [API reference](api.md): every function and its parameters.

## Key terms

`.h5ad` file
:   The file format of AnnData, which scanpy uses: the counts of one sample, with `obs` (one
    row per spot), `var` (one row per gene) and `obsm["spatial"]` (the spot coordinates).

spot
:   One Visium capture spot: a row of the `.h5ad` file.

spatial domain
:   A group of spots with similar expression that also lie together, such as a cortical layer.

k
:   The number of spatial domains. The *estimated k* is the number of distinct labels a
    method returns.

reference annotation
:   The manual domain label of each spot, in `obs["clusters"]`. Its number of domains is
    the *reference domain number*, or reference k.

k error
:   Estimated k minus reference k. Negative means fewer domains than the annotation.

ARI, NMI
:   Two scores of how well a method's domains agree with the annotated ones. 1 is full
    agreement.

`kmax`
:   The largest k a method may consider, 30 by default. Most methods try k = 2 … `kmax`
    and pick one. DeepST and SpaGCN ignore it, and BNPSpace only starts from it
    ([How each method picks k](tutorials/discover.md#how-each-method-picks-k)).

device
:   `"cpu"` or `"gpu"`. Only CellCharter, DeepST and SpatialDE2 can use a GPU.

conda environment
:   A folder with its own Python and packages. kDomainBench uses two, `kdb_py` and
    `kdb_spatialde` ([Installation](installation.md#step-2-create-the-environments)).

run folder
:   The folder one run writes: `cluster_results.csv`, `run.log`, `packages.txt` and
    `run_info.json` ([The run folder](tutorials/run.md#the-run-folder)).

summary table
:   One row per run, from `kdb.load_results`, with the method, the estimated k and the scores.
