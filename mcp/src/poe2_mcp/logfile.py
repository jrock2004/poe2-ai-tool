"""Find the game's own log, Client.txt, and read its end. File system (and on Windows the registry) only --
no network. What the lines mean is gamelog's job.

The game writes <install>\\logs\\Client.txt. The standalone client records its install folder in the registry
(HKCU\\Software\\GrindingGearGames\\Path of Exile 2, InstallLocation -- the folder name varies, e.g. "Path of
Exile 2 - poe2_production"). Steam installs into a library's steamapps\\common\\Path of Exile 2 and lists its
libraries in <Steam>\\steamapps\\libraryfolders.vdf. Where the log lives on macOS isn't researched: a player
there names it. The game never trims the log, so only its end is read.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

LOG_NAME = "Client.txt"
LOGS_FOLDER = "logs"
STEAM_FOLDER = "Path of Exile 2"
MAX_BYTES = 32 * 1024 * 1024  # weeks of play; MapWatch reads 20-40 MB
_STANDALONE = Path(r"C:\Program Files (x86)\Grinding Gear Games") / "Path of Exile 2"
_STEAM_DEFAULT = Path(r"C:\Program Files (x86)\Steam")
_VDF_PATH = re.compile(r'"path"\s+"((?:[^"\\]|\\.)*)"')


def registry_install() -> Path | None:
    """The standalone client's install folder from the registry; None off Windows or when it isn't set."""
    return _registry_path(r"Software\GrindingGearGames\Path of Exile 2", "InstallLocation")


def steam_root() -> Path | None:
    """Steam's own folder from the registry; None off Windows or when Steam isn't installed."""
    return _registry_path(r"Software\Valve\Steam", "SteamPath")


def _registry_path(key: str, value: str) -> Path | None:
    if sys.platform != "win32":
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as opened:
            found, _ = winreg.QueryValueEx(opened, value)
    except OSError:
        return None
    return Path(found) if isinstance(found, str) and found.strip() else None


def parse_library_folders(vdf: str) -> list[Path]:
    """Every library path in Steam's libraryfolders.vdf, in order. Pure."""
    return [Path(re.sub(r"\\(.)", r"\1", match)) for match in _VDF_PATH.findall(vdf)]


def steam_libraries() -> list[Path]:
    """Steam's libraries: those its libraryfolders.vdf lists, else just Steam's own folder. None without Steam."""
    roots = [root for root in (steam_root(), _STEAM_DEFAULT if sys.platform == "win32" else None) if root]
    for root in roots:
        try:
            listed = parse_library_folders((root / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
        return listed or [root]
    return roots[:1]


def candidate_logs(install: Path | None, libraries: list[Path]) -> list[Path]:
    """Where the log may be, in order: the registered install, each Steam library, the usual standalone
    folder. Each listed once."""
    folders = ([install] if install else []) + [lib / "steamapps" / "common" / STEAM_FOLDER for lib in libraries]
    folders.append(_STANDALONE)
    logs: list[Path] = []
    for folder in folders:
        log = folder / LOGS_FOLDER / LOG_NAME
        if log not in logs:
            logs.append(log)
    return logs


def default_candidates() -> list[Path]:
    """candidate_logs for this machine: its registered install and its Steam libraries."""
    return candidate_logs(registry_install(), steam_libraries())


def find_log(saved: str | None, candidates: list[Path]) -> Path | None:
    """The saved log while it's still there; else the first candidate that is; else None."""
    for log in ([Path(saved)] if saved else []) + candidates:
        if log.is_file():
            return log
    return None


def accept_log(path: str) -> Path:
    """The log a player named: Client.txt itself, its logs folder, or the game folder above that. Spaces and
    the quotes Explorer's "Copy as path" adds are stripped; names match in any case. Anything else -- a
    relative path, a folder with no Client.txt -- raises ValueError."""
    given = Path(path.strip().strip('"').strip())
    if given.is_absolute():
        for log in (given, given / LOG_NAME, given / LOGS_FOLDER / LOG_NAME):
            if log.name.casefold() == LOG_NAME.casefold() and log.is_file():
                return log
    raise ValueError(f"No {LOG_NAME} at {given}. Name the game's install folder, the logs folder in it, "
                     f"or {LOG_NAME} itself, as a full path.")


def read_tail(path: Path, max_bytes: int = MAX_BYTES) -> tuple[list[str], bool]:
    """The log's lines, from at most its last `max_bytes`, and whether its start was cut off. A line cut in
    half at the start is dropped. Bytes that aren't UTF-8 are replaced, not refused."""
    with open(path, "rb") as f:
        size = f.seek(0, 2)
        cut = size > max_bytes
        f.seek(size - max_bytes - 1 if cut else 0)
        data = f.read()
    lines = data.decode("utf-8", errors="replace").splitlines()
    if cut:
        lines = lines[1:]  # the byte before the window, through the end of any half line
    return lines, cut
