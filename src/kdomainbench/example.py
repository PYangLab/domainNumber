"""The example file of the tutorials."""
import hashlib
import os
import urllib.request
from pathlib import Path

# data/D3_151509_5k.h5ad at a fixed commit of the repository, so the address always gives this file
URL = ("https://raw.githubusercontent.com/PYangLab/domainNumber/"
       "42be71af7083f85614597499bc3654c3f8311176/data/D3_151509_5k.h5ad")
SHA256 = "a21d48fb6ed562c809acbb82a0438a2fe2bdb6636c8fa2627e478730f2f16a02"


def example_data(folder="data"):
    """Download the example file of the tutorials, DLPFC sample 151509.

    A cloned repository already has the file in ``data/``, and then nothing is downloaded. A
    file that is there is checked too.

    Parameters
    ----------
    folder : str or path
        Where the file goes. It is created when missing.

    Returns
    -------
    pathlib.Path
        ``<folder>/D3_151509_5k.h5ad`` (14 MB): 4,786 spots with the reference annotation in
        ``obs["clusters"]``.

    Raises
    ------
    ValueError
        The download, or the file already in ``folder``, is not the example file. Nothing is
        written.

    Examples
    --------
    >>> kdb.example_data()
    PosixPath('data/D3_151509_5k.h5ad')
    """
    path = Path(folder) / "D3_151509_5k.h5ad"
    if path.is_file():
        if hashlib.sha256(path.read_bytes()).hexdigest() != SHA256:
            raise ValueError(f"{path} is not the example file: its checksum differs. Delete it and call again")
        return path
    with urllib.request.urlopen(URL, timeout=60) as response:
        content = response.read()
    if hashlib.sha256(content).hexdigest() != SHA256:
        raise ValueError(f"the download from {URL} is not the example file: its checksum differs")
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_bytes(content)
    os.replace(part, path)                      # a cut-short write never stands as the example file
    return path
