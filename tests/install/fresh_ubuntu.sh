#!/bin/bash
# What a new user does on a fresh Ubuntu, step by step as on the Installation page.
# Every step runs, also after a failure, so that one pass shows every problem.
# Usage: fresh_ubuntu.sh /path/to/checkout   (run as root in an ubuntu:24.04 container)
export DEBIAN_FRONTEND=noninteractive
checkout=$1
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

echo; echo "===== SUMMARY ====="
if [ ${#failed[@]} -eq 0 ]; then echo "every step passed"; exit 0; fi
printf 'FAILED: %s\n' "${failed[@]}"; exit 1
