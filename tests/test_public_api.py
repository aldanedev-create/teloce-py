"""Public API snapshot.

The cleanup in this branch touches every module, mostly through autofixes that
delete "unused" imports. In a package ``__init__`` an import is frequently not
unused at all: it *is* the public API. Nothing else in the suite would notice if
one of those disappeared, because the tests import the submodule directly.

So this test records the public surface of every module under ``teloce`` and
fails when it changes. The snapshot was taken before any cleanup commit, which
makes it a regression guard rather than a description of the current state.

Regenerate deliberately with::

    TELOCE_UPDATE_API_SNAPSHOT=1 python -m pytest tests/test_public_api.py

and read the diff before committing it.
"""

from __future__ import annotations

import importlib
import json
import os
import pkgutil
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

import teloce

SNAPSHOT_PATH = Path(__file__).with_name("public_api.json")
UPDATE = os.environ.get("TELOCE_UPDATE_API_SNAPSHOT") == "1"


def discover_modules() -> list[str]:
    """Every importable module under ``teloce``, in a stable order."""
    names = [teloce.__name__]
    for info in pkgutil.walk_packages(teloce.__path__, prefix=f"{teloce.__name__}."):
        names.append(info.name)
    return sorted(set(names))


def public_surface(module: Any) -> list[str]:
    """The names a consumer may rely on.

    ``__all__`` wins when the module declares one, because that is the contract
    the author chose. Otherwise: names defined in this module, plus submodules of
    ``teloce``. Names that are merely imported modules or stdlib helpers
    (``import sys``, ``import asyncio``) are deliberately excluded -- they are
    implementation detail and a cleanup is allowed to drop them.
    """
    declared = getattr(module, "__all__", None)
    if declared is not None:
        return sorted(declared)

    names: list[str] = []
    for name, value in vars(module).items():
        if name.startswith("_"):
            continue
        if isinstance(value, ModuleType):
            if value.__name__.startswith("teloce."):
                names.append(name)
            continue
        if getattr(value, "__module__", None) == module.__name__:
            names.append(name)
    return sorted(names)


def collect() -> dict[str, list[str]]:
    # Import everything first: importing a submodule binds it as an attribute of
    # its parent package, so collecting during the walk would make the result
    # depend on walk order.
    modules = {name: importlib.import_module(name) for name in discover_modules()}
    return {name: public_surface(module) for name, module in modules.items()}


def test_public_api_is_unchanged() -> None:
    surface = collect()

    if UPDATE:
        SNAPSHOT_PATH.write_text(
            json.dumps(surface, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        pytest.skip(f"snapshot rewritten at {SNAPSHOT_PATH}")

    assert SNAPSHOT_PATH.exists(), (
        f"missing {SNAPSHOT_PATH.name}; generate it with "
        "TELOCE_UPDATE_API_SNAPSHOT=1 python -m pytest tests/test_public_api.py"
    )
    expected: dict[str, list[str]] = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))

    missing_modules = sorted(set(expected) - set(surface))
    added_modules = sorted(set(surface) - set(expected))
    assert not missing_modules, f"modules disappeared from the package: {missing_modules}"
    assert not added_modules, (
        f"new public modules appeared: {added_modules}. If intended, regenerate the "
        "snapshot; otherwise something is being imported that should not be."
    )

    problems: list[str] = []
    for name in sorted(expected):
        before, after = set(expected[name]), set(surface[name])
        if before - after:
            problems.append(f"{name}: lost {sorted(before - after)}")
        if after - before:
            problems.append(f"{name}: gained {sorted(after - before)}")
    assert not problems, "public API changed:\n  " + "\n  ".join(problems)
