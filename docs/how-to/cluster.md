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
`kdomainbench check` also downloads the reader the R methods need, so run it once on a node
with internet ([Troubleshooting](troubleshooting.md#the-first-r-run-is-slow-or-fails-without-internet)).

??? note "From a clone of the repository"
    `KDB_ENVS_DIR=/project/envs bash envs/install_envs.sh` creates the environments and puts
    `kdomainbench` into `kdb_py`. Call it as `/project/envs/kdb_py/bin/kdomainbench` in the
    commands of this page. It finds `kdb_spatialde` next to `kdb_py`, without `KDB_ENVS_DIR`.

## 2. Submit one job per method

Called by its full path, `kdomainbench` needs no activated environment. Each run writes its
own folder, and the command exits with an error code when the method did not finish, so the
scheduler marks the job as failed.

```bash title="run_method.sh"
#!/bin/bash
#SBATCH --cpus-per-task=10
#SBATCH --mem=16G
#SBATCH --time=02:00:00
module load R                # only for the six R methods
export KDB_ENVS_DIR=/project/envs
export OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK NUMBA_NUM_THREADS=$SLURM_CPUS_PER_TASK
/project/kdb/bin/kdomainbench run -m "$1" -i data/D3_151509_5k.h5ad -o results/
```

```bash title="terminal"
for m in PRECAST SC.MEB BayesSpace BNPSpace DR.SC iSC.MEB \
         CellCharter DeepST SpaGCN SpatialDE2; do
  sbatch run_method.sh "$m"
done
```

iSC.MEB starts 10 workers and PRECAST 4 (`PRECAST_CORES`). CellCharter, DeepST and SpaGCN use
every core of the machine unless `OMP_NUM_THREADS` says how many, and SpaGCN also reads
`NUMBA_NUM_THREADS`, as in the script above. On a shared server without a scheduler, set both
yourself, for example `export OMP_NUM_THREADS=4 NUMBA_NUM_THREADS=4`.
A job that reaches its time limit is stopped together with the method, and its `run_info.json`
records `"success": false`.

## 3. Use a GPU

With `-d gpu`, the method uses the GPU your scheduler assigned through `CUDA_VISIBLE_DEVICES`.
`--gpu-id` overrides it. Only CellCharter, DeepST and SpatialDE2 use the GPU.

```bash title="run_gpu.sh"
#!/bin/bash
#SBATCH --gres=gpu:1
#SBATCH --mem=16G
#SBATCH --time=02:00:00
export KDB_ENVS_DIR=/project/envs
/project/kdb/bin/kdomainbench run -m CellCharter DeepST SpatialDE2 -i data/D3_151509_5k.h5ad -d gpu -o results/
```

## 4. Collect the results

When the jobs are done:

```bash title="terminal"
/project/kdb/bin/kdomainbench summarize results/ --csv summary.csv --plot k.png
```
