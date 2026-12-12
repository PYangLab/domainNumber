"""Where the three method environments live.

Each environment is found, in order, from
  1. an environment variable (KDB_PY_PYTHON, KDB_SPATIALDE_PYTHON, KDB_RSCRIPT, KDB_R_LIB, and
     KDB_METRICS_RSCRIPT for the metric code, which otherwise runs in the R of the methods),
  2. a value set with ``kdomainbench.set_env(...)``,
  3. a conda env with the default name (kdb_py, kdb_spatialde) in the folder KDB_ENVS_DIR names,
     next to the environment kdomainbench runs in or under the usual conda roots, and ``Rscript``
     on PATH for R.
"""
import os
import shutil
import sys
from pathlib import Path

DOCS = "https://pyanglab.github.io/domainNumber"
ENV_FILES = Path(__file__).resolve().parent / "envs"     # kdb_py.yml, kdb_spatialde.yml, install_r_packages.R
DEFAULT_ENV_NAMES = {"py": "kdb_py", "spatialde": "kdb_spatialde"}
_ENV_VARS = {"py": "KDB_PY_PYTHON", "spatialde": "KDB_SPATIALDE_PYTHON", "r": "KDB_RSCRIPT",
             "metrics": "KDB_METRICS_RSCRIPT"}
_overrides = {}


def set_env(key, interpreter=None, r_lib=None):
    """Point one method environment at an interpreter, for this Python session.

    An environment variable (``KDB_PY_PYTHON``, ``KDB_SPATIALDE_PYTHON``, ``KDB_RSCRIPT``,
    ``KDB_METRICS_RSCRIPT``, ``KDB_R_LIB``) still wins over this setting.

    Parameters
    ----------
    key : str
        ``"py"`` (kdb_py), ``"spatialde"`` (kdb_spatialde), ``"r"`` (your R) or ``"metrics"``
        (the R of the metric code, when it is not the R of the methods).
    interpreter : str or path, optional
        The environment's ``python``, or ``Rscript`` for ``"r"`` and ``"metrics"``. It is
        checked when a method starts, not here.
    r_lib : str or path, optional
        An isolated R library for the R methods, whatever ``key`` is. They then see only this
        library and base R. The metric code uses it too, unless ``"metrics"`` names its own
        ``Rscript``.

    Raises
    ------
    ValueError
        Unknown key.

    Examples
    --------
    >>> kdb.set_env("spatialde", "/opt/envs/kdb_spatialde/bin/python")
    >>> kdb.set_env("r", "/usr/bin/Rscript", r_lib="/path/to/R/library")
    """
    if key not in _ENV_VARS:
        raise ValueError(f"key must be one of {list(_ENV_VARS)}, not {key!r}")
    if interpreter:
        _overrides[key] = str(interpreter)
    if r_lib:
        _overrides["r_lib"] = str(r_lib)


def _env_dirs():
    """Folders that may hold the conda envs, in the order they are searched."""
    folders = []
    if os.environ.get("KDB_ENVS_DIR"):
        folders.append(Path(absolute_from_cwd(os.environ["KDB_ENVS_DIR"])))
    folders.append(Path(sys.prefix).parent)     # where this Python's own env is
    for variable in ("CONDA_EXE", "MAMBA_EXE"):
        if os.environ.get(variable):
            folders.append(Path(os.environ[variable]).resolve().parent.parent / "envs")
    if os.environ.get("CONDA_PREFIX"):
        prefix = Path(os.environ["CONDA_PREFIX"])
        folders.append(prefix.parent if prefix.parent.name == "envs" else prefix / "envs")
    home = Path.home()
    folders += [home / name / "envs" for name in ("anaconda3", "miniconda3", "mambaforge", "miniforge3", ".conda")]
    return list(dict.fromkeys(folders))


def configured(key):
    """The interpreter set by environment variable or set_env, else None."""
    for source, path in ((_ENV_VARS[key], os.environ.get(_ENV_VARS[key])),
                         (f"set_env({key!r}, ...)", _overrides.get(key))):
        if path:
            found = shutil.which(path)
            if not found:
                raise FileNotFoundError(f"{source} points to {path}, which is not an interpreter")
            return absolute_from_cwd(found)
    return None


def absolute_from_cwd(path):
    """A relative path counted from the current folder, since a method starts in its run folder."""
    return path if os.path.isabs(path) else os.path.join(os.getcwd(), path)


def interpreter(key):
    """The interpreter of ``"py"``, ``"spatialde"``, ``"r"`` or ``"metrics"``, looked up in the order of the
    module docstring. ``"metrics"`` without a setting of its own is ``"r"``. The FileNotFoundError says how to
    install or name it."""
    path = configured(key)
    if path:
        return path
    if key == "metrics":
        return interpreter("r")
    if key == "r":
        found = shutil.which("Rscript")
        if found:
            return found
        raise FileNotFoundError("Rscript not found: install R 4.4 or later, or load it (for example "
                                f"'module load R'), or set KDB_RSCRIPT=/path/to/Rscript ({DOCS}/installation.html)")
    name = DEFAULT_ENV_NAMES[key]
    for folder in _env_dirs():
        python = folder / name / "bin" / "python"
        if python.exists():
            return str(python)
    raise FileNotFoundError(f"conda env {name!r} not found: create it with 'kdomainbench install {key}', or set "
                            f"KDB_ENVS_DIR to the folder that holds it ({DOCS}/installation.html)")


def r_lib(metrics=False):
    """The isolated R library named by KDB_R_LIB or set_env, as an absolute path, else None. With one, the R
    methods see only this library and base R. The metric code (``metrics=True``) uses it too, unless it has
    an R of its own."""
    if metrics and configured("metrics"):
        return None
    library = os.environ.get("KDB_R_LIB") or _overrides.get("r_lib")
    return absolute_from_cwd(library) if library else None


def child_env(language, metrics=False):
    """The environment variables for a method process, or a metric process (``metrics=True``), without the
    caller's own packages."""
    env = dict(os.environ)
    if language == "Python":
        env["PYTHONNOUSERSITE"] = "1"           # keep ~/.local packages out of the environment
        env["PYTHONUNBUFFERED"] = "1"           # stream the log while the process runs
        env.pop("PYTHONPATH", None)
    else:
        library = r_lib(metrics)
        if library:                             # isolated R library: hide user and site libraries
            env.update(R_LIBS=library, R_LIBS_USER="/nonexistent", R_LIBS_SITE="/nonexistent")
    return env
