"""Fast tests that need no method environment."""
import argparse
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import types
import warnings
from pathlib import Path

import anndata
import matplotlib
import numpy as np
import pandas as pd
import pytest
from matplotlib.colors import to_rgba
from matplotlib.container import BarContainer

import kdomainbench as kdb
from kdomainbench import cli, config, example, runner
from kdomainbench.registry import get_method

matplotlib.use("Agg")                   # figures are drawn into memory, never shown

# The method scripts are the paper's, with only the changes listed in docs/overview.md,
# "Method scripts". A change to a script needs an entry there and its new checksum here.
METHOD_SCRIPTS = {
    "bayesspace.R": "4cfe6928586f57f239d919e9e3ce9e3453ceeac4192ee0e59c8f9fa13095ba38",
    "bnpspace.R": "79c33760d817ed9c3a8d1542e4aaaac28a060bf0834414fa0675484065a54fab",
    "bnpspace_R/fix_clusters_model.cpp": "048470645b5bea4b283f0c805cedf58a600bdb930f86927ec53be91e7432ec99",
    "bnpspace_R/main.R": "51cb6d35aaa04799745ee9928a103da95c375f507311c0bc9abd7d1391984bd0",
    "bnpspace_R/model.cpp": "d555d092214a7d22e3490b67c52b84e886956af0976c3af403b3d09ff84e229f",
    "bnpspace_R/utils.R": "684fe64045d31a2dbd97270a3a216d68d803c4b822085fa37db28f1a60889790",
    "drsc.R": "8225ddfec0d85d7562b6acdbdde4383ff4a03fbcf824699cda2c1842148bda0f",
    "iscmeb.R": "e754646687087f8596ff730b2ca655b0329665ca19819a64dc7ad80f96978533",
    "precast.R": "669a61e40b21af7ffb1e6d7988aaf5f55559875f70a05b87bc13f031c8f69b83",
    "run_cellcharter.py": "95d1b99f3736d7051700105a8256012d9bb58dc5efde531117f679bbe7e29d33",
    "run_deepst.py": "0eb068b60e688adb2e0b65ab86c643c30ff87d83702532e82004708968e638c4",
    "run_spagcn.py": "ec35294078616d83b7fdfa2834d37458b90801a0f58a7fb4afa29f4fc23607d8",
    "run_spatialde.py": "db24b5c789ebc7203d34738fbc50fbff0d3f19eb4270626b18ec0f9c74bc8151",
    "scmeb.R": "bcb9d891b8811ceef2db723528da66dfb572952fef733a9242a8933e11f02035",
}


def _sample(path, n=6):
    """A small annotated .h5ad file with spot coordinates, and its AnnData object."""
    adata = anndata.AnnData(np.ones((n, 2), dtype="float32"))
    adata.obs_names = [f"s{i}" for i in range(n)]
    adata.obs["clusters"] = ["x"] * (n // 2) + ["y"] * (n - n // 2)
    adata.obsm["spatial"] = np.arange(2 * n, dtype=float).reshape(n, 2)
    adata.write_h5ad(path)
    return adata


def _finished_run(root, h5ad, method="DR.SC", labels=("0", "0", "0", "1", "1", "1"), success=True):
    run = root / method / f"{h5ad.stem}_cpu"
    run.mkdir(parents=True)
    (run / "cluster_results.csv").write_text("spot_id,cluster\n" + "".join(f"s{i},{v}\n" for i, v in enumerate(labels)))
    (run / "run_info.json").write_text(json.dumps(dict(method=method, dataset=h5ad.stem, h5ad=str(h5ad),
                                                       device_requested="cpu", device_used="cpu", success=success,
                                                       wall_time_s=1.0, peak_rss_mb=1.0, k_estimated=2)))
    return run


def test_method_scripts_are_pinned():
    scripts = {str(f.relative_to(runner.METHODS_DIR)) for f in runner.METHODS_DIR.rglob("*")
               if f.suffix in (".R", ".py", ".cpp")}
    assert scripts == set(METHOD_SCRIPTS)
    for name, sha in METHOD_SCRIPTS.items():
        assert hashlib.sha256((runner.METHODS_DIR / name).read_bytes()).hexdigest() == sha, name


def test_every_setting_a_method_script_reads_is_recorded():
    names = set()
    for f in runner.METHODS_DIR.rglob("*"):
        if f.suffix in (".R", ".py"):
            names.update(re.findall(r"""(?:Sys\.getenv\(|os\.environ(?:\.get\(|\[))["']([A-Z_]+)""", f.read_text()))
    assert names and names <= set(runner.RECORDED_ENV)


def test_registry():
    assert len(kdb.list_methods()) == 10
    assert kdb.list_methods(gpu_only=True) == ["CellCharter", "DeepST", "SpatialDE2"]
    with pytest.raises(ValueError):
        get_method("nope")


def test_tab_completion_shows_the_public_names():
    assert sorted(dir(kdb)) == sorted([*kdb.__all__, "__version__"])
    assert sorted(dir(kdb.pl)) == sorted(kdb.pl.__all__)


def test_an_interpreter_named_by_a_relative_path_is_made_absolute(tmp_path, monkeypatch):
    """The method starts in its run folder, where a relative path would point nowhere."""
    python = tmp_path / "envs" / "python"
    python.parent.mkdir()
    python.write_text("#!/bin/sh\n")
    python.chmod(0o755)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("KDB_PY_PYTHON", "envs/python")
    monkeypatch.setenv("KDB_R_LIB", "rlib")
    assert config.interpreter("py") == os.path.join(os.getcwd(), "envs/python")
    assert config.r_lib() == os.path.join(os.getcwd(), "rlib")
    monkeypatch.setenv("KDB_PY_PYTHON", sys.executable)             # an absolute path stays as it is written
    assert config.interpreter("py") == sys.executable


def test_a_missing_environment_names_the_command_and_the_page(monkeypatch):
    monkeypatch.delenv("KDB_PY_PYTHON", raising=False)
    monkeypatch.setattr(config, "_env_dirs", lambda: [])
    with pytest.raises(FileNotFoundError, match="'kdomainbench install py', or set KDB_ENVS_DIR to the folder that "
                                                "holds it .*domainNumber/installation.html"):
        config.interpreter("py")


def test_device_env(monkeypatch):
    monkeypatch.delenv("CUDA_VISIBLE_DEVICES", raising=False)
    assert runner.build_env("Python", "cpu", None)["CUDA_VISIBLE_DEVICES"] == ""
    env = runner.build_env("Python", "gpu", None)                 # nothing assigned: GPU 0
    assert env["CUDA_VISIBLE_DEVICES"] == "0" and env["CUDA_DEVICE_ORDER"] == "PCI_BUS_ID"
    assert runner.build_env("Python", "gpu", 2)["CUDA_VISIBLE_DEVICES"] == "2"


def test_gpu_assigned_by_a_scheduler_is_kept(monkeypatch):
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "3")
    assert runner.build_env("Python", "gpu", None)["CUDA_VISIBLE_DEVICES"] == "3"
    assert runner.build_env("Python", "gpu", 1)["CUDA_VISIBLE_DEVICES"] == "1"    # an explicit choice wins
    assert runner.build_env("Python", "cpu", None)["CUDA_VISIBLE_DEVICES"] == ""


def test_environment_next_to_the_running_one_is_found(tmp_path, monkeypatch):
    for name in ("kdb_py", "kdb_spatialde"):
        (tmp_path / name / "bin").mkdir(parents=True)
        (tmp_path / name / "bin" / "python").touch()
    monkeypatch.setattr(config.sys, "prefix", str(tmp_path / "kdb_py"))
    for var in ("KDB_SPATIALDE_PYTHON", "CONDA_EXE", "MAMBA_EXE", "CONDA_PREFIX"):
        monkeypatch.delenv(var, raising=False)
    assert config.interpreter("spatialde") == str(tmp_path / "kdb_spatialde" / "bin" / "python")


