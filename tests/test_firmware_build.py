from collections.abc import Sequence
from pathlib import Path

import pytest

from firmware_build import FirmwareBuildError, build_arguments_for, rebuild_keyboard
from keyboard_definition import load_keyboard_definition
from keyboard_directory_factory import (
    SINGLE_PART_WITHOUT_SHIELD_DEFINITION,
    SPLIT_WITH_SHIELDS_DEFINITION,
    make_keyboard_directory,
)


class RecordingCommandRunner:
    def __init__(self, produces_firmware: bool = True) -> None:
        self.commands: list[tuple[list[str], Path]] = []
        self.produces_firmware = produces_firmware

    def run(self, arguments: Sequence[str], working_directory: Path) -> None:
        recorded_arguments = list(arguments)
        self.commands.append((recorded_arguments, working_directory))
        if recorded_arguments[:2] == ["west", "init"]:
            (working_directory / ".west").mkdir()
        if recorded_arguments[:2] == ["west", "build"] and self.produces_firmware:
            build_directory = recorded_arguments[recorded_arguments.index("-d") + 1]
            image_directory = working_directory / build_directory / "zephyr"
            image_directory.mkdir(parents=True, exist_ok=True)
            (image_directory / "zmk.uf2").write_text(f"image built in {build_directory}")

    def command_names(self) -> list[str]:
        return [" ".join(arguments[:2]) for arguments, _ in self.commands]


def test_build_arguments_pass_the_keyboard_files_and_shield(tmp_path: Path) -> None:
    keyboard = load_keyboard_definition(
        make_keyboard_directory(tmp_path, "example-split", SPLIT_WITH_SHIELDS_DEFINITION)
    )
    workspace_directory = tmp_path / "workspace"

    arguments = build_arguments_for(keyboard, keyboard.part_named("left"), workspace_directory)

    assert arguments == [
        "west",
        "build",
        "-p",
        "auto",
        "-s",
        "zmk/app",
        "-d",
        "build/left",
        "-b",
        "nice_nano_v2",
        "--",
        f"-DKEYMAP_FILE={keyboard.directory / 'keys.keymap'}",
        f"-DEXTRA_CONF_FILE={keyboard.directory / 'settings.conf'}",
        f"-DZephyr_DIR={workspace_directory / 'zephyr' / 'share' / 'zephyr-package' / 'cmake'}",
        "-DSHIELD=corne_left",
    ]


def test_build_arguments_omit_shield_when_the_part_has_none(tmp_path: Path) -> None:
    keyboard = load_keyboard_definition(
        make_keyboard_directory(tmp_path, "example-single", SINGLE_PART_WITHOUT_SHIELD_DEFINITION)
    )

    arguments = build_arguments_for(keyboard, keyboard.part_named("main"), tmp_path)

    assert not any(argument.startswith("-DSHIELD") for argument in arguments)


def test_first_rebuild_sets_up_the_workspace_then_builds_every_part(tmp_path: Path) -> None:
    keyboard = load_keyboard_definition(
        make_keyboard_directory(tmp_path, "example-split", SPLIT_WITH_SHIELDS_DEFINITION)
    )
    workspaces_directory = tmp_path / "workspaces"
    command_runner = RecordingCommandRunner()

    firmware_files = rebuild_keyboard(keyboard, workspaces_directory, command_runner)

    workspace_directory = workspaces_directory / "example-split"
    assert command_runner.command_names() == [
        "west init",
        "west update",
        "west build",
        "west build",
    ]
    assert all(directory == workspace_directory for _, directory in command_runner.commands)
    assert firmware_files == [
        workspace_directory / "firmware" / "left.uf2",
        workspace_directory / "firmware" / "right.uf2",
    ]
    assert firmware_files[0].read_text() == "image built in build/left"
    assert firmware_files[1].read_text() == "image built in build/right"


