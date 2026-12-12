# Run on a cluster

This guide adapts [Installation](../installation.md) to a shared Linux cluster and runs each
method as its own batch job. The examples use Slurm.

## 1. Install where there is internet

Put the package and the environments in a project folder, which usually has more space than
your home folder:

```bash title="terminal"
module load R                                    # if R comes as a module
conda create -y -p /project/kdb python=3.12 pip  # a Python for the package
/project/kdb/bin/pip install kdomainbench
export KDB_ENVS_DIR=/project/envs                # where the two conda environments go
/project/kdb/bin/kdomainbench install
/project/kdb/bin/kdomainbench check
/project/kdb/bin/python -c "import kdomainbench as kdb; kdb.example_data()"   # data/D3_151509_5k.h5ad
```

`KDB_ENVS_DIR` must be set whenever `kdomainbench` runs, so the job scripts below set it too.
The same holds for `KDB_R_LIB`, if you gave the R packages a library of their own. Run the
last line in the folder you submit the jobs from: it downloads the example file to `data/` there.
For your own sections, build one `.h5ad` per section
([Your own data](own_data.md#1-make-the-input-file)) and put them in `data/` too.
`kdomainbench check` also downloads the reader the R methods need, so run it once on a node
with internet ([Troubleshooting](troubleshooting.md#the-first-r-run-is-slow-or-fails-without-internet)).

??? note "From a clone of the repository"
    `KDB_ENVS_DIR=/project/envs bash envs/install_envs.sh` creates the environments and puts
    `kdomainbench` into `kdb_py`. Call it as `/project/envs/kdb_py/bin/kdomainbench` in the
    commands of this page. It finds `kdb_spatialde` next to `kdb_py`, without `KDB_ENVS_DIR`.

## 2. Submit one job per method

Called by its full path, `kdomainbench` needs no activated environment. The script takes the
method and the input file. Each run writes its own folder, and the command exits with an error
code when the method did not finish, so the scheduler marks the job as failed.

```bash title="run_method.sh"
#!/bin/bash
#SBATCH --cpus-per-task=10
#SBATCH --mem=16G
#SBATCH --time=02:00:00
module load R                # only for the six R methods
export KDB_ENVS_DIR=/project/envs
export OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK NUMBA_NUM_THREADS=$SLURM_CPUS_PER_TASK
/project/kdb/bin/kdomainbench run --method "$1" --input "$2" --out results/
```

```bash title="terminal"
for file in data/*.h5ad; do
  for method in PRECAST SC.MEB BayesSpace BNPSpace DR.SC iSC.MEB \
                CellCharter DeepST SpaGCN SpatialDE2; do
    sbatch run_method.sh "$method" "$file"
  done
done
```

Each file is its own dataset, named after the file, and its runs go to
`results/<method>/<file name without .h5ad>_cpu/`. Give the sections different file names, or their runs
replace each other.

iSC.MEB starts 10 workers and PRECAST 4 (`PRECAST_CORES`). CellCharter, DeepST and SpaGCN use
every core of the machine unless `OMP_NUM_THREADS` says how many, and SpaGCN also reads
`NUMBA_NUM_THREADS`, as in the script above. On a shared server without a scheduler, set both
yourself, for example `export OMP_NUM_THREADS=4 NUMBA_NUM_THREADS=4`.
A job that reaches its time limit is stopped together with the method, and its `run_info.json`
records `"success": false`. `kdomainbench summarize results/` lists the failed run folders.
Submit only that method and file again, for example
`sbatch run_method.sh BayesSpace data/s03.h5ad`. The new run replaces the failed one and the
other runs stay.

## 3. Use a GPU

With `--device gpu`, the method uses the GPU your scheduler assigned through
`CUDA_VISIBLE_DEVICES`. `--gpu-id` overrides it. Only CellCharter, DeepST and SpatialDE2 use the
GPU. The GPU runs go to their own folder, `results_gpu/`, so that the summary of `results/`
holds the CPU runs only. Run them in addition to the CPU jobs, or drop the three methods from
the loop above:

```bash title="run_gpu.sh"
#!/bin/bash
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=10
#SBATCH --mem=16G
#SBATCH --time=02:00:00
export KDB_ENVS_DIR=/project/envs
export OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK NUMBA_NUM_THREADS=$SLURM_CPUS_PER_TASK
/project/kdb/bin/kdomainbench run --method CellCharter DeepST SpatialDE2 --input "$1" --device gpu --out results_gpu/
```

```bash title="terminal"
for file in data/*.h5ad; do sbatch run_gpu.sh "$file"; done
```

## 4. Collect the results

When the jobs are done:

```bash title="terminal"
/project/kdb/bin/kdomainbench summarize results/ --csv summary.csv
```

`summary.csv` has one row per run, and its `dataset` column names the section. The k of every
method for every section, as one table, in Python:

```python
import kdomainbench as kdb

summary = kdb.load_results("results/")
summary.pivot(index="dataset", columns="method", values="k_estimated")
```

The table expects one run per method and section, so keep runs with another `kmax` in another
folder. `kdb.load_results("results_gpu/")` reads the GPU runs the same way. With several
sections, plot one at a time, for example
`kdb.pl.plot_k_estimates(summary[summary["dataset"] == "s01"])`.