def test_rscript_is_found_on_path_and_its_packages_are_listed(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "_overrides", {})
    for var in ("KDB_RSCRIPT", "KDB_METRICS_RSCRIPT"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(FileNotFoundError, match="module load R"):
        config.interpreter("metrics")                   # the metrics use the methods' R unless told otherwise
    (tmp_path / "Rscript").write_text("#!/bin/sh\necho 'Package,Version'\n")
    (tmp_path / "Rscript").chmod(0o755)
    assert config.interpreter("metrics") == config.interpreter("r") == str(tmp_path / "Rscript")
    runner._write_packages(str(tmp_path / "Rscript"), "R", tmp_path, {"PATH": str(tmp_path)})
    assert (tmp_path / "packages.txt").read_text() == "Package,Version\n"


def test_set_env_and_the_isolated_r_library(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "_overrides", {})
    for var in ("KDB_PY_PYTHON", "KDB_R_LIB"):
        monkeypatch.delenv(var, raising=False)
    kdb.set_env("py", sys.executable, r_lib=tmp_path)
    assert config.interpreter("py") == sys.executable
    env = config.child_env("R")
    assert env["R_LIBS"] == str(tmp_path) and env["R_LIBS_USER"] == env["R_LIBS_SITE"] == "/nonexistent"
    assert "R_LIBS" not in config.child_env("Python")
    monkeypatch.setenv("KDB_PY_PYTHON", str(tmp_path / "no" / "python"))     # the variable wins
    with pytest.raises(FileNotFoundError, match="KDB_PY_PYTHON"):
        config.interpreter("py")
    with pytest.raises(ValueError, match="must be one of"):
        kdb.set_env("julia", sys.executable)


class _Stop(Exception):
    """Raised in place of starting the method."""


def _capture_launch(monkeypatch):
    """Record the command and environment a run starts its method with, and stop there."""
    seen = {}

    def fake_popen(cmd, env, **kw):
        seen.update(cmd=cmd, env=env)
        raise _Stop

    monkeypatch.setattr(runner.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(runner, "_write_packages", lambda *a: None)
    monkeypatch.setattr(runner.config, "interpreter", lambda key: "python")
    return seen


def test_cpu_only_method_warns_on_gpu(tmp_path, monkeypatch):
    """A CPU-only method asked for the GPU warns and is launched with no GPU visible."""
    seen = _capture_launch(monkeypatch)
    h5ad = tmp_path / "x.h5ad"
    h5ad.touch()
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        with pytest.raises(_Stop):
            kdb.run("PRECAST", h5ad, device="gpu", out_root=tmp_path / "o", verbose=False)
    assert any("no GPU implementation" in str(x.message) for x in w)
    assert seen["env"]["CUDA_VISIBLE_DEVICES"] == ""
    assert "--device" not in seen["cmd"]
    assert seen["cmd"][:2] == ["bash", "-c"] and seen["cmd"][3:5] == ["bash", "python"]     # PRECAST needs the big stack
    # the run that never finished is on record as a failed run
    assert json.loads((tmp_path / "o" / "PRECAST" / "x_gpu" / "run_info.json").read_text())["success"] is False


def _fake_method(tmp_path, monkeypatch, body):
    """Make SpaGCN a small Python script run by this interpreter."""
    scripts = tmp_path / "methods"
    scripts.mkdir()
    (scripts / "run_spagcn.py").write_text(body)
    monkeypatch.setattr(runner, "METHODS_DIR", scripts)
    monkeypatch.setattr(runner.config, "interpreter", lambda key: sys.executable)
    h5ad = tmp_path / "x.h5ad"
    h5ad.touch()
    return h5ad


WRITE = "import sys\nopen(sys.argv[sys.argv.index('--save_path') + 1], 'w').write({!r})\n"


def test_run_reads_the_labels_and_records_the_run(tmp_path, monkeypatch):
    h5ad = _fake_method(tmp_path, monkeypatch, WRITE.format("spot_id,cluster\na,0\nb,1\nc,NA\n"))
    monkeypatch.setenv("OMP_NUM_THREADS", "4")
    clusters = kdb.run("SpaGCN", h5ad, out_root=tmp_path / "o", verbose=False)
    assert clusters["cluster"].tolist() == ["0", "1"]       # the spot without a label is no domain
    summary = kdb.load_results(tmp_path, score=False)
    assert summary.loc[0, "k_estimated"] == 2 and summary.loc[0, "n_spots"] == 2
    assert summary.loc[0, "peak_rss_mb"] < 1e5          # MB: not the bytes (macOS) or KB (Linux) of ru_maxrss
    with pytest.warns(UserWarning, match="no successful run could be scored"):
        assert kdb.k_accuracy(summary).empty      # no reference annotation: nothing to rank, no error
    with pytest.warns(UserWarning, match="no successful run could be scored$"):      # a table made by hand
        assert kdb.k_accuracy(summary.drop(columns="score_error")).empty
    info = json.loads((tmp_path / "o" / "SpaGCN" / "x_cpu" / "run_info.json").read_text())
    assert info["kdomainbench"] == kdb.__version__ and info["env"]["KDB_METHODS_DIR"] == str(runner.METHODS_DIR)
    assert info["env"]["OMP_NUM_THREADS"] == "4"            # the thread cap of the PyTorch methods is on record
    assert "pandas==" in (tmp_path / "o" / "SpaGCN" / "x_cpu" / "packages.txt").read_text()


@pytest.mark.parametrize("output", ["", "spot_id,cluster\n", "spot_id,label\na,0\n"])
def test_a_run_without_labels_fails_and_stays_on_record(tmp_path, monkeypatch, output):
    """Labels left by an earlier run are not read back, and the failed run shows in the table."""
    body = WRITE.format(output) if output else "pass\n"
    h5ad = _fake_method(tmp_path, monkeypatch, body)
    out = tmp_path / "o" / "SpaGCN" / "x_cpu"
    out.mkdir(parents=True)
    (out / "cluster_results.csv").write_text("spot_id,cluster\na,0\nb,1\n")
    (out / "metric.csv").write_text("metric,value\nARI,0.9\n")
    with pytest.raises(kdb.MethodFailed) as failed:
        kdb.run("SpaGCN", h5ad, out_root=tmp_path / "o", verbose=False)
    assert failed.value.log == out.resolve() / "run.log"         # what run_all's warning names
    summary = kdb.load_results(tmp_path)
    assert len(summary) == 1 and not summary.loc[0, "success"]
    assert not (out / "metric.csv").exists()          # nor the metrics of the earlier labels


def test_a_run_that_cannot_start_leaves_an_earlier_run_alone(tmp_path, monkeypatch):
    monkeypatch.setenv("KDB_PY_PYTHON", str(tmp_path / "no" / "python"))
    h5ad = tmp_path / "x.h5ad"
    h5ad.touch()
    out = tmp_path / "o" / "SpaGCN" / "x_cpu"
    out.mkdir(parents=True)
    (out / "cluster_results.csv").write_text("spot_id,cluster\na,0\n")
    with pytest.raises(FileNotFoundError):
        kdb.run("SpaGCN", h5ad, out_root=tmp_path / "o", verbose=False)
    assert (out / "cluster_results.csv").exists()
    with pytest.raises(FileNotFoundError):
        kdb.run("SpaGCN", h5ad, out_root=tmp_path / "new", verbose=False)
    assert not (tmp_path / "new").exists()


def test_the_settings_are_checked_before_anything_runs(tmp_path):
    """By kdb.run, and by kdb.run_all, which the command line uses."""
    h5 = tmp_path / "filtered_feature_bc_matrix.h5"
    h5.touch()
    for start in (lambda path, **kw: kdb.run("SpaGCN", path, **kw),
                  lambda path, **kw: kdb.run_all(path, methods=["SpaGCN"], **kw)):
        with pytest.raises(FileNotFoundError, match="is a folder.*Space Ranger"):
            start(tmp_path)
        with pytest.raises(ValueError, match="not an .h5ad file.*Space Ranger"):
            start(h5)
        with pytest.raises(FileNotFoundError, match="input file not found"):
            start(tmp_path / "typo.h5ad")
        with pytest.raises(ValueError, match="device must be"):
            start(tmp_path, device="tpu")
    assert not (tmp_path / "kdb_results").exists()


def test_kmax_is_checked_before_anything_runs(tmp_path):
    h5ad = tmp_path / "x.h5ad"
    h5ad.touch()
    for method, kmax in (("DR.SC", 1), ("SpaGCN", 0)):      # also for a method that does not use kmax
        with pytest.raises(ValueError, match="at least 2"):
            kdb.run(method, h5ad, kmax=kmax)
    for kmax in (31, "31"):                     # from the command line or a config file it may be text
        with pytest.raises(ValueError, match="BNPSpace accepts kmax up to 30"):
            kdb.run_all(h5ad, kmax=kmax, out_root=tmp_path / "r")
    assert not (tmp_path / "r").exists()


def _start_a_long_run(tmp_path, **popen):
    """kdb.run in its own Python process, with a method that sleeps for a minute."""
    scripts = tmp_path / "methods"
    scripts.mkdir()
    (scripts / "run_spagcn.py").write_text("import os, time\nprint(os.getpid(), flush=True)\ntime.sleep(60)\n")
    (tmp_path / "x.h5ad").touch()
    driver = ("import sys, kdomainbench as kdb\nfrom kdomainbench import runner\nfrom pathlib import Path\n"
              f"runner.METHODS_DIR = Path({str(scripts)!r})\nrunner.config.interpreter = lambda key: sys.executable\n"
              f"kdb.run('SpaGCN', {str(tmp_path / 'x.h5ad')!r}, out_root={str(tmp_path / 'o')!r})\n")
    return subprocess.Popen([sys.executable, "-c", driver], stdout=subprocess.PIPE, text=True, **popen)


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGHUP])
def test_a_terminated_run_stops_the_method_and_stays_on_record(tmp_path, sig):
    """scancel, a time limit or a closed terminal must not leave the method running or unrecorded."""
    with _start_a_long_run(tmp_path) as p:
        for line in p.stdout:                   # the method prints its pid once it is running
            if line.strip().isdigit():
                method_pid = int(line)
                break
        p.send_signal(sig)
        assert p.wait(timeout=20) == 128 + sig
    time.sleep(0.5)
    with pytest.raises(ProcessLookupError):
        os.kill(method_pid, 0)
    assert json.loads((tmp_path / "o" / "SpaGCN" / "x_cpu" / "run_info.json").read_text())["success"] is False