def test_rebuild_links_the_workspace_manifest_to_the_keyboard_manifest(tmp_path: Path) -> None:
    keyboard = load_keyboard_definition(
        make_keyboard_directory(tmp_path, "example-split", SPLIT_WITH_SHIELDS_DEFINITION)
    )
    workspaces_directory = tmp_path / "workspaces"

    rebuild_keyboard(keyboard, workspaces_directory, RecordingCommandRunner())

    manifest_link = workspaces_directory / "example-split" / "config" / "west.yml"
    assert manifest_link.is_symlink()
    assert manifest_link.resolve() == keyboard.west_manifest_file


def test_rebuild_repairs_a_manifest_link_left_pointing_at_a_moved_file(tmp_path: Path) -> None:
    keyboard = load_keyboard_definition(
        make_keyboard_directory(tmp_path, "example-split", SPLIT_WITH_SHIELDS_DEFINITION)
    )
    workspaces_directory = tmp_path / "workspaces"
    manifest_directory = workspaces_directory / "example-split" / "config"
    manifest_directory.mkdir(parents=True)
    (manifest_directory / "west.yml").symlink_to(tmp_path / "no-longer-exists.yml")

    rebuild_keyboard(keyboard, workspaces_directory, RecordingCommandRunner())

    assert (manifest_directory / "west.yml").resolve() == keyboard.west_manifest_file


def test_later_rebuild_with_an_unchanged_manifest_only_builds(tmp_path: Path) -> None:
    keyboard = load_keyboard_definition(
        make_keyboard_directory(tmp_path, "example-split", SPLIT_WITH_SHIELDS_DEFINITION)
    )
    workspaces_directory = tmp_path / "workspaces"
    rebuild_keyboard(keyboard, workspaces_directory, RecordingCommandRunner())
    second_command_runner = RecordingCommandRunner()

    rebuild_keyboard(keyboard, workspaces_directory, second_command_runner)

    assert second_command_runner.command_names() == ["west build", "west build"]


def test_rebuild_after_the_manifest_changed_fetches_before_building(tmp_path: Path) -> None:
    keyboard = load_keyboard_definition(
        make_keyboard_directory(tmp_path, "example-split", SPLIT_WITH_SHIELDS_DEFINITION)
    )
    workspaces_directory = tmp_path / "workspaces"
    rebuild_keyboard(keyboard, workspaces_directory, RecordingCommandRunner())
    keyboard.west_manifest_file.write_text("manifest: changed by hand\n")
    second_command_runner = RecordingCommandRunner()

    rebuild_keyboard(keyboard, workspaces_directory, second_command_runner)
    third_command_runner = RecordingCommandRunner()
    rebuild_keyboard(keyboard, workspaces_directory, third_command_runner)

    assert second_command_runner.command_names() == ["west update", "west build", "west build"]
    assert third_command_runner.command_names() == ["west build", "west build"]


def test_existing_workspace_that_was_never_recorded_fetches_once(tmp_path: Path) -> None:
    keyboard = load_keyboard_definition(
        make_keyboard_directory(tmp_path, "example-split", SPLIT_WITH_SHIELDS_DEFINITION)
    )
    workspaces_directory = tmp_path / "workspaces"
    (workspaces_directory / "example-split" / ".west").mkdir(parents=True)
    command_runner = RecordingCommandRunner()

    rebuild_keyboard(keyboard, workspaces_directory, command_runner)

    assert command_runner.command_names() == ["west update", "west build", "west build"]


def test_rebuild_fails_when_a_build_produces_no_image(tmp_path: Path) -> None:
    keyboard = load_keyboard_definition(
        make_keyboard_directory(tmp_path, "example-split", SPLIT_WITH_SHIELDS_DEFINITION)
    )

    with pytest.raises(FirmwareBuildError, match="left"):
        rebuild_keyboard(
            keyboard,
            tmp_path / "workspaces",
            RecordingCommandRunner(produces_firmware=False),
        )
