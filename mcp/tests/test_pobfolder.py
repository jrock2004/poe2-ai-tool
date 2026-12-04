"""Unit tests for finding Path of Building 2's saved builds and reading one (no network; temp folders only).

PoB2 saves to <Documents>\\Path of Building (PoE2)\\Builds, in any subfolders the player makes. Settings.xml
beside Builds holds the player's PoB account tokens and is never opened.
"""
import os
from pathlib import Path

import pytest

from poe2_mcp.pobfolder import accept_folder, build_header, find_builds_folder, list_builds, read_build, resolve_build

POB = Path("Path of Building (PoE2)")


def _xml(level="28", class_name="Witch", ascendancy="Lich", active_spec="2", specs=("0_4", "0_5")) -> str:
    spec_xml = "".join(f'<Spec treeVersion="{v}" nodes=""/>' for v in specs)
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<PathOfBuilding2>'
            f'<Build level="{level}" targetVersion="0_1" className="{class_name}" ascendClassName="{ascendancy}"/>'
            f'<Tree activeSpec="{active_spec}">{spec_xml}</Tree></PathOfBuilding2>')


def _save(folder: Path, file: str, text: str, mtime: float | None = None) -> Path:
    path = folder / file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def _builds(documents: Path) -> Path:
    folder = documents / POB / "Builds"
    folder.mkdir(parents=True)
    return folder


# finding the folder

def test_it_finds_builds_in_the_first_documents_folder_that_has_them(tmp_path):
    first, second = tmp_path / "OneDrive" / "Documents", tmp_path / "Documents"
    first.mkdir(parents=True)
    builds = _builds(second)
    assert find_builds_folder(None, [first, second]) == builds


def test_a_saved_folder_wins_while_it_is_there(tmp_path):
    saved = tmp_path / "elsewhere"
    saved.mkdir()
    _builds(tmp_path / "Documents")
    assert find_builds_folder(str(saved), [tmp_path / "Documents"]) == saved


def test_a_saved_folder_that_is_gone_falls_back_to_documents(tmp_path):
    builds = _builds(tmp_path / "Documents")
    assert find_builds_folder(str(tmp_path / "gone"), [tmp_path / "Documents"]) == builds


def test_no_builds_folder_is_none(tmp_path):
    (tmp_path / "Documents" / POB).mkdir(parents=True)  # PoB installed, nothing saved yet
    assert find_builds_folder(None, [tmp_path / "Documents"]) is None


def test_the_pob_folder_named_means_its_builds(tmp_path):
    builds = _builds(tmp_path)
    assert accept_folder(f'  "{tmp_path / POB}" ') == builds


def test_another_folder_named_is_taken_as_it_is(tmp_path):
    # PoB can save builds anywhere.
    custom = tmp_path / "My PoB builds"
    custom.mkdir()
    assert accept_folder(str(custom)) == custom


def test_the_pob_folder_without_builds_is_refused(tmp_path):
    # Its Settings.xml must never be listed or read.
    (tmp_path / POB).mkdir()
    with pytest.raises(ValueError):
        accept_folder(str(tmp_path / POB))


@pytest.mark.parametrize("path", ["Builds", "C:/does/not/exist", ""])
def test_a_relative_or_missing_folder_is_refused(path):
    with pytest.raises(ValueError):
        accept_folder(path)


# the header

def test_the_header_names_class_ascendancy_level_and_the_active_trees_version():
    assert build_header(_xml()) == {"className": "Witch", "ascendancy": "Lich", "level": 28, "treeVersion": "0_5"}


def test_no_ascendancy_is_none_not_the_string():
    assert build_header(_xml(ascendancy="None"))["ascendancy"] is None


def test_an_active_spec_out_of_range_falls_back_to_the_first():
    assert build_header(_xml(active_spec="9"))["treeVersion"] == "0_4"


def test_no_tree_has_no_tree_version():
    xml = '<PathOfBuilding2><Build level="1" className="Monk" ascendClassName="None"/></PathOfBuilding2>'
    assert build_header(xml) == {"className": "Monk", "ascendancy": None, "level": 1, "treeVersion": None}