def test_a_run_under_nohup_survives_a_hangup(tmp_path):
    """SIGHUP is ignored under nohup, and a run must not undo that."""
    with _start_a_long_run(tmp_path, preexec_fn=lambda: signal.signal(signal.SIGHUP, signal.SIG_IGN)) as p:
        for line in p.stdout:
            if line.strip().isdigit():
                break
        p.send_signal(signal.SIGHUP)
        time.sleep(1)
        assert p.poll() is None                 # still running
        p.send_signal(signal.SIGTERM)
        assert p.wait(timeout=20) == 128 + signal.SIGTERM


def test_run_all_goes_on_when_an_environment_is_missing(tmp_path, monkeypatch):
    labels = pd.DataFrame({"cluster": ["0"]}, index=pd.Index(["a"], name="spot_id"))
    calls = []

    def fake_run(name, h5ad, **kw):
        calls.append(name)
        if name == "SpaGCN":
            raise FileNotFoundError("conda env 'kdb_py' not found")
        return labels

    monkeypatch.setattr(runner, "run", fake_run)
    h5ad = tmp_path / "x.h5ad"
    h5ad.touch()
    with pytest.warns(UserWarning, match="1 of 3 methods did not finish:\n  SpaGCN not run"):
        assert list(kdb.run_all(h5ad, methods=["DR.SC", "SpaGCN", "SC.MEB"])) == ["DR.SC", "SC.MEB"]
    assert list(kdb.run_all(h5ad, methods="drsc")) == ["DR.SC"]          # one name, any spelling
    calls.clear()
    assert kdb.run_all(h5ad, methods=[]) == {} and calls == []          # nothing asked, nothing run


def test_run_all_goes_on_when_a_method_fails(tmp_path, monkeypatch, capsys):
    def fake_run(name, h5ad, **kw):
        if name == "DR.SC":
            raise kdb.MethodFailed("DR.SC failed (exit 1)\nthe last line of the log", log=log)
        return pd.DataFrame({"cluster": ["0"]}, index=pd.Index(["a"], name="spot_id"))

    monkeypatch.setattr(runner, "run", fake_run)
    (tmp_path / "x.h5ad").touch()
    log = tmp_path.resolve() / "o" / "DR.SC" / "x_cpu" / "run.log"
    with pytest.warns(UserWarning, match=f"1 of 2 methods did not finish:\n  DR.SC failed, see {re.escape(str(log))}"):
        assert list(kdb.run_all(tmp_path / "x.h5ad", methods=["DR.SC", "SC.MEB"], out_root=tmp_path / "o")) == ["SC.MEB"]
    for verbose, printed in ((True, False), (False, True)):     # the log's last lines, unless they were just shown
        capsys.readouterr()
        with pytest.warns(UserWarning):
            kdb.run_all(tmp_path / "x.h5ad", methods=["DR.SC"], out_root=tmp_path / "o", verbose=verbose)
        assert ("the last line of the log" in capsys.readouterr().out) is printed


def test_cli_run_uses_one_folder_layout_and_reports_failures(tmp_path, monkeypatch):
    calls = []

    def fake_run_all(h5ad, methods=None, out_root=None, **kw):
        calls.append((methods, out_root))
        return {"DR.SC": None}

    monkeypatch.setattr(runner, "run_all", fake_run_all)
    cli.main(["run", "-m", "drsc", "-i", "x.h5ad", "-o", str(tmp_path)])
    assert calls[-1] == (["DR.SC"], str(tmp_path))
    cli.main(["run", "-m", "DR.SC", "drsc", "-i", "x.h5ad"])    # named twice: run once, and counted once
    assert calls[-1][0] == ["DR.SC"]
    with pytest.raises(SystemExit) as stop:                     # SC.MEB did not finish
        cli.main(["run", "-m", "DR.SC", "SC.MEB", "-i", "x.h5ad"])
    assert calls[-1] == (["DR.SC", "SC.MEB"], "kdb_results") and stop.value.code not in (0, None)
    with pytest.raises(SystemExit):                             # all, in any case: nine of ten did not finish
        cli.main(["run", "-m", "ALL", "-i", "x.h5ad"])
    assert calls[-1][0] is None
    with pytest.raises(SystemExit, match="unknown method 'Nope'"):          # the name as it was typed
        cli.main(["run", "-m", "Nope", "-i", "x.h5ad"])


@pytest.mark.parametrize("flags", [[], ["--gpu"]])
def test_check_reports_every_environment(tmp_path, monkeypatch, capsys, flags):
    """check answers for all three environments, with and without --gpu, and fails when one does."""
    rscript = tmp_path / "Rscript"
    rscript.write_text("#!/bin/sh\necho 'reads .h5ad files: 3 spots'\n")
    rscript.chmod(0o755)
    monkeypatch.setattr(config, "interpreter", lambda key: str(rscript) if key == "r" else sys.executable)
    with pytest.raises(SystemExit) as stop:
        cli.main(["check", *flags])
    out = capsys.readouterr().out
    assert all(f"[{key}]" in out for key in ("py", "spatialde", "r")) and "reads .h5ad files" in out
    assert stop.value.code == 1                 # this Python has no torch: the check must say so


