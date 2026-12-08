"""Unit tests for finding and reading the game's log, Client.txt (temp folders only; the registry is faked).

The game keeps it at <install>\\logs\\Client.txt. The standalone client records its install folder in the
registry (HKCU\\Software\\GrindingGearGames\\Path of Exile 2, InstallLocation -- on the machine checked,
"...\\Grinding Gear Games\\Path of Exile 2 - poe2_production\\"); Steam installs it under a library's
steamapps\\common\\Path of Exile 2, and lists its libraries in steamapps\\libraryfolders.vdf. The game never
trims the log, so it can run to gigabytes: only its end is read.
"""
from pathlib import Path

import pytest

from poe2_mcp import logfile
from poe2_mcp.logfile import accept_log, candidate_logs, find_log, parse_library_folders, read_tail

VDF = r'''"libraryfolders"
{
	"0"
	{
		"path"		"C:\\Program Files (x86)\\Steam"
		"label"		""
		"apps"
		{
			"228980"		"0"
		}
	}
	"1"
	{
		"path"		"D:\\SteamLibrary"
		"apps"
		{
			"2694490"		"0"
		}
	}
}
'''


def _log(folder: Path, text: str = "") -> Path:
    log = folder / "logs" / "Client.txt"
    log.parent.mkdir(parents=True)
    log.write_bytes(text.encode("utf-8"))  # as given: write_text would turn \n into \r\n on Windows
    return log


def test_steams_library_list_gives_every_library_path():
    assert parse_library_folders(VDF) == [Path(r"C:\Program Files (x86)\Steam"), Path(r"D:\SteamLibrary")]


def test_a_library_list_without_paths_gives_none():
    assert parse_library_folders("") == [] and parse_library_folders('"libraryfolders" { }') == []


def test_candidates_are_the_installed_folder_then_each_steam_library_then_the_usual_place(tmp_path):
    install = tmp_path / "GGG" / "Path of Exile 2 - poe2_production"
    libraries = [tmp_path / "Steam", tmp_path / "D"]
    assert candidate_logs(install, libraries)[:3] == [
        install / "logs" / "Client.txt",
        tmp_path / "Steam" / "steamapps" / "common" / "Path of Exile 2" / "logs" / "Client.txt",
        tmp_path / "D" / "steamapps" / "common" / "Path of Exile 2" / "logs" / "Client.txt",
    ]
    # A Windows path: on macOS and Linux its backslashes aren't separators, so compare it whole, not by parts.
    standalone = Path(r"C:\Program Files (x86)\Grinding Gear Games") / "Path of Exile 2"
    assert candidate_logs(None, [])[-1] == standalone / "logs" / "Client.txt"


def test_the_first_candidate_that_is_there_is_the_log(tmp_path):
    log = _log(tmp_path / "b")
    assert find_log(None, [tmp_path / "a" / "logs" / "Client.txt", log, _log(tmp_path / "c")]) == log


def test_a_saved_log_wins_while_it_is_still_there(tmp_path):
    saved, other = _log(tmp_path / "saved"), _log(tmp_path / "other")
    assert find_log(str(saved), [other]) == saved


def test_a_saved_log_that_is_gone_falls_back_to_the_search(tmp_path):
    other = _log(tmp_path / "other")
    assert find_log(str(tmp_path / "gone" / "logs" / "Client.txt"), [other]) == other


def test_with_no_log_anywhere_nothing_is_found(tmp_path):
    assert find_log(None, [tmp_path / "logs" / "Client.txt"]) is None


@pytest.mark.parametrize("named", ["", "logs", "logs/Client.txt", "logs/client.TXT"])
def test_the_player_may_name_the_game_folder_its_logs_folder_or_the_log(tmp_path, named):
    log = _log(tmp_path / "Path of Exile 2")
    assert accept_log(f' "{tmp_path / "Path of Exile 2" / named}" ').samefile(log)


@pytest.mark.parametrize("named", ["Path of Exile 2", "Path of Exile 2/logs/LatestClient.txt", "elsewhere"])
def test_anything_else_is_refused(tmp_path, named):
    (tmp_path / "Path of Exile 2" / "logs").mkdir(parents=True)  # no Client.txt in it yet
    (tmp_path / "Path of Exile 2" / "logs" / "LatestClient.txt").write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="Client.txt"):
        accept_log(str(tmp_path / named))


def test_a_relative_path_is_refused_even_when_it_resolves(monkeypatch, tmp_path):
    _log(tmp_path / "game")
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="Client.txt"):
        accept_log("game")


def test_a_small_log_is_read_whole(tmp_path):
    log = _log(tmp_path, "one\ntwo\r\nthree")
    assert read_tail(log, max_bytes=1000) == (["one", "two", "three"], False)


def test_a_big_log_is_read_from_its_end_without_the_line_cut_in_half(tmp_path):
    log = _log(tmp_path, "first line\nsecond line\nthird line\n")
    assert read_tail(log, max_bytes=16) == (["third line"], True)


def test_bytes_that_are_not_utf8_do_not_stop_the_read(tmp_path):
    log = tmp_path / "Client.txt"
    log.write_bytes(b"caf\xe9\nok\n")
    assert read_tail(log)[0] == ["caf\ufffd", "ok"]


def test_off_windows_there_is_no_registry_to_ask(monkeypatch):
    monkeypatch.setattr(logfile.sys, "platform", "darwin")
    assert logfile.registry_install() is None and logfile.steam_root() is None
