import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from keyboard_definition import KeyboardDefinition, load_keyboard_definition
from keyboard_directory_factory import SPLIT_WITH_SHIELDS_DEFINITION, make_keyboard_directory
from pin_status import (
    ManifestPinStatus,
    NixpkgsPinStatus,
    PinStatusError,
    PythonPackagePinStatus,
    collect_pin_statuses,
    describe,
    manifest_pin_statuses,
    nixpkgs_pin_status,
    python_package_pin_statuses,
)

PINNED_COMMIT = "1111111111111111111111111111111111111111"
NEWER_COMMIT = "2222222222222222222222222222222222222222"
ZMK_REPOSITORY_URL = "https://example.invalid/zmkfirmware/zmk"
BOARD_REPOSITORY_URL = "https://example.invalid/boardvendor/board-definitions"
NIXPKGS_REPOSITORY_URL = "https://github.com/nixos/nixpkgs"

RELEASE_TAG_LISTING = (
    "aaa\trefs/tags/v0.3\n"
    "bbb\trefs/tags/v0.3.0\n"
    "ccc\trefs/tags/v0.9\n"
    "ddd\trefs/tags/v0.10\n"
    "eee\trefs/tags/v0.10.1\n"
    "fff\trefs/tags/not-a-release\n"
)


class ScriptedOutputReader:
    def __init__(self, outputs_by_command: dict[tuple[str, ...], str]) -> None:
        self.outputs_by_command = outputs_by_command
        self.commands: list[tuple[str, ...]] = []

    def read_output(self, arguments: Sequence[str], working_directory: Path) -> str:
        command = tuple(arguments)
        self.commands.append(command)
        return self.outputs_by_command[command]


def west_manifest_with_zmk_revision(revision: str) -> str:
    return (
        "---\n"
        "manifest:\n"
        "  remotes:\n"
        "    - name: zmkfirmware\n"
        "      url-base: https://example.invalid/zmkfirmware\n"
        "  projects:\n"
        "    - name: zmk\n"
        "      remote: zmkfirmware\n"
        f"      revision: {revision}\n"
        "      import: app/west.yml\n"
        "  self:\n"
        "    path: config\n"
    )


WEST_MANIFEST_WITH_ZMK_AND_BOARD_DEFINITIONS = (
    "---\n"
    "manifest:\n"
    "  remotes:\n"
    "    - name: zmkfirmware\n"
    "      url-base: https://example.invalid/zmkfirmware\n"
    "    - name: boardvendor\n"
    "      url-base: https://example.invalid/boardvendor\n"
    "  projects:\n"
    "    - name: zmk\n"
    "      remote: zmkfirmware\n"
    "      revision: v0.3\n"
    "      import: app/west.yml\n"
    "    - name: board-definitions\n"
    "      remote: boardvendor\n"
    f"      revision: {PINNED_COMMIT}\n"
    "      path: modules/boards/board-definitions\n"
    "  self:\n"
    "    path: config\n"
)


def make_keyboard_with_manifest(tmp_path: Path, name: str, manifest: str) -> KeyboardDefinition:
    keyboard_directory = make_keyboard_directory(tmp_path, name, SPLIT_WITH_SHIELDS_DEFINITION)
    (keyboard_directory / "west.yml").write_text(manifest)
    return load_keyboard_definition(keyboard_directory)


def write_flake_lock(repository_directory: Path, locked_commit: str) -> None:
    (repository_directory / "flake.lock").write_text(
        json.dumps(
            {
                "nodes": {
                    "nixpkgs": {
                        "locked": {"rev": locked_commit},
                        "original": {"owner": "nixos", "repo": "nixpkgs", "ref": "nixos-unstable"},
                    }
                }
            }
        )
    )


def release_tag_command(repository_url: str) -> tuple[str, ...]:
    return ("git", "ls-remote", "--tags", "--refs", repository_url)


def default_branch_command(repository_url: str) -> tuple[str, ...]:
    return ("git", "ls-remote", repository_url, "HEAD")


def nixpkgs_branch_command() -> tuple[str, ...]:
    return ("git", "ls-remote", NIXPKGS_REPOSITORY_URL, "refs/heads/nixos-unstable")


def test_release_pin_is_compared_with_the_numerically_newest_release_tag(tmp_path: Path) -> None:
    keyboard = make_keyboard_with_manifest(
        tmp_path, "release-pinned", west_manifest_with_zmk_revision("v0.3")
    )
    output_reader = ScriptedOutputReader(
        {release_tag_command(ZMK_REPOSITORY_URL): RELEASE_TAG_LISTING}
    )

    statuses = manifest_pin_statuses(keyboard, output_reader, tmp_path)

    assert statuses == [
        ManifestPinStatus(keyboard=keyboard, project_name="zmk", pinned="v0.3", latest="v0.10")
    ]
    assert describe(statuses[0]) == "zmk for release-pinned: v0.3 -> v0.10"


def test_release_pin_on_the_newest_release_is_up_to_date(tmp_path: Path) -> None:
    keyboard = make_keyboard_with_manifest(
        tmp_path, "release-pinned", west_manifest_with_zmk_revision("v0.10")
    )
    output_reader = ScriptedOutputReader(
        {release_tag_command(ZMK_REPOSITORY_URL): RELEASE_TAG_LISTING}
    )

    statuses = manifest_pin_statuses(keyboard, output_reader, tmp_path)

    assert describe(statuses[0]) == "zmk for release-pinned: up to date (v0.10)"