def _install_calls(monkeypatch, tmp_path, tools=("mamba", "conda"), existing=()):
    """What ``kdomainbench install`` would run: every (command, environment), with no conda environment there
    but those of ``existing`` and with these tools on PATH."""
    calls = []
    monkeypatch.setattr(sys, "platform", "linux")           # the environments are created on Linux only
    monkeypatch.setattr(subprocess, "run", lambda command, env, stdin=None: calls.append((command, env, stdin)) or types.SimpleNamespace(returncode=0))

    def interpreter(key):
        if key in config.DEFAULT_ENV_NAMES and key not in existing:
            raise FileNotFoundError(key)
        return f"interpreter-of-{key}"

    monkeypatch.setattr(config, "interpreter", interpreter)
    which = shutil.which                                    # a full path, as KDB_METRICS_RSCRIPT gives, stays real
    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}" if name in tools else os.path.isabs(name) and which(name))
    for variable in ("CONDA", "KDB_ENVS_DIR", "KDB_R_LIB", "KDB_METRICS_RSCRIPT", "PYTHONNOUSERSITE"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    return calls


def test_install_runs_conda_and_rscript_on_the_files_of_the_package(tmp_path, monkeypatch, capsys):
    calls = _install_calls(monkeypatch, tmp_path)
    yml, script = str(config.ENV_FILES / "kdb_py.yml"), str(config.ENV_FILES / "install_r_packages.R")
    assert Path(yml).is_file() and Path(script).is_file() and (config.ENV_FILES / "kdb_spatialde.yml").is_file()

    cli.main(["install"])                                   # by default the three parts the methods need
    assert [command for command, *_ in calls] == [
        ["/bin/mamba", "env", "create", "-n", "kdb_py", "-f", yml],
        ["/bin/mamba", "env", "create", "-n", "kdb_spatialde", "-f", yml.replace("kdb_py", "kdb_spatialde")],
        ["interpreter-of-r", script]]
    # pip, inside conda, must not take the packages of ~/.local or PYTHONPATH for installed ones,
    # and no step may wait for an answer
    assert all(env["PYTHONNOUSERSITE"] == "1" and "PYTHONPATH" not in env
               and env["CONDA_ALWAYS_YES"] == "true" for _, env, _ in calls[:2])
    assert all(stdin is subprocess.DEVNULL for *_, stdin in calls)

    del calls[:]
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("KDB_ENVS_DIR", "my envs")           # a relative folder, with a space
    monkeypatch.setenv("KDB_R_LIB", str(tmp_path / "rlib"))
    cli.main(["install", "py", "py", "r", "metrics"])       # a part named twice is installed once
    folder = os.path.join(os.getcwd(), "my envs")
    assert [command for command, *_ in calls] == [
        ["/bin/mamba", "env", "create", "-p", os.path.join(folder, "kdb_py"), "-f", yml],
        ["interpreter-of-r", script, str(tmp_path / "rlib")],
        ["interpreter-of-metrics", script, "--metrics", str(tmp_path / "rlib")]]
    assert calls[1][1]["R_LIBS"] == str(tmp_path / "rlib") and calls[1][1]["R_LIBS_USER"] == "/nonexistent"
    printed = capsys.readouterr().out
    assert f"-p '{folder}/kdb_py'" in printed and f"keep KDB_ENVS_DIR={folder} set" in printed

    del calls[:]
    monkeypatch.setenv("KDB_METRICS_RSCRIPT", sys.executable)       # an R of its own for the metrics:
    cli.main(["install", "metrics"])                                # as when they run, it does not get KDB_R_LIB
    assert calls[0][0] == ["interpreter-of-metrics", script, "--metrics"] and "R_LIBS" not in calls[0][1]

    with pytest.raises(SystemExit, match="not conda_env"):
        cli.main(["install", "conda_env"])
    monkeypatch.setattr(subprocess, "run", lambda command, env, stdin=None: types.SimpleNamespace(returncode=1))
    with pytest.raises(SystemExit, match="installing py failed"):       # and the later parts are not attempted
        cli.main(["install"])


def test_install_leaves_an_environment_that_is_there(tmp_path, monkeypatch, capsys):
    calls = _install_calls(monkeypatch, tmp_path, existing=("py",))
    cli.main(["install", "py", "spatialde"])
    assert [command[4] for command, *_ in calls] == ["kdb_spatialde"]
    assert "py is there already: interpreter-of-py" in capsys.readouterr().out


@pytest.mark.parametrize("tools, conda, used", [(("mamba", "conda"), None, "/bin/mamba"), (("conda",), None, "/bin/conda"),
                                                (("mamba", "mine"), "mine", "/bin/mine"),
                                                (("conda",), "/usr/share/miniconda", "/bin/conda")])
def test_install_picks_the_conda_that_can_run(tmp_path, monkeypatch, tools, conda, used):
    """CONDA first when it names a program (some machines set it to a folder), then mamba, then conda."""
    calls = _install_calls(monkeypatch, tmp_path, tools=tools)
    if conda:
        monkeypatch.setenv("CONDA", conda)
    cli.main(["install", "py"])
    assert calls[0][0][0] == used


def test_install_starts_nothing_when_a_tool_is_missing(tmp_path, monkeypatch):
    calls = _install_calls(monkeypatch, tmp_path, tools=())
    with pytest.raises(SystemExit, match="conda or mamba not found"):
        cli.main(["install", "r", "py"])                    # R is there, conda is not: R is not started either
    assert not calls


def test_environments_in_the_folder_of_KDB_ENVS_DIR_are_found(tmp_path, monkeypatch):
    for folder in ("first", "second"):                      # "second" stands for an older copy elsewhere
        python = tmp_path / folder / "kdb_spatialde" / "bin" / "python"
        python.parent.mkdir(parents=True)
        python.touch()
    monkeypatch.delenv("KDB_SPATIALDE_PYTHON", raising=False)
    monkeypatch.setenv("CONDA_PREFIX", str(tmp_path / "second" / "kdb_spatialde"))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("KDB_ENVS_DIR", "first")             # looked in first, and counted from here
    assert config.interpreter("spatialde") == os.path.join(os.getcwd(), "first", "kdb_spatialde", "bin", "python")


def test_the_example_file_is_downloaded_once_and_checked(tmp_path, monkeypatch):
    class Download(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *error):
            pass

    requests = []
    monkeypatch.setattr(example.urllib.request, "urlopen",
                        lambda url, timeout: requests.append(url) or Download(b"not the file"))
    with pytest.raises(ValueError, match="checksum differs"):
        kdb.example_data(tmp_path / "data")
    assert not (tmp_path / "data").exists()                 # nothing is written
    monkeypatch.setattr(example, "SHA256", hashlib.sha256(b"not the file").hexdigest())
    path = kdb.example_data(tmp_path / "data")
    assert path == tmp_path / "data" / "D3_151509_5k.h5ad" and path.read_bytes() == b"not the file"
    assert kdb.example_data(tmp_path / "data") == path and len(requests) == 2      # the third call downloads nothing
    path.write_bytes(b"cut short")
    with pytest.raises(ValueError, match="D3_151509_5k.h5ad is not the example file"):     # a file that is there
        kdb.example_data(tmp_path / "data")


def test_the_example_file_of_the_repository_is_the_one_downloaded():
    file = Path(__file__).resolve().parents[1] / "data" / "D3_151509_5k.h5ad"
    assert hashlib.sha256(file.read_bytes()).hexdigest() == example.SHA256


def test_check_looks_for_every_package_the_r_scripts_load():
    packages = cli._r_packages()
    assert {"PRECAST", "SC.MEB", "BayesSpace", "DR.SC", "iSC.MEB", "zellkonverter",   # the methods
            "flexclust", "scran", "RcppArmadillo"} <= set(packages)                    # BNPSpace's helpers


def test_a_gpu_method_is_told_its_device(tmp_path, monkeypatch):
    seen = _capture_launch(monkeypatch)
    (tmp_path / "x.h5ad").touch()
    with pytest.raises(_Stop):
        kdb.run("DeepST", tmp_path / "x.h5ad", device="gpu", out_root=tmp_path, verbose=False)
    assert seen["cmd"][-2:] == ["--device", "gpu"]


def test_read_clusters_and_evaluate(tmp_path):
    (tmp_path / "cluster_results.csv").write_text("cell_id,cluster\na,1\nb,1\nc,2\nd,2\n")
    cl = kdb.read_clusters(tmp_path)
    assert list(cl.index) == ["a", "b", "c", "d"]
    res = kdb.evaluate(cl, pd.Series(["x", "x", "y", "y"], index=list("abcd")))
    assert res["k_estimated"] == 2 and res["k_error"] == 0 and res["ARI"] == 1.0


def test_labels_of_spots_the_file_does_not_have_are_reported(tmp_path):
    """A partial barcode match is scored on the shared spots, and said."""
    adata = _sample(tmp_path / "s.h5ad")
    labels = pd.Series(["0", "0", "0", "1", "1", "1"], index=["s0", "s1", "s2", "s3", "t4", "t5"])
    for reference in (tmp_path / "s.h5ad", adata):
        with pytest.warns(UserWarning, match="2 of 6 labels belong to no spot of the input file"):
            assert kdb.evaluate(labels, reference)["n_spots_scored"] == 4
    _finished_run(tmp_path / "runs", tmp_path / "s.h5ad", labels=("0", "0", "0", "1", "1", "1", "1", "1"))
    with pytest.warns(UserWarning, match="2 of 8 labels of .*DR.SC.* belong to no spot of the input file"):
        assert kdb.load_results(tmp_path / "runs")["n_spots_scored"].tolist() == [6]

    annotation = kdb.reference_annotation(adata)        # a Series, which need not hold every spot of a file
    adata.obs.loc["s5", "clusters"] = None              # a spot without an annotation is a spot of the file
    adata.write_h5ad(tmp_path / "t.h5ad")
    _finished_run(tmp_path / "other", tmp_path / "t.h5ad")
    with warnings.catch_warnings():                     # neither is a barcode mismatch
        warnings.simplefilter("error", UserWarning)
        assert kdb.evaluate(labels, annotation)["n_spots_scored"] == 4
        assert kdb.evaluate(labels.rename(index={"t4": "s4", "t5": "s5"}), adata)["n_spots_scored"] == 5
        assert kdb.load_results(tmp_path / "other")["n_spots_scored"].tolist() == [5]


def test_a_file_without_annotation_is_scored_by_no_one_and_warns_no_one(tmp_path):
    adata = _sample(tmp_path / "s.h5ad")
    del adata.obs["clusters"]
    adata.write_h5ad(tmp_path / "s.h5ad")
    _finished_run(tmp_path / "runs", tmp_path / "s.h5ad")
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        summary = kdb.load_results(tmp_path / "runs")
    assert "no reference annotation" in summary.loc[0, "score_error"] and summary.loc[0, "k_estimated"] == 2


def test_barcodes_that_look_like_numbers_are_matched(tmp_path):
    (tmp_path / "cluster_results.csv").write_text("spot_id,cluster\n1000,1\n1001,1\n1002,2\n1003,2\n")
    reference = pd.Series(["x", "x", "y", "y"], index=["1000", "1001", "1002", "1003"])
    res = kdb.evaluate(kdb.read_clusters(tmp_path), reference)
    assert res["n_spots_scored"] == 4 and res["ARI"] == 1.0


def test_k_estimated_counts_every_label_the_method_returned():
    """A domain that lies only on spots without a reference label still counts in k."""
    clusters = pd.DataFrame({"cluster": ["1", "1", "2", "2", "3"]}, index=list("abcde"))
    reference = pd.Series(["x", "x", "y", "y"], index=list("abcd"))      # spot e is not annotated
    res = kdb.evaluate(clusters, reference)
    assert (res["k_estimated"], res["k_reference"], res["k_error"], res["n_spots_scored"]) == (3, 2, 1, 4)


def test_missing_labels_and_annotations_are_not_domains():
    labels = pd.Series(["1", "1", "2", "2", None, "3"], index=list("abcdef"))
    reference = pd.Series(["x", "x", "y", "y", "y", None], index=list("abcdef"))
    res = kdb.evaluate(labels, reference)
    assert (res["k_estimated"], res["k_reference"], res["n_spots_scored"]) == (3, 2, 4)


def test_load_results_scores_against_a_moved_input_file(tmp_path):
    _sample(tmp_path / "here.h5ad")
    run = _finished_run(tmp_path / "runs", tmp_path / "S.h5ad", method="M")
    info = json.loads((run / "run_info.json").read_text())
    (run / "run_info.json").write_text(json.dumps(dict(info, h5ad="/gone/S.h5ad")))
    (tmp_path / "runs" / "broken").mkdir()
    (tmp_path / "runs" / "broken" / "run_info.json").write_text("")      # a record cut short

    with pytest.warns(UserWarning, match="successful runs without a score: 1 .* input file not found"):
        summary = kdb.load_results(tmp_path / "runs").set_index("method")
    assert "input file not found" in summary.loc["M", "score_error"]
    assert summary["success"].tolist() == [True, False]                  # the broken record is listed as failed
    for h5ad in (tmp_path / "here.h5ad", {"S": tmp_path / "here.h5ad"}):
        summary = kdb.load_results(tmp_path / "runs", h5ad=h5ad).set_index("method")
        assert summary.loc["M", "ARI"] == 1.0 and summary.loc["M", "k_error"] == 0
    with pytest.raises(ValueError, match="without a run"):               # a dataset name with no run
        kdb.load_results(tmp_path / "runs", h5ad={"T": tmp_path / "here.h5ad"})
    _finished_run(tmp_path / "runs", tmp_path / "T.h5ad", method="M")
    with pytest.raises(ValueError, match="2 datasets"):                   # one file would score both
        kdb.load_results(tmp_path / "runs", h5ad=tmp_path / "here.h5ad")


def test_a_record_made_by_hand_is_listed(tmp_path):
    """Labels of another tool: a run folder whose run_info.json has few fields."""
    _sample(tmp_path / "s.h5ad")
    file = str(tmp_path / "s.h5ad")
    records = dict(A=dict(h5ad=file), B=dict(success=True), C=dict(dataset="s", h5ad=file, success=True))
    for method, record in records.items():
        run = _finished_run(tmp_path / "runs", tmp_path / "s.h5ad", method=method)
        (run / "run_info.json").write_text(json.dumps(dict(record, method=method)))
    with pytest.warns(UserWarning, match="names no input file"):
        summary = kdb.load_results(tmp_path / "runs").set_index("method")
    assert summary["success"].tolist() == [False, True, True]       # without "success", a run counts as not finished
    assert summary.loc["B", "score_error"] == "run_info.json names no input file"
    assert summary.loc["C", "ARI"] == 1.0                           # the four fields the FAQ names are enough
    summary = summary.drop("C")
    with pytest.warns(UserWarning, match="no successful run could be scored"):
        assert kdb.k_accuracy(summary.reset_index()).empty
    with pytest.raises(FileNotFoundError, match="pass h5ad="):
        kdb.metrics(tmp_path / "runs" / "B" / "s_cpu")


def test_natural_inputs_are_accepted(tmp_path):
    adata = _sample(tmp_path / "s.h5ad")
    run = _finished_run(tmp_path / "runs", tmp_path / "s.h5ad")
    file = pd.read_csv(run / "cluster_results.csv")
    for clusters in (run, str(run), kdb.read_clusters(run), file, file.rename(columns={"spot_id": "cell_id"})):
        for reference in (tmp_path / "s.h5ad", adata, kdb.reference_annotation(adata), run, kdb.read_clusters(run)):
            assert kdb.evaluate(clusters, reference)["ARI"] == 1.0     # the last two: another run
    with pytest.raises(TypeError, match="without a 'cluster' column"):
        kdb.evaluate(kdb.load_results(tmp_path / "runs"), adata)
    for call in (lambda: kdb.run("DR.SC", adata), lambda: kdb.run_all(adata),
                 lambda: kdb.load_results(tmp_path / "runs", h5ad=adata)):
        with pytest.raises(TypeError, match="save it with adata.write_h5ad"):    # where only a file will do
            call()
    with pytest.raises(ValueError, match="not an .h5ad file"):              # a run's csv is no reference file
        kdb.evaluate(run, run / "cluster_results.csv")
    with pytest.raises(KeyError, match="its columns: clusters"):
        kdb.reference_annotation(adata, reference_key="layer")
    adata.obs["layer"] = adata.obs["clusters"]
    assert kdb.evaluate(run, adata, reference_key="layer")["ARI"] == 1.0
    with pytest.raises(ValueError, match="is an input file"):
        kdb.read_clusters(tmp_path / "s.h5ad")
    with pytest.raises(FileNotFoundError, match="not a run folder"):
        kdb.metrics(tmp_path)
    with pytest.raises(FileNotFoundError, match="Give one run folder"):    # the results folder, not a run folder
        kdb.read_clusters(tmp_path / "runs")
    failed = _finished_run(tmp_path / "runs", tmp_path / "s.h5ad", method="SC.MEB", success=False)
    (failed / "cluster_results.csv").unlink()                               # as a run that stopped leaves it
    with pytest.raises(FileNotFoundError, match="the run did not finish, see .*run.log"):
        kdb.read_clusters(failed)


def test_load_results_keeps_its_columns_and_refuses_a_missing_folder(tmp_path):
    with pytest.raises(FileNotFoundError, match="no such folder"):
        kdb.load_results(tmp_path / "typo")
    (tmp_path / "empty").mkdir()
    empty = kdb.load_results(tmp_path / "empty")
    assert empty.empty and {"k_reference", "k_error", "ARI", "NMI", "score_error"} <= set(empty)
    with pytest.raises(TypeError, match="table from kdb.load_results"):
        kdb.k_accuracy(str(tmp_path))
    with pytest.raises(KeyError, match="no column 'success'.*whole table"):   # a selection of its columns
        kdb.k_accuracy(empty[["method", "k_error"]])
    with pytest.raises(FileNotFoundError, match="input file not found"):      # an h5ad= that is not there
        kdb.load_results(tmp_path / "empty", h5ad=tmp_path / "typo.h5ad")


def test_k_accuracy_ranks_by_k_error_then_ari():
    summary = pd.DataFrame(dict(method=["A", "A", "B", "C", "D"], success=[True, True, True, True, False],
                                k_reference=[7, 7, 7, 7, 7], k_error=[0, -2, 1, -1, 0], ARI=[0.5, 0.3, 0.2, 0.6, 0.9]))
    acc = kdb.k_accuracy(summary)
    assert list(acc.index) == ["C", "A", "B"]         # |error| 1 and ARI 0.6 before |error| 1 and ARI 0.4
    assert acc.loc["A", "runs"] == 2 and acc.loc["A", "exact_rate"] == 0.5


def test_the_k_figure_has_one_row_per_method():
    summary = pd.DataFrame(dict(method=["B", "A"], k_estimated=[5, 3], success=True))
    ax = kdb.pl.plot_k_estimates(summary)
    assert ax.collections[0].get_offsets().tolist() == [[3, 0], [5, 1]]       # sorted by k, the smallest on top
    assert [t.get_text() for t in ax.get_yticklabels()] == ["A", "B"] and ax.get_legend() is None
    ax = kdb.pl.plot_k_estimates(summary, k_reference=5)                       # a file without an annotation
    assert ax.get_legend().get_texts()[0].get_text() == "reference domain number (5)"


def test_the_k_figure_shows_the_k_error_for_several_reference_numbers():
    summary = pd.DataFrame(dict(method=["A", "A", "A", "B"], k_estimated=[5, 4, 9, 6],
                                k_reference=[5, 4, 7, None], success=True))
    ax = kdb.pl.plot_k_estimates(summary)
    dots = ax.collections[0]
    assert ax.get_xlabel().startswith("k error")
    assert dots.get_offsets().tolist() == [[0, 0], [2, 0]]                     # B has no annotation
    assert dots.get_sizes()[0] == 2 * dots.get_sizes()[1]                      # two runs of A at 0
    assert [t.get_text() for t in ax.get_legend().get_texts()] == [
        "estimated k = reference k", "as many domains", "more domains", "1 run", "2 runs"]


def test_the_k_figure_is_about_the_runs_with_a_reference_annotation():
    summary = pd.DataFrame(dict(method=["A", "A", "B", "B"], k_estimated=[5, 6, 9, 3],
                                k_reference=[7, None, 7, None], success=True))
    dots = kdb.pl.plot_k_estimates(summary).collections[0]
    assert dots.get_offsets().tolist() == [[5, 0], [9, 1]]                  # the two runs without an annotation are left out
    assert [tuple(c) for c in dots.get_facecolors()] == [to_rgba("#3A6BA5"), to_rgba("#C65A36")]    # fewer, more
    ax = kdb.pl.plot_k_estimates(summary.assign(k_reference=None))          # no annotation at all: every run, in gray
    assert len(ax.collections[0].get_offsets()) == 4 and ax.get_legend() is None
    assert {tuple(c) for c in ax.collections[0].get_facecolors()} == {to_rgba("0.55")}
    ax = kdb.pl.plot_k_estimates(summary.iloc[[0]].assign(k_estimated=7))   # one dot, on the reference: whole numbers of k
    assert [t for t in ax.get_xticks() if t != int(t)] == [] and 7 in ax.get_xticks()


def test_the_metric_figure_ranks_the_methods_within_a_metric():
    summary = pd.DataFrame(dict(method=["A", "B", "C", "A"], success=True, ARI=[0.2, 0.6, 0.4, 0.4],
                                PAS=[0.1, 0.3, 0.2, 0.1], SCS=[5.0, None, 3.0, 7.0]))
    ax = kdb.pl.plot_metrics(summary)
    texts = [t.get_text() for t in ax.texts]
    assert [t.get_text() for t in ax.get_yticklabels()] == ["A", "B", "C"]
    assert {"Concordance", "Spatial\ncoherence", "Stability", "n/a", "whisker: standard deviation", "0.6"} <= set(texts)
    assert "Completeness" not in texts and texts.count("n/a") == 1             # B has no SCS
    ari, scs, pas = [c for c in ax.containers if isinstance(c, BarContainer)][1:]
    assert ari.patches[1].get_facecolor() == pytest.approx(to_rgba("#D66713"), abs=0.01)    # B, the highest ARI
    assert ari.patches[0].get_facecolor() == pytest.approx(to_rgba("#F7F7F7"), abs=0.01)    # A (mean 0.3), the lowest
    assert pas.patches[0].get_facecolor() == pytest.approx(to_rgba("#4A4A4A"), abs=0.01)    # lower is better
    assert len(scs.patches) == 2
    with pytest.raises(ValueError, match="kdomainbench metrics"):
        kdb.pl.plot_metrics(summary[["method", "success"]])
    # equal means share a rank, also when their sums differ in the last digit (0.19999999999999998, 0.20000000000000004)
    tie = pd.DataFrame(dict(method=["A"] * 3 + ["B"] * 3, success=True, ARI=[0.1, 0.2, 0.3, 0.2, 0.2, 0.2]))
    a, b = [c for c in kdb.pl.plot_metrics(tie).containers if isinstance(c, BarContainer)][1].patches
    assert a.get_facecolor() == b.get_facecolor()
    # a value that is rounding noise is 0: no bar, and no axis blown up to 2e-16
    noise = pd.DataFrame(dict(method=["A"], success=True, HOM=[1.97e-16], COM=[1.0]))
    ax = kdb.pl.plot_metrics(noise)
    hom, com = [c for c in ax.containers if isinstance(c, BarContainer)][1:]
    assert hom.patches[0].get_width() == 0 and com.patches[0].get_width() > 0.8
    assert "bar: value of the metric" in [t.get_text() for t in ax.texts]      # no whisker drawn, none in the key


def test_the_figures(tmp_path):
    adata = _sample(tmp_path / "s.h5ad")
    run = _finished_run(tmp_path / "runs", tmp_path / "s.h5ad")
    summary = kdb.load_results(tmp_path / "runs")
    ax = kdb.pl.plot_k_estimates(summary)
    assert ax.get_legend().get_texts()[0].get_text() == "reference domain number (2)"
    assert "Concordance" in [t.get_text() for t in kdb.pl.plot_metrics(summary).texts]    # ARI and NMI
    assert kdb.pl.plot_runtime(summary).get_ylabel() == "run time (s)"
    with pytest.raises(ValueError, match="has a value in 'wall_time_s'"):       # runs without a time record
        kdb.pl.plot_runtime(summary.assign(wall_time_s=None))
    with pytest.raises(KeyError, match="metric= names a numeric column"):       # a mistyped name, the table is whole
        kdb.pl.plot_runtime(summary, metric="walltime")
    with pytest.raises(KeyError, match="'device_used': pass the whole table"):
        kdb.pl.plot_runtime(summary.drop(columns="device_used"))
    assert kdb.pl.plot_spatial(run, adata).get_title() == "k = 2"
    fig = kdb.pl.plot_spatial_grid({"DR.SC": run, "again": kdb.read_clusters(run)}, tmp_path / "s.h5ad", ncols=2)
    assert [a.get_title() for a in fig.axes] == ["DR.SC (k = 2)", "again (k = 2)"]
    with pytest.raises(ValueError, match="same spot barcodes"):
        kdb.pl.plot_spatial(pd.Series(["1"], index=["other"]), adata)
    with pytest.raises(KeyError, match="spatial_key"):
        kdb.pl.plot_spatial(run, adata, spatial_key="xy")
    with pytest.raises(TypeError, match="plot_spatial_grid"):
        kdb.pl.plot_spatial({"DR.SC": run}, adata)
    with pytest.raises(TypeError, match="as kdb.run_all returns"):
        kdb.pl.plot_spatial_grid(summary, adata)
    with pytest.raises(ValueError, match="no runs to plot"):
        kdb.pl.plot_spatial_grid({}, adata)
    with pytest.raises(TypeError, match="table from kdb.load_results"):
        kdb.pl.plot_k_estimates("runs/")


def test_cli_summarize(tmp_path, capsys):
    _sample(tmp_path / "s.h5ad")
    _finished_run(tmp_path / "runs", tmp_path / "s.h5ad")
    cli.main(["summarize", str(tmp_path / "runs"), "--csv", str(tmp_path / "t.csv"), "--plot", str(tmp_path / "k.png")])
    out = capsys.readouterr().out
    assert "mean_abs_k_error" in out and (tmp_path / "t.csv").exists() and (tmp_path / "k.png").exists()
    _finished_run(tmp_path / "runs", tmp_path / "gone.h5ad", method="M")
    cli.main(["summarize", str(tmp_path / "runs")])
    printed = capsys.readouterr()
    assert "not scored (1 of 2): input file not found" in printed.out    # once, below the table,
    assert "without a score" not in printed.err                          # and not a second time as a warning
    cli.main(["summarize", str(tmp_path / "runs"), "--h5ad", str(tmp_path / "s.h5ad")])    # matched by its name
    with pytest.raises(SystemExit, match="input file not found"):
        cli.main(["summarize", str(tmp_path / "runs"), "--h5ad", str(tmp_path / "other.h5ad")])
    (tmp_path / "other.h5ad").touch()
    with pytest.raises(SystemExit, match="without a run"):       # a file is matched by its name
        cli.main(["summarize", str(tmp_path / "runs"), "--h5ad", str(tmp_path / "other.h5ad")])
    with pytest.raises(SystemExit, match="kdomainbench: error: .*out"):     # one line, no traceback
        cli.main(["summarize", str(tmp_path / "runs"), "--csv", str(tmp_path / "out" / "t.csv")])
    _finished_run(tmp_path / "failed", tmp_path / "s.h5ad", success=False)
    with pytest.raises(SystemExit, match="no successful run"):    # also before the plot is attempted
        cli.main(["summarize", str(tmp_path / "failed"), "--plot", str(tmp_path / "k2.png"),
                  "--csv", str(tmp_path / "f.csv")])
    assert capsys.readouterr().out.endswith(f"wrote {tmp_path / 'f.csv'}\n") and not (tmp_path / "k2.png").exists()


def test_the_docs_checker_keeps_the_real_run_of_a_fast_method(tmp_path, monkeypatch):
    """scripts/check_docs.py gives a page the run a fast method made, not a reused one."""
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "")      # what the checker sets, restored after the test
    spec = importlib.util.spec_from_file_location("check_docs", Path(__file__).resolve().parents[1] / "scripts/check_docs.py")
    check = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(check)
    h5ad = tmp_path / "x.h5ad"
    h5ad.touch()
    for method in ("SpaGCN", "DR.SC"):
        _finished_run(tmp_path / "reuse", h5ad, method=method)
    check.ARGS, check.FAST = types.SimpleNamespace(reuse=tmp_path / "reuse"), {"SpaGCN"}
    check.REAL_RUN = lambda m, h5ad, out_root, **kw: _finished_run(Path(out_root), Path(h5ad), method=m, labels="77")
    monkeypatch.chdir(tmp_path)
    assert check.stub_run("SpaGCN", h5ad, out_root="o")["cluster"].tolist() == ["7", "7"]       # its own run
    assert check.stub_run("DR.SC", h5ad, out_root="o")["cluster"].tolist() == list("000111")    # a reused run


