"""Bind a recognition run to the actual toolkit, runtime and methodology files."""

from hashlib import sha256
import re

from .. import runs
from ..observations.registry import EDITION, REGISTER
from ..visual.adapters import digest


def methodology():
    register = REGISTER.read_bytes()
    content = register.decode("utf-8")
    header = re.search(r"^\*\*(Edition \d+) ·", content, re.M)
    if not header or header[1] != EDITION or EDITION != "Edition 5":
        raise ValueError("Expected the Edition 5 methodology register")
    linked = set(re.findall(r"\]\(([0-9][0-9]-[\w-]+\.md)(?:#[^)]*)?\)", content))
    if len(linked) != 14:
        raise ValueError("Missing Edition 5 methodology chapters")
    files = {REGISTER.name: sha256(register).hexdigest()}
    for name in linked:
        files[name] = sha256((REGISTER.parent / name).read_bytes()).hexdigest()
    return dict(edition=EDITION, files=len(files), sha256=digest(files))


def current():
    return dict(software_version=runs.software_version(), methodology=methodology())
