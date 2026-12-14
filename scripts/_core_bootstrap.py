"""Make ``rva_calendar_core`` importable.

Order: ``RVA_CALENDAR_CORE_PATH``, an installed package, then a sibling
``rva-arts-hub`` checkout (also found from inside a linked git worktree).
"""

import importlib.util
import os
import sys
from pathlib import Path

ENV_VAR = "RVA_CALENDAR_CORE_PATH"
PACKAGE = "rva_calendar_core"
PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _has_core(path: Path) -> bool:
    return (path / PACKAGE / "__init__.py").is_file()


def _primary_root() -> Path | None:
    """Root of the main checkout when this one is a linked worktree."""
    marker = PROJECT_ROOT / ".git"
    if not marker.is_file():
        return None
    gitdir = (PROJECT_ROOT / marker.read_text().partition("gitdir:")[2].strip()).resolve()
    common = gitdir / "commondir"
    return (gitdir / common.read_text().strip()).resolve().parent if common.is_file() else None


def _bootstrap() -> None:
    override = os.environ.get(ENV_VAR)
    if override:
        path = Path(override).expanduser().resolve()
        if not _has_core(path):
            sys.exit(f"ERROR: {ENV_VAR}={override} does not contain {PACKAGE}/")
        sys.path.insert(0, str(path))
        return
    if importlib.util.find_spec(PACKAGE):
        return
    for root in (PROJECT_ROOT, _primary_root()):
        if root and _has_core(root.parent / "rva-arts-hub"):
            sys.path.insert(0, str(root.parent / "rva-arts-hub"))
            return
    sys.exit(f"ERROR: {PACKAGE} not found. Clone rva-arts-hub next to this repository "
             f"or set {ENV_VAR} to its path.")


_bootstrap()