@pytest.mark.parametrize("xml", ["not xml", "<PathOfBuilding><Build/></PathOfBuilding>", "<PathOfBuilding2/>"])
def test_what_isnt_a_pob2_build_has_no_header(xml):
    # PoE1's PoB writes <PathOfBuilding>; neither is a build without <Build>.
    assert build_header(xml) is None


# listing

def test_builds_are_listed_newest_first_from_every_subfolder(tmp_path):
    _save(tmp_path, "0.4.0/Lich Leveling.xml", _xml(level="40"), mtime=1_000_000)
    _save(tmp_path, "0.5.5/Ice Shot Deadeye.xml", _xml(class_name="Ranger", ascendancy="Deadeye"), mtime=3_000_000)
    _save(tmp_path, "Frost Mage.xml", _xml(), mtime=2_000_000)
    builds = list_builds(tmp_path)
    assert [b["file"] for b in builds] == ["0.5.5/Ice Shot Deadeye.xml", "Frost Mage.xml", "0.4.0/Lich Leveling.xml"]
    assert builds[0]["name"] == "Ice Shot Deadeye"
    assert builds[0]["ascendancy"] == "Deadeye"
    assert builds[2]["level"] == 40
    assert builds[0]["modified"].startswith("1970-02-")  # local time, ISO, to the second


def test_files_that_arent_pob2_builds_are_skipped(tmp_path):
    _save(tmp_path, "notes.txt", "hi")
    _save(tmp_path, "other.xml", "<Something/>")
    _save(tmp_path, "build.xml", _xml())
    assert [b["file"] for b in list_builds(tmp_path)] == ["build.xml"]


def test_a_settings_file_is_never_opened(tmp_path, monkeypatch):
    _save(tmp_path, "Settings.xml", "<PathOfBuilding2><Accounts lastToken='secret'/></PathOfBuilding2>")
    opened = []
    real = Path.read_text
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: opened.append(self.name) or real(self, *a, **k))
    assert list_builds(tmp_path) == []
    assert opened == []


def test_a_file_that_cant_be_read_is_listed_with_its_error(tmp_path, monkeypatch):
    # e.g. OneDrive online-only with no connection.
    _save(tmp_path, "online only.xml", _xml())
    def refuse(self, *a, **k):
        raise OSError("The cloud file provider is not running")
    monkeypatch.setattr(Path, "read_text", refuse)
    [entry] = list_builds(tmp_path)
    assert entry["file"] == "online only.xml"
    assert "cloud file provider" in entry["error"]
    assert "className" not in entry


def test_an_empty_folder_has_no_builds(tmp_path):
    assert list_builds(tmp_path) == []


# reading one

def test_a_listed_build_reads_back_with_its_saved_time(tmp_path):
    _save(tmp_path, "0.5.5/Lich.xml", _xml(), mtime=2_000_000)
    xml, modified = read_build(tmp_path, "0.5.5/Lich.xml")
    assert build_header(xml)["ascendancy"] == "Lich"
    assert modified.startswith("1970-01-")


@pytest.mark.skipif(os.sep != "\\", reason="a backslash is a separator only on Windows")
def test_a_backslash_path_reads_too(tmp_path):
    _save(tmp_path, "0.5.5/Lich.xml", _xml())
    assert resolve_build(tmp_path, "0.5.5\\Lich.xml") == (tmp_path / "0.5.5" / "Lich.xml").resolve()


@pytest.mark.parametrize("file", ["../Settings.xml", "../outside.xml", "Settings.xml", "notes.txt", "missing.xml"])
def test_a_file_outside_the_folder_or_not_a_build_is_refused(tmp_path, file):
    builds = tmp_path / "Builds"
    _save(builds, "notes.txt", "hi")
    _save(builds, "Settings.xml", "<PathOfBuilding2/>")
    _save(tmp_path, "Settings.xml", "<PathOfBuilding2/>")
    _save(tmp_path, "outside.xml", _xml())
    with pytest.raises(ValueError):
        read_build(builds, file)


def test_an_absolute_path_is_refused_even_inside_the_folder(tmp_path):
    path = _save(tmp_path, "Lich.xml", _xml())
    with pytest.raises(ValueError):
        resolve_build(tmp_path, str(path))