def test_the_cli_page_names_every_option():
    page = (Path(__file__).resolve().parents[1] / "docs/reference/cli.md").read_text()
    sections = dict(re.findall(r"^## kdomainbench (\w+)\n(.*?)(?=^## |\Z)", page, flags=re.M | re.S))
    commands = next(a for a in cli.parser()._actions if isinstance(a, argparse._SubParsersAction)).choices
    assert set(sections) == set(commands)
    for name, sub in commands.items():
        for action in sub._actions:
            for option in action.option_strings or [action.dest]:
                assert option in ("-h", "--help") or f"`{option}" in sections[name], (name, option)


# ----- from the user tests of December 2026 -----

def _uneven_sample(path):
    """Four spots of x and two of y, so that labels in another row order are another partition by position."""
    adata = _sample(path)
    adata.obs["clusters"] = ["x"] * 4 + ["y"] * 2
    adata.write_h5ad(path)
    return adata, pd.Series(["a"] * 4 + ["b"] * 2, index=adata.obs_names)


def test_labels_are_matched_to_spots_by_barcode_not_by_row(tmp_path):
    adata, labels = _uneven_sample(tmp_path / "s.h5ad")
    assert kdb.evaluate(labels.iloc[::-1], tmp_path / "s.h5ad")["ARI"] == 1.0
    ax = kdb.pl.plot_spatial(labels.iloc[::-1].drop("s0"), adata)       # a first, then b, each on its own spots
    drawn = [collection.get_offsets().tolist() for collection in ax.collections]
    assert drawn == [adata.obsm["spatial"][1:4].tolist(), adata.obsm["spatial"][4:].tolist()]
    grid = kdb.pl.plot_spatial_grid({"A": labels.iloc[::-1].drop("s0")}, adata)       # the grid draws them itself
    assert [collection.get_offsets().tolist() for collection in grid.axes[0].collections] == drawn


