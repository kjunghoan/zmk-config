from collections.abc import Sequence
from pathlib import Path

import pytest

from keyboard_definition import KeyboardDefinition, load_keyboard_definition
from keyboard_directory_factory import SPLIT_WITH_SHIELDS_DEFINITION, make_keyboard_directory
from pin_status import ManifestPinStatus, NixpkgsPinStatus, PythonPackagePinStatus
from pin_upgrade import PinUpgradeError, upgrade_pins

WEST_MANIFEST_PINNED_TO_OLD_RELEASE = (
    "---\n"
    "manifest:\n"
    "  projects:\n"
    "    - name: zmk\n"
    "      remote: zmkfirmware\n"
    "      revision: v0.3\n"
    "      import: app/west.yml\n"
)


class RecordingCommandRunner:
    def __init__(self) -> None:
        self.commands: list[tuple[list[str], Path]] = []

    def run(self, arguments: Sequence[str], working_directory: Path) -> None:
        self.commands.append((list(arguments), working_directory))


def make_release_pinned_keyboard(tmp_path: Path, name: str) -> KeyboardDefinition:
    keyboard_directory = make_keyboard_directory(
        tmp_path / "config", name, SPLIT_WITH_SHIELDS_DEFINITION
    )
    (keyboard_directory / "west.yml").write_text(WEST_MANIFEST_PINNED_TO_OLD_RELEASE)
    return load_keyboard_definition(keyboard_directory)


def test_outdated_zmk_pin_is_rewritten_and_its_workspace_updated(tmp_path: Path) -> None:
    keyboard = make_release_pinned_keyboard(tmp_path, "example-split")
    workspaces_directory = tmp_path / "workspaces"
    (workspaces_directory / "example-split" / ".west").mkdir(parents=True)
    command_runner = RecordingCommandRunner()
    announcements: list[str] = []

    upgraded = upgrade_pins(
        [ManifestPinStatus(project_name="zmk", keyboard=keyboard, pinned="v0.3", latest="v0.4")],
        tmp_path,
        workspaces_directory,
        command_runner,
        announcements.append,
    )

    assert upgraded
    assert keyboard.west_manifest_file.read_text() == WEST_MANIFEST_PINNED_TO_OLD_RELEASE.replace(
        "revision: v0.3", "revision: v0.4"
    )
    assert command_runner.commands == [(["west", "update"], workspaces_directory / "example-split")]
    assert announcements[0] == "zmk for example-split: v0.3 -> v0.4"


def test_zmk_pin_without_a_workspace_is_rewritten_without_downloading(tmp_path: Path) -> None:
    keyboard = make_release_pinned_keyboard(tmp_path, "example-split")
    command_runner = RecordingCommandRunner()

    upgrade_pins(
        [ManifestPinStatus(project_name="zmk", keyboard=keyboard, pinned="v0.3", latest="v0.4")],
        tmp_path,
        tmp_path / "workspaces",
        command_runner,
        lambda _: None,
    )

    assert "revision: v0.4" in keyboard.west_manifest_file.read_text()
    assert command_runner.commands == []


def test_one_keyboard_is_upgraded_without_touching_another(tmp_path: Path) -> None:
    upgraded_keyboard = make_release_pinned_keyboard(tmp_path, "upgraded")
    untouched_keyboard = make_release_pinned_keyboard(tmp_path, "untouched")

    upgrade_pins(
        [
            ManifestPinStatus(
                project_name="zmk", keyboard=upgraded_keyboard, pinned="v0.3", latest="v0.4"
            )
        ],
        tmp_path,
        tmp_path / "workspaces",
        RecordingCommandRunner(),
        lambda _: None,
    )

    assert "revision: v0.4" in upgraded_keyboard.west_manifest_file.read_text()
    assert untouched_keyboard.west_manifest_file.read_text() == WEST_MANIFEST_PINNED_TO_OLD_RELEASE


def test_nixpkgs_and_python_packages_are_upgraded_with_their_own_tools(tmp_path: Path) -> None:
    command_runner = RecordingCommandRunner()

    upgrade_pins(
        [
            NixpkgsPinStatus(pinned="a" * 40, latest="b" * 40),
            PythonPackagePinStatus(package_name="packaging", pinned="26.3", latest="26.4"),
            PythonPackagePinStatus(package_name="pyyaml", pinned="6.0.3", latest="6.0.4"),
        ],
        tmp_path,
        tmp_path / "workspaces",
        command_runner,
        lambda _: None,
    )

    assert command_runner.commands == [
        (["nix", "flake", "update"], tmp_path),
        (["uv", "lock", "--upgrade"], tmp_path),
        (["uv", "sync", "--locked"], tmp_path),
    ]


def test_nothing_outdated_changes_nothing(tmp_path: Path) -> None:
    keyboard = make_release_pinned_keyboard(tmp_path, "example-split")
    command_runner = RecordingCommandRunner()
    announcements: list[str] = []

    upgraded = upgrade_pins(
        [
            ManifestPinStatus(project_name="zmk", keyboard=keyboard, pinned="v0.3", latest="v0.3"),
            NixpkgsPinStatus(pinned="a" * 40, latest="a" * 40),
        ],
        tmp_path,
        tmp_path / "workspaces",
        command_runner,
        announcements.append,
    )

    assert not upgraded
    assert command_runner.commands == []
    assert announcements == ["everything is up to date"]


def test_manifest_whose_revision_no_longer_matches_is_left_alone(tmp_path: Path) -> None:
    keyboard = make_release_pinned_keyboard(tmp_path, "example-split")

    with pytest.raises(PinUpgradeError, match="exactly one revision line"):
        upgrade_pins(
            [
                ManifestPinStatus(
                    project_name="zmk", keyboard=keyboard, pinned="v0.2", latest="v0.4"
                )
            ],
            tmp_path,
            tmp_path / "workspaces",
            RecordingCommandRunner(),
            lambda _: None,
        )

    assert keyboard.west_manifest_file.read_text() == WEST_MANIFEST_PINNED_TO_OLD_RELEASE


def test_two_pins_for_one_keyboard_are_both_rewritten_and_fetched_once(tmp_path: Path) -> None:
    keyboard = make_release_pinned_keyboard(tmp_path, "example-split")
    keyboard.west_manifest_file.write_text(
        WEST_MANIFEST_PINNED_TO_OLD_RELEASE
        + "    - name: board-definitions\n"
        + "      remote: boardvendor\n"
        + "      revision: "
        + "a" * 40
        + "\n"
    )
    workspaces_directory = tmp_path / "workspaces"
    (workspaces_directory / "example-split" / ".west").mkdir(parents=True)
    command_runner = RecordingCommandRunner()

    upgrade_pins(
        [
            ManifestPinStatus(project_name="zmk", keyboard=keyboard, pinned="v0.3", latest="v0.4"),
            ManifestPinStatus(
                project_name="board-definitions",
                keyboard=keyboard,
                pinned="a" * 40,
                latest="b" * 40,
            ),
        ],
        tmp_path,
        workspaces_directory,
        command_runner,
        lambda _: None,
    )

    manifest_text = keyboard.west_manifest_file.read_text()
    assert "revision: v0.4" in manifest_text
    assert "revision: " + "b" * 40 in manifest_text
    assert command_runner.commands == [(["west", "update"], workspaces_directory / "example-split")]