def test_commit_pin_is_compared_with_the_head_of_the_default_branch(tmp_path: Path) -> None:
    keyboard = make_keyboard_with_manifest(
        tmp_path, "commit-pinned", west_manifest_with_zmk_revision(PINNED_COMMIT)
    )
    output_reader = ScriptedOutputReader(
        {default_branch_command(ZMK_REPOSITORY_URL): f"{NEWER_COMMIT}\tHEAD\n"}
    )

    statuses = manifest_pin_statuses(keyboard, output_reader, tmp_path)

    assert statuses == [
        ManifestPinStatus(
            keyboard=keyboard, project_name="zmk", pinned=PINNED_COMMIT, latest=NEWER_COMMIT
        )
    ]
    assert describe(statuses[0]) == "zmk for commit-pinned: 111111111111 -> 222222222222"


def test_every_project_in_the_manifest_gets_its_own_status(tmp_path: Path) -> None:
    keyboard = make_keyboard_with_manifest(
        tmp_path, "with-board-definitions", WEST_MANIFEST_WITH_ZMK_AND_BOARD_DEFINITIONS
    )
    output_reader = ScriptedOutputReader(
        {
            release_tag_command(ZMK_REPOSITORY_URL): RELEASE_TAG_LISTING,
            default_branch_command(BOARD_REPOSITORY_URL): f"{NEWER_COMMIT}\tHEAD\n",
        }
    )

    statuses = manifest_pin_statuses(keyboard, output_reader, tmp_path)

    assert [describe(status) for status in statuses] == [
        "zmk for with-board-definitions: v0.3 -> v0.10",
        "board-definitions for with-board-definitions: 111111111111 -> 222222222222",
    ]


def test_manifest_without_projects_is_rejected(tmp_path: Path) -> None:
    keyboard = make_keyboard_with_manifest(
        tmp_path, "broken", "manifest:\n  remotes: []\n  projects: []\n"
    )

    with pytest.raises(PinStatusError, match="lists no projects"):
        manifest_pin_statuses(keyboard, ScriptedOutputReader({}), tmp_path)


def test_repository_without_release_tags_is_rejected(tmp_path: Path) -> None:
    keyboard = make_keyboard_with_manifest(
        tmp_path, "release-pinned", west_manifest_with_zmk_revision("v0.3")
    )
    output_reader = ScriptedOutputReader(
        {release_tag_command(ZMK_REPOSITORY_URL): "fff\trefs/tags/not-a-release\n"}
    )

    with pytest.raises(PinStatusError, match="no release tags"):
        manifest_pin_statuses(keyboard, output_reader, tmp_path)


def test_nixpkgs_pin_is_compared_with_the_branch_named_in_the_lock_file(tmp_path: Path) -> None:
    write_flake_lock(tmp_path, PINNED_COMMIT)
    output_reader = ScriptedOutputReader(
        {nixpkgs_branch_command(): f"{NEWER_COMMIT}\trefs/heads/nixos-unstable\n"}
    )

    status = nixpkgs_pin_status(tmp_path, output_reader)

    assert status == NixpkgsPinStatus(pinned=PINNED_COMMIT, latest=NEWER_COMMIT)
    assert describe(status) == "nixpkgs: 111111111111 -> 222222222222"


def test_python_package_updates_are_read_from_the_dry_run(tmp_path: Path) -> None:
    output_reader = ScriptedOutputReader(
        {
            ("uv", "lock", "--upgrade", "--dry-run"): (
                "Resolved 23 packages in 102ms\n"
                "Update packaging v26.3 -> v26.4\n"
                "Update pyyaml v6.0.3 -> v6.0.4\n"
            )
        }
    )

    statuses = python_package_pin_statuses(tmp_path, output_reader)

    assert statuses == [
        PythonPackagePinStatus(package_name="packaging", pinned="26.3", latest="26.4"),
        PythonPackagePinStatus(package_name="pyyaml", pinned="6.0.3", latest="6.0.4"),
    ]
    assert describe(statuses[0]) == "python package packaging: 26.3 -> 26.4"


def test_no_python_package_updates_gives_no_statuses(tmp_path: Path) -> None:
    output_reader = ScriptedOutputReader(
        {("uv", "lock", "--upgrade", "--dry-run"): "Resolved 23 packages in 102ms\n"}
    )

    assert python_package_pin_statuses(tmp_path, output_reader) == []


def test_every_keyboard_then_nixpkgs_then_python_packages_are_collected(tmp_path: Path) -> None:
    release_pinned = make_keyboard_with_manifest(
        tmp_path / "config", "release-pinned", west_manifest_with_zmk_revision("v0.3")
    )
    commit_pinned = make_keyboard_with_manifest(
        tmp_path / "config", "commit-pinned", west_manifest_with_zmk_revision(PINNED_COMMIT)
    )
    write_flake_lock(tmp_path, PINNED_COMMIT)
    output_reader = ScriptedOutputReader(
        {
            release_tag_command(ZMK_REPOSITORY_URL): RELEASE_TAG_LISTING,
            default_branch_command(ZMK_REPOSITORY_URL): f"{PINNED_COMMIT}\tHEAD\n",
            nixpkgs_branch_command(): f"{PINNED_COMMIT}\trefs/heads/nixos-unstable\n",
            ("uv", "lock", "--upgrade", "--dry-run"): "Update packaging v26.3 -> v26.4\n",
        }
    )

    statuses = collect_pin_statuses(tmp_path, [release_pinned, commit_pinned], output_reader)

    assert [describe(status) for status in statuses] == [
        "zmk for release-pinned: v0.3 -> v0.10",
        "zmk for commit-pinned: up to date (111111111111)",
        "nixpkgs: up to date (111111111111)",
        "python package packaging: 26.3 -> 26.4",
    ]
