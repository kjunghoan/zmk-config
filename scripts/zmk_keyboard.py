import argparse
import os
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path

from command_runner import CommandOutputReader, CommandRunner, SubprocessCommandRunner
from firmware_build import firmware_file_for, rebuild_keyboard, workspace_directory_for
from firmware_flash import FlashTiming, flash_keyboard
from keyboard_definition import discover_keyboard_directories, load_keyboard_definition
from pin_status import (
    PinStatus,
    PythonPackagePinStatus,
    collect_pin_statuses,
    describe,
    manifest_pin_statuses,
    nixpkgs_pin_status,
    python_package_pin_statuses,
)
from pin_upgrade import upgrade_pins
from tool_errors import ToolError

WORKSPACES_DIRECTORY_NAME = ".zmk-workspaces"
CONFIG_DIRECTORY_NAME = "config"
PYTHON_UPGRADE_TARGET = "python"
NIXPKGS_UPGRADE_TARGET = "nixpkgs"
BOOTLOADER_MOUNT_DIRECTORY_VARIABLE = "ZMK_BOOTLOADER_MOUNT_DIRECTORY"


class MissingEnvironmentError(ToolError):
    pass


def run_rebuild(
    keyboard_directory: Path,
    repository_directory: Path,
    command_runner: CommandRunner,
) -> None:
    keyboard = load_keyboard_definition(keyboard_directory)
    firmware_files = rebuild_keyboard(
        keyboard,
        repository_directory / WORKSPACES_DIRECTORY_NAME,
        command_runner,
    )
    for firmware_file in firmware_files:
        print(f"built {firmware_file}")


def run_apply(
    keyboard_directory: Path,
    part_name: str | None,
    repository_directory: Path,
    environment: Mapping[str, str],
) -> None:
    mount_directory = environment.get(BOOTLOADER_MOUNT_DIRECTORY_VARIABLE)
    if not mount_directory:
        raise MissingEnvironmentError(
            f"{BOOTLOADER_MOUNT_DIRECTORY_VARIABLE} is not set,"
            " set it in .envrc.local, see .envrc.local.example"
        )

    keyboard = load_keyboard_definition(keyboard_directory)
    parts = keyboard.parts if part_name is None else (keyboard.part_named(part_name),)
    workspace_directory = workspace_directory_for(
        keyboard, repository_directory / WORKSPACES_DIRECTORY_NAME
    )
    flash_keyboard(
        keyboard,
        parts,
        lambda part: firmware_file_for(workspace_directory, part),
        Path(mount_directory),
        FlashTiming(sleep=time.sleep, monotonic_seconds=time.monotonic),
        print,
    )


def collect_all_pin_statuses(
    repository_directory: Path,
    output_reader: CommandOutputReader,
) -> list[PinStatus]:
    keyboards = [
        load_keyboard_definition(keyboard_directory)
        for keyboard_directory in discover_keyboard_directories(
            repository_directory / CONFIG_DIRECTORY_NAME
        )
    ]
    return collect_pin_statuses(repository_directory, keyboards, output_reader)


def run_update(repository_directory: Path, output_reader: CommandOutputReader) -> None:
    statuses = collect_all_pin_statuses(repository_directory, output_reader)
    for status in statuses:
        print(describe(status))
    if not any(isinstance(status, PythonPackagePinStatus) for status in statuses):
        print("python packages: up to date")


def pin_statuses_for_upgrade_target(
    upgrade_target: str | None,
    repository_directory: Path,
    output_reader: CommandOutputReader,
) -> list[PinStatus]:
    if upgrade_target is None:
        return collect_all_pin_statuses(repository_directory, output_reader)
    if upgrade_target == PYTHON_UPGRADE_TARGET:
        return list(python_package_pin_statuses(repository_directory, output_reader))
    if upgrade_target == NIXPKGS_UPGRADE_TARGET:
        return [nixpkgs_pin_status(repository_directory, output_reader)]
    keyboard = load_keyboard_definition(Path(upgrade_target))
    return list(manifest_pin_statuses(keyboard, output_reader, repository_directory))


def run_upgrade(
    upgrade_target: str | None,
    repository_directory: Path,
    command_runner: SubprocessCommandRunner,
) -> None:
    upgrade_pins(
        pin_statuses_for_upgrade_target(upgrade_target, repository_directory, command_runner),
        repository_directory,
        repository_directory / WORKSPACES_DIRECTORY_NAME,
        command_runner,
        print,
    )


def main(arguments: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog="zmk_keyboard")
    subcommands = parser.add_subparsers(dest="command", required=True)
    rebuild_parser = subcommands.add_parser("rebuild")
    rebuild_parser.add_argument("keyboard_directory", type=Path)
    apply_parser = subcommands.add_parser("apply")
    apply_parser.add_argument("keyboard_directory", type=Path)
    apply_parser.add_argument("part_name", nargs="?")
    subcommands.add_parser("update")
    upgrade_parser = subcommands.add_parser("upgrade")
    upgrade_parser.add_argument("upgrade_target", nargs="?")
    parsed = parser.parse_args(arguments)

    repository_directory = Path(__file__).resolve().parent.parent
    command_runner = SubprocessCommandRunner()

    try:
        if parsed.command == "rebuild":
            run_rebuild(parsed.keyboard_directory, repository_directory, command_runner)
        elif parsed.command == "apply":
            run_apply(parsed.keyboard_directory, parsed.part_name, repository_directory, os.environ)
        elif parsed.command == "update":
            run_update(repository_directory, command_runner)
        elif parsed.command == "upgrade":
            run_upgrade(parsed.upgrade_target, repository_directory, command_runner)
    except ToolError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