def test_a_method_that_exits_with_an_error_fails_and_stays_on_record(tmp_path, monkeypatch):
    h5ad = _fake_method(tmp_path, monkeypatch, WRITE.format("spot_id,cluster\na,0\n") + "print('boom')\nsys.exit(3)\n")
    with pytest.raises(kdb.MethodFailed, match=r"failed \(exit 3\), see .*run\.log\n(.|\n)*boom"):
        kdb.run("SpaGCN", h5ad, out_root=tmp_path / "o", verbose=False)
    info = json.loads((tmp_path / "o" / "SpaGCN" / "x_cpu" / "run_info.json").read_text())
    assert info["returncode"] == 3 and not info["success"] and "k_estimated" not in info


@pytest.mark.parametrize("header, rows", [("spot_id,cluster", "s{i},{v}"), (",spot_id,cluster", "{i},s{i},{v}"),
                                          ("cluster,spot_id", "{v},s{i}"), ("cell_id,cluster", "s{i},{v}"),
                                          ("barcode,cluster", "s{i},{v}"), (",cluster", "s{i},{v}"),
                                          (",rank,cluster", "s{i},{i},{v}"), ('"","cluster"', '"s{i}","{v}"')])
def test_the_barcode_column_of_a_labels_file_is_found(tmp_path, header, rows):
    """spot_id or cell_id wherever it stands, else the first column, also without a name (as pandas and R write
    a table indexed by barcode). In a table in memory, only a column of that name replaces the index."""
    _uneven_sample(tmp_path / "s.h5ad")
    file = tmp_path / "cluster_results.csv"
    file.write_text(header + "\n" + "".join(rows.format(i=i, v="a" if i < 4 else "b") + "\n" for i in range(6)))
    assert kdb.read_clusters(file).index.tolist() == [f"s{i}" for i in range(6)]
    assert kdb.evaluate(file, tmp_path / "s.h5ad")["ARI"] == 1.0
    if "_id" in header:
        assert kdb.evaluate(pd.read_csv(file), tmp_path / "s.h5ad")["ARI"] == 1.0
    else:
        with pytest.raises(ValueError, match="share no spot.*a label is for '0'"):
            kdb.evaluate(pd.read_csv(file), tmp_path / "s.h5ad")


