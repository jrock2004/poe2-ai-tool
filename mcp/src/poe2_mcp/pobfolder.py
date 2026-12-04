"""Find the folder Path of Building 2 saves builds in, list the builds there, and read one. File system only
-- no network. Parsing a build is pob's job; this reads only the <Build> line and the active tree's version.

PoB2 saves to <Documents>\\Path of Building (PoE2)\\Builds, in any subfolders the player makes there (e.g. one
per patch). Documents is found as plannerfolder finds it, OneDrive included; OneDrive may keep a build
online-only, and reading it then downloads it first. Settings.xml beside Builds holds the player's PoB
account tokens: it's never read here.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any

POB_FOLDER = "Path of Building (PoE2)"
BUILDS_FOLDER = "Builds"
ROOT_TAG = "PathOfBuilding2"
SETTINGS_FILE = "settings.xml"  # PoB's own, with account tokens: never opened


def find_builds_folder(saved: str | None, documents: list[Path]) -> Path | None:
    """The saved builds folder while it's still there; else Path of Building (PoE2)\\Builds in the first of
    `documents` that has it; else None."""
    if saved and Path(saved).is_dir():
        return Path(saved)
    for folder in documents:
        builds = folder / POB_FOLDER / BUILDS_FOLDER
        if builds.is_dir():
            return builds
    return None


def accept_folder(path: str) -> Path:
    """The builds folder a player named: their "Path of Building (PoE2)" folder (its Builds is used), or the
    folder their builds are saved in (PoB can be pointed anywhere). Spaces and the quotes Explorer's "Copy
    as path" adds are stripped. A relative path or a folder that isn't there raises ValueError."""
    given = Path(path.strip().strip('"').strip())
    if given.is_absolute() and given.is_dir():
        if given.name.casefold() != POB_FOLDER.casefold():
            return given
        if (given / BUILDS_FOLDER).is_dir():  # never the PoB folder itself: Settings.xml is there
            return given / BUILDS_FOLDER
    raise ValueError(f"{given} isn't a folder. Name Documents\\{POB_FOLDER}, or the folder your builds are "
                     f"saved in, as a full path.")


def build_header(xml: str) -> dict[str, Any] | None:
    """What a build's file says about it without parsing it all: {className, ascendancy, level,
    treeVersion} (the active tree spec's version; PoB's own targetVersion isn't kept current). None when
    it isn't a PoB2 build. Pure."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None
    build = root.find("Build")
    if root.tag != ROOT_TAG or build is None:
        return None
    ascendancy = build.get("ascendClassName")
    level = build.get("level")
    return {
        "className": build.get("className"),
        "ascendancy": ascendancy if ascendancy and ascendancy != "None" else None,
        "level": int(level) if level and level.isdigit() else None,
        "treeVersion": _active_tree_version(root.find("Tree")),
    }


def _active_tree_version(tree: ET.Element | None) -> str | None:
    if tree is None:
        return None
    specs = tree.findall("Spec")
    active = tree.get("activeSpec")
    index = int(active) - 1 if active and active.isdigit() and 0 < int(active) <= len(specs) else 0
    return specs[index].get("treeVersion") if specs else None


def list_builds(folder: Path) -> list[dict[str, Any]]:
    """Every PoB2 build under folder, newest first: [{file (its path inside folder, "/"-separated), name,
    modified (local time), className, ascendancy, level, treeVersion}]. An .xml file that isn't a PoB2
    build is skipped; one that can't be read (e.g. online-only with no connection) is listed with `error`
    in place of the header. Settings.xml is never opened."""
    found = []
    for path in folder.rglob("*"):
        if path.suffix.casefold() != ".xml" or path.name.casefold() == SETTINGS_FILE or not path.is_file():
            continue
        entry: dict[str, Any] = {"file": path.relative_to(folder).as_posix(), "name": path.stem}
        try:
            mtime = path.stat().st_mtime
            xml = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as e:
            entry["error"] = str(e)
            found.append((0.0, entry))
            continue
        header = build_header(xml)
        if header is None:
            continue
        found.append((mtime, {**entry, "modified": _local(mtime), **header}))
    found.sort(key=lambda pair: (-pair[0], pair[1]["file"].casefold()))
    return [entry for _, entry in found]


def resolve_build(folder: Path, file: str) -> Path:
    """The build file `file` names: a path inside folder, as list_builds gives it. Anything absolute, outside
    folder, not .xml, or not there raises ValueError."""
    given = Path(file.strip().strip('"').strip())
    path = (folder / given).resolve()
    if (given.is_absolute() or given.suffix.casefold() != ".xml" or given.name.casefold() == SETTINGS_FILE
            or not path.is_relative_to(folder.resolve())):
        raise ValueError(f"{file!r} isn't a build in {folder}; pass a `file` that list_pob_builds gave.")
    if not path.is_file():
        raise ValueError(f"No build {file!r} in {folder}; list_pob_builds shows what's there.")
    return path


def read_build(folder: Path, file: str) -> tuple[str, str]:
    """A build's XML and when it was last saved (local time). ValueError for a file resolve_build refuses;
    OSError if it can't be read."""
    path = resolve_build(folder, file)
    return path.read_text(encoding="utf-8-sig"), _local(path.stat().st_mtime)


def _local(mtime: float) -> str:
    return datetime.fromtimestamp(mtime).isoformat(timespec="seconds")
