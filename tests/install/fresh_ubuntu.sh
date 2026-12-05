#!/bin/bash
# What a new user does on a fresh Ubuntu, step by step as on the Installation page.
# Every step runs, also after a failure, so that one pass shows every problem.
# Usage: fresh_ubuntu.sh /path/to/checkout [METHOD ...]   (run as root in an ubuntu:24.04 container)
# Without a method the benchmark runs all ten, which takes longer than one job of GitHub Actions lasts on CPU.
export DEBIAN_FRONTEND=noninteractive
checkout=$1
shift
methods=${*:-all}
failed=()
step() { echo; echo "===== STEP: $1 ====="; local name=$1; shift; "$@"; local rc=$?; echo "===== EXIT $rc: $name ====="; [ $rc -eq 0 ] || failed+=("$name"); }

step "compiler, cmake, git" bash -c 'apt-get update -qq && apt-get install -y -qq build-essential cmake git curl ca-certificates gnupg > /dev/null'
step "system libraries of the Installation page" bash -c "apt-get install -y -qq $(tr '\n' ' ' < "$checkout/tests/install/system_libraries_apt.txt") > /dev/null"
step "R from CRAN" bash -c '
  curl -fsSL https://cloud.r-project.org/bin/linux/ubuntu/marutter_pubkey.asc -o /etc/apt/trusted.gpg.d/cran_ubuntu_key.asc &&
  echo "deb https://cloud.r-project.org/bin/linux/ubuntu noble-cran40/" > /etc/apt/sources.list.d/cran.list &&
  apt-get update -qq && apt-get install -y -qq r-base r-base-dev > /dev/null && R --version | head -1'
step "Miniforge" bash -c 'curl -fsSL -o /tmp/miniforge.sh https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-x86_64.sh && bash /tmp/miniforge.sh -b -p /opt/miniforge3 > /dev/null'
export PATH=/opt/miniforge3/bin:$PATH
step "pip install kdomainbench" bash -c "conda create -y -q -n work python=3.12 > /dev/null && /opt/miniforge3/envs/work/bin/pip install -q '$checkout'"
export PATH=/opt/miniforge3/envs/work/bin:$PATH
step "kdomainbench install py spatialde" kdomainbench install py spatialde
step "kdomainbench install r" kdomainbench install r
step "kdomainbench install metrics" kdomainbench install metrics
step "kdomainbench check" kdomainbench check
step "kdomainbench check --metrics" kdomainbench check --metrics

# Benchmark, "From the shell": the methods on the example sample, the metrics, the table and the figures
mkdir -p /tmp/bench_test && cd /tmp/bench_test
step "example data" python -c "import kdomainbench as kdb; kdb.example_data()"
step "kdomainbench run -m $methods" timeout 240m kdomainbench run -m $methods -i data/D3_151509_5k.h5ad -o bench/
step "kdomainbench metrics" timeout 30m kdomainbench metrics bench/
step "kdomainbench summarize" kdomainbench summarize bench/ --csv summary.csv --plot k.png
step "figures" python -c "
import kdomainbench as kdb
summary = kdb.load_results('bench/')
ok = summary[summary['success']]
kdb.pl.plot_spatial_grid(dict(zip(ok['method'], ok['out_dir'])), 'data/D3_151509_5k.h5ad').savefig('maps.png', dpi=100)
kdb.pl.plot_metrics(summary).figure.savefig('metrics.png', dpi=100)
print(summary[['method', 'k_estimated', 'ARI']].to_string())"

echo; echo "===== SUMMARY ====="
if [ ${#failed[@]} -eq 0 ]; then echo "every step passed"; exit 0; fi
printf 'FAILED: %s\n' "${failed[@]}"; exit 1