def test_a_table_of_labels_is_matched_by_its_index_whatever_its_other_columns(tmp_path):
    """Barcodes that are numbers, labels in the row order of the file, and a second column of numbers."""
    adata, labels = _uneven_sample(tmp_path / "s.h5ad")
    adata.obs_names = [str(i) for i in range(6)]
    table = pd.DataFrame({"cluster": labels.to_numpy(), "rank": [5, 4, 3, 2, 1, 0]})
    assert kdb.evaluate(table, adata)["ARI"] == 1.0
    assert kdb.evaluate(table[table["rank"] != 5], adata)["n_spots_scored"] == 5      # also after a filter


def test_a_run_without_any_label_is_listed_and_not_scored(tmp_path):
    adata = _sample(tmp_path / "s.h5ad")
    labels = pd.Series(list("aaabbb"), index=adata.obs_names)
    with pytest.raises(ValueError, match="clusters has no label for any spot"):
        kdb.evaluate(labels.iloc[:0], adata)
    _finished_run(tmp_path / "runs", tmp_path / "s.h5ad", method="Good")
    for method, text in (("Header", "spot_id,cluster\n"), ("Blank", "spot_id,cluster\ns0,\ns1,\n")):
        run = _finished_run(tmp_path / "runs", tmp_path / "s.h5ad", method=method)
        (run / "cluster_results.csv").write_text(text)
        (run / "run_info.json").write_text(json.dumps(dict(method=method, dataset="s", h5ad=str(tmp_path / "s.h5ad"),
                                                           success=True)))
    with pytest.warns(UserWarning, match="successful runs without a score: 2 .*clusters has no label"):
        summary = kdb.load_results(tmp_path / "runs").set_index("method")
    assert summary.loc["Good", "ARI"] == 1.0 and summary["k_estimated"].isna().tolist() == [True, False, True]
    cli.main(["summarize", str(tmp_path / "runs")])             # the tables, not a traceback


def test_wrong_labels_say_which_argument_and_which_barcode(tmp_path):
    adata, labels = _uneven_sample(tmp_path / "s.h5ad")
    (tmp_path / "cluster_results.csv").write_text("cluster\na\n")
    with pytest.raises(ValueError, match="needs a column of spot barcodes .* Its columns: cluster"):
        kdb.read_clusters(tmp_path / "cluster_results.csv")
    twice = pd.concat([labels, labels.iloc[:1]])
    for call in (lambda: kdb.evaluate(twice, adata), lambda: kdb.pl.plot_spatial(twice, adata)):
        with pytest.raises(ValueError, match="a spot barcode occurs twice in clusters: s0"):
            call()
    for wrong in (list(labels), adata.obs, None):
        with pytest.raises(TypeError, match="reference must be an .h5ad file, an AnnData object, a pandas Series"):
            kdb.evaluate(labels, wrong)
    with pytest.raises(ValueError, match="a label is for 'q0', an annotation for 's0'"):
        kdb.evaluate(labels.set_axis([f"q{i}" for i in range(6)]), adata)
    adata.obs["empty"] = np.nan
    with pytest.raises(ValueError, match="reference has no label for any spot"):
        kdb.evaluate(labels, adata, reference_key="empty")
    with pytest.raises(TypeError, match="^B: clusters must be a run folder"):
        kdb.pl.plot_spatial_grid({"A": labels, "B": [1, 2]}, adata)
    with pytest.raises(ValueError, match=r"^(?!A: ).*notes.txt is not an .h5ad file"):    # about the file, not about A
        (tmp_path / "notes.txt").touch()
        kdb.pl.plot_spatial_grid({"A": labels}, tmp_path / "notes.txt")
    assert len(kdb.pl.plot_spatial_grid({"A": labels, "B": labels}, adata).axes) == 2     # no empty panels
    (tmp_path / "utf16.csv").write_text("spot_id,cluster\ns0,a\n", encoding="utf-16")
    with pytest.raises(ValueError, match="^B: .*codec can't decode"):                # the true error, under the run's name
        kdb.pl.plot_spatial_grid({"A": labels, "B": tmp_path / "utf16.csv"}, adata)
    with pytest.raises(ValueError, match="^B: no label belongs to a spot"):
        kdb.pl.plot_spatial_grid({"A": labels, "B": labels.set_axis([f"q{i}" for i in range(6)])}, adata)
    with pytest.raises(ValueError, match="ncols must be at least 1"):
        kdb.pl.plot_spatial_grid({"A": labels}, adata, ncols=0)


