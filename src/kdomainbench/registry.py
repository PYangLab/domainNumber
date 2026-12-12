"""Method registry: which script, which environment and which command line each method uses."""
import re
from dataclasses import dataclass, field
from typing import Callable


@dataclass(frozen=True)
class Method:
    """One method: its script, its environment and how it is called.

    Get one with [get_method][kdomainbench.get_method]. You do not create them yourself.

    Attributes
    ----------
    name : str
        Canonical name, e.g. ``"CellCharter"``.
    language : str
        ``"R"`` or ``"Python"``.
    env : str
        Environment key: ``"r"`` (your R), ``"py"`` (kdb_py) or ``"spatialde"`` (kdb_spatialde).
    script : str
        The method's script in ``kdomainbench/methods/``.
    argv : callable
        ``(h5ad, run_folder, kmax) -> list[str]``, the script's arguments.
    gpu : bool
        ``True`` if ``device="gpu"`` really runs the method on a GPU.
    uses_kmax : bool
        ``False`` if the method chooses k by itself and ignores ``kmax``.
    big_stack : bool
        ``True`` if the method needs ``ulimit -s unlimited``.
    kmax_limit : int or None
        Largest ``kmax`` the method accepts, if it has a limit.
    reference : str
        The method's documentation or repository.
    aliases : tuple of str
        Other accepted names, e.g. ``("spatialde",)``.

    Examples
    --------
    >>> m = kdb.get_method("BNPSpace")
    >>> m.language, m.env, m.gpu, m.kmax_limit
    ('R', 'r', False, 30)
    """
    name: str
    language: str
    env: str
    script: str
    argv: Callable[[str, str, int], list[str]] = field(repr=False)
    gpu: bool = False
    uses_kmax: bool = True
    big_stack: bool = False
    kmax_limit: int | None = None
    reference: str = ""
    aliases: tuple[str, ...] = ()


# Positional arguments of the R scripts: K <- c(args[2]:args[3]) tries k = KMIN ... kmax, and
# platform names the spot layout for the neighbour graph.
KMIN = "2"
PLATFORM = "Visium"

_METHODS = [
    Method("PRECAST", "R", "r", "precast.R",
           lambda h5ad, out, kmax: [h5ad, KMIN, str(kmax), PLATFORM, out], big_stack=True,
           reference="https://feiyoung.github.io/PRECAST/"),
    Method("SC.MEB", "R", "r", "scmeb.R",
           lambda h5ad, out, kmax: [h5ad, KMIN, str(kmax), PLATFORM, out],
           reference="https://shufeyangyi2015310117.github.io/SC.MEB/"),
    Method("BayesSpace", "R", "r", "bayesspace.R",
           lambda h5ad, out, kmax: [h5ad, out, str(kmax)],
           reference="https://www.ezstatconsulting.com/BayesSpace/"),
    Method("BNPSpace", "R", "r", "bnpspace.R",
           lambda h5ad, out, kmax: [h5ad, out, str(kmax)], kmax_limit=30,    # `int Kmax = 30` in bnpspace_R/model.cpp
           reference="https://github.com/new-zbc/BNPSpace"),
    Method("DR.SC", "R", "r", "drsc.R",
           lambda h5ad, out, kmax: [h5ad, out, str(kmax), PLATFORM],
           reference="https://feiyoung.github.io/DR.SC/"),
    Method("iSC.MEB", "R", "r", "iscmeb.R",
           lambda h5ad, out, kmax: [h5ad, KMIN, str(kmax), out], big_stack=True,
           reference="https://xiaozhangryy.github.io/iSC.MEB/"),
    Method("CellCharter", "Python", "py", "run_cellcharter.py",
           lambda h5ad, out, kmax: ["--data_path", h5ad, "--out_dir", out, "--kmax", str(kmax)], gpu=True,
           reference="https://cellcharter.readthedocs.io/"),
    Method("DeepST", "Python", "py", "run_deepst.py",
           lambda h5ad, out, kmax: ["--data_path", h5ad, "--save_path", out], gpu=True, uses_kmax=False,
           reference="https://github.com/JiangBioLab/DeepST"),
    Method("SpaGCN", "Python", "py", "run_spagcn.py",
           lambda h5ad, out, kmax: ["--data_path", h5ad, "--save_path", out + "/cluster_results.csv"], uses_kmax=False,
           reference="https://github.com/jianhuupenn/SpaGCN"),
    Method("SpatialDE2", "Python", "spatialde", "run_spatialde.py",
           lambda h5ad, out, kmax: ["--data_path", h5ad, "--out_dir", out, "--kmax", str(kmax)], gpu=True,
           reference="https://github.com/PMBio/SpatialDE", aliases=("spatialde",)),
]

METHODS = {method.name: method for method in _METHODS}


def _lookup_key(name):
    """A method name as it is looked up: lower case, without dots, dashes and underscores."""
    return re.sub(r"[._-]", "", name).lower()


_LOOKUP = {_lookup_key(key): method for method in _METHODS for key in (method.name, *method.aliases)}


def get_method(name):
    """Return one method's settings.

    Parameters
    ----------
    name : str
        Method name. Case, dots, dashes and underscores do not count, so ``"drsc"`` and
        ``"sc_meb"`` work, and ``"spatialde"`` names SpatialDE2.

    Returns
    -------
    Method
        Its language, environment, GPU support, use of ``kmax`` and reference.

    Raises
    ------
    ValueError
        Unknown method name.

    Examples
    --------
    >>> m = kdb.get_method("cellcharter")
    >>> m.name, m.language, m.env, m.gpu, m.uses_kmax
    ('CellCharter', 'Python', 'py', True, True)
    """
    try:
        return _LOOKUP[_lookup_key(getattr(name, "name", name))]     # a Method record names itself
    except KeyError:
        raise ValueError(f"unknown method {name!r}. The methods are {', '.join(METHODS)}") from None


def list_methods(gpu_only=False):
    """Return the names of the methods.

    Parameters
    ----------
    gpu_only : bool
        ``True`` = only the methods that can run on a GPU.

    Returns
    -------
    list of str
        Method names, R methods first.

    Examples
    --------
    >>> kdb.list_methods()
    ['PRECAST', 'SC.MEB', 'BayesSpace', 'BNPSpace', 'DR.SC', 'iSC.MEB',
     'CellCharter', 'DeepST', 'SpaGCN', 'SpatialDE2']
    >>> kdb.list_methods(gpu_only=True)
    ['CellCharter', 'DeepST', 'SpatialDE2']
    """
    return [method.name for method in _METHODS if method.gpu or not gpu_only]