def test_a_record_made_by_hand_gets_its_k_from_its_labels(tmp_path):
    """Also on a file without an annotation, where nothing is scored."""
    adata = _sample(tmp_path / "s.h5ad")
    del adata.obs["clusters"]
    adata.write_h5ad(tmp_path / "s.h5ad")
    run = _finished_run(tmp_path / "runs", tmp_path / "s.h5ad", method="MyTool")
    (run / "run_info.json").write_text(json.dumps(dict(method="MyTool", dataset="s", h5ad=str(tmp_path / "s.h5ad"),
                                                       success=True)))
    broken = tmp_path / "runs" / "Broken" / "s_cpu"
    broken.mkdir(parents=True)
    (broken / "run_info.json").write_text("[]")                 # JSON, but not a record
    summary = kdb.load_results(tmp_path / "runs")
    mine = summary.set_index("method").loc["MyTool"]
    assert mine["k_estimated"] == 2 and mine["score_error"].startswith("no reference")
    assert summary["score_error"].str.contains("cannot be read").sum() == 1
    assert kdb.pl.plot_k_estimates(summary).collections[0].get_offsets().tolist() == [[2.0, 0.0]]


def test_method_names_are_looked_up_without_case_and_punctuation(tmp_path, monkeypatch):
    assert [get_method(name).name for name in ("sc_meb", "dr-sc", "ISC.MEB", "iscmeb", "spatialde")] == \
        ["SC.MEB", "DR.SC", "iSC.MEB", "iSC.MEB", "SpatialDE2"]
    assert get_method(get_method("SpaGCN")).name == "SpaGCN"            # a Method record names itself
    started = []
    monkeypatch.setattr(runner, "run", lambda name, h5ad, **settings: started.append(name))
    (tmp_path / "x.h5ad").touch()
    kdb.run_all(tmp_path / "x.h5ad", methods=["SpaGCN", "spagcn", "DR.SC", "drsc"])
    assert started == ["SpaGCN", "DR.SC"]                               # a method named twice runs once


def test_settings_that_would_be_changed_silently_are_reported(tmp_path, monkeypatch):
    h5ad = _fake_method(tmp_path, monkeypatch, WRITE.format("spot_id,cluster\na,0\nb,1\n"))
    for kmax in (2.5, np.float32(2.5), "2.5"):
        with pytest.raises(ValueError, match="kmax must be a whole number, not 2.5"):
            kdb.run("SpaGCN", h5ad, kmax=kmax, out_root=tmp_path / "o")
        with pytest.raises(ValueError, match="kmax must be a whole number, not 2.5"):
            kdb.run_all(h5ad, kmax=kmax, methods="SpaGCN", out_root=tmp_path / "o")
    assert not (tmp_path / "o").exists()
    monkeypatch.setenv("NUMBA_NUM_THREADS", "4")
    with pytest.warns(UserWarning, match=r"gpu_id \(--gpu-id\) is used only with device='gpu'"):
        kdb.run("SpaGCN", h5ad, kmax=20.0, gpu_id=0, out_root=tmp_path / "o", verbose=False)
    info = json.loads((tmp_path / "o" / "SpaGCN" / "x_cpu" / "run_info.json").read_text())
    assert info["kmax"] == 20 and info["gpu_id"] is None
    assert info["env"]["NUMBA_NUM_THREADS"] == "4"          # SpaGCN's second thread pool is on record too


def test_cli_run_takes_all_among_other_names(tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(runner, "run_all", lambda h5ad, methods=None, **settings: asked.append(methods) or dict.fromkeys(kdb.list_methods()))
    cli.main(["run", "-m", "all", "DR.SC", "-i", "x.h5ad"])
    assert asked == [None]


def test_cli_summarize_names_failed_runs_and_the_files_it_writes(tmp_path, capsys):
    _sample(tmp_path / "s.h5ad")
    run = _finished_run(tmp_path / "runs", tmp_path / "s.h5ad")
    record = json.loads((run / "run_info.json").read_text())
    (run / "run_info.json").write_text(json.dumps(dict(record, kmax=20, env={"OMP_NUM_THREADS": "4"})))
    failed = _finished_run(tmp_path / "runs", tmp_path / "s.h5ad", method="M", success=False)
    cli.main(["summarize", str(tmp_path / "runs"), "--csv", str(tmp_path / "t.csv"), "--plot", str(tmp_path / "k.png")])
    out = capsys.readouterr().out
    assert f"failed (1 of 2): {failed}" in out and " kmax " in out
    assert out.endswith(f"wrote {tmp_path / 't.csv'}\n[kdomainbench] wrote {tmp_path / 'k.png'}\n")   # below the tables
    saved = pd.read_csv(tmp_path / "t.csv").set_index("method")
    assert json.loads(saved.loc["DR.SC", "env"]) == {"OMP_NUM_THREADS": "4"}    # JSON, not a Python dict


def test_install_says_what_to_keep_set_and_refuses_another_system(tmp_path, monkeypatch, capsys):
    _install_calls(monkeypatch, tmp_path, existing=("py", "spatialde"))
    monkeypatch.setenv("KDB_R_LIB", str(tmp_path / "rlib"))
    cli.main(["install"])
    assert f"keep KDB_R_LIB={tmp_path / 'rlib'} set" in capsys.readouterr().out
    calls = _install_calls(monkeypatch, tmp_path)
    monkeypatch.setattr(sys, "platform", "darwin")
    for part in ([], ["r"], ["metrics"]):                   # nothing is installed on another system, R packages neither
        with pytest.raises(SystemExit, match="are for Linux"):
            cli.main(["install", *part])
    assert not calls


def test_the_figures_take_one_method_order(tmp_path):
    _sample(tmp_path / "s.h5ad")
    for method, labels in (("A", "000111"), ("B", "001122"), ("C", "012345")):
        _finished_run(tmp_path / "runs", tmp_path / "s.h5ad", method=method, labels=tuple(labels))
    summary = kdb.load_results(tmp_path / "runs")
    order = ["C", "A", "SpaGCN"]                            # B is left out, and a method without a run keeps its row
    plots = dict(k=kdb.pl.plot_k_estimates, metrics=kdb.pl.plot_metrics, runtime=kdb.pl.plot_runtime)
    for name, plot in plots.items():
        def names(order):
            ax = plot(summary, order=order)
            return [label.get_text() for label in (ax.get_xticklabels() if name == "runtime" else ax.get_yticklabels())]
        assert names(order) == names((*order, "A")) == order            # a name given twice is one row
        assert names("C") == ["C"]                                      # one name, as run_all(methods=) takes it
        for wrong in (["C", "spagcn"], []):                             # a name as it is in the table, and at least one
            with pytest.raises(ValueError, match="unknown method in order: spagcn|order is empty"):
                plot(summary, order=wrong)


def test_metrics_says_how_to_name_an_input_file_that_is_elsewhere(tmp_path):
    adata = _sample(tmp_path / "s.h5ad")
    run = _finished_run(tmp_path / "runs", tmp_path / "gone.h5ad")
    with pytest.raises(FileNotFoundError, match=r"Pass h5ad= \(--h5ad FILE\) when the input file is elsewhere"):
        kdb.metrics(run)
    with pytest.raises(TypeError, match="not an AnnData object"):
        kdb.metrics(run, adata)
    with pytest.raises(ValueError, match="is not an .h5ad file"):
        kdb.metrics(run, run / "cluster_results.csv")


def test_the_command_also_runs_as_a_module():
    done = subprocess.run([sys.executable, "-m", "kdomainbench.cli", "--version"], capture_output=True, text=True)
    assert done.stdout.strip() == f"kdomainbench {kdb.__version__}"


def test_installation_names_the_system_libraries_of_the_install_test():
    """The install test installs the libraries of this file, so the page must name the same ones."""
    root = Path(__file__).resolve().parents[1]
    command = re.search(r"^sudo apt install (.+)$", (root / "docs/installation.md").read_text(), re.M).group(1)
    assert sorted(command.split()) == sorted((root / "tests/install/system_libraries_apt.txt").read_text().split())


def test_the_install_test_runs_every_method():
    workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/install-test.yml").read_text()
    methods = re.search(r"^ +method: \[(.+)\]$", workflow, re.M).group(1)
    assert sorted(methods.split(", ")) == sorted(kdb.list_methods())
