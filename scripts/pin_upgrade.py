import re
from collections.abc import Callable, Sequence
from pathlib import Path

from command_runner import CommandRunner
from firmware_build import synchronize_workspace, workspace_directory_for
from keyboard_definition import KeyboardDefinition
from pin_status import (
    ManifestPinStatus,
    NixpkgsPinStatus,
    PinStatus,
    PythonPackagePinStatus,
    describe,
    is_current,
)
from tool_errors import ToolError


class PinUpgradeError(ToolError):
    pass


def upgrade_pins(
    statuses: Sequence[PinStatus],
    repository_directory: Path,
    workspaces_directory: Path,
    command_runner: CommandRunner,
    announce: Callable[[str], None],
) -> bool:
    outdated_statuses = [status for status in statuses if not is_current(status)]
    if not outdated_statuses:
        announce("everything is up to date")
        return False

    for status in outdated_statuses:
        announce(describe(status))

    keyboards_with_new_pins: dict[str, KeyboardDefinition] = {}
    for status in outdated_statuses:
        if isinstance(status, ManifestPinStatus):
            _rewrite_manifest_revision(status)
            keyboards_with_new_pins[status.keyboard.name] = status.keyboard
    for keyboard in keyboards_with_new_pins.values():
        workspace_directory = workspace_directory_for(keyboard, workspaces_directory)
        if (workspace_directory / ".west").is_dir():
            synchronize_workspace(keyboard, workspace_directory, command_runner)

    if any(isinstance(status, NixpkgsPinStatus) for status in outdated_statuses):
        command_runner.run(["nix", "flake", "update"], repository_directory)
    if any(isinstance(status, PythonPackagePinStatus) for status in outdated_statuses):
        command_runner.run(["uv", "lock", "--upgrade"], repository_directory)
        command_runner.run(["uv", "sync", "--locked"], repository_directory)

    announce("upgraded, rebuild each keyboard to check it still builds")
    return True


def _rewrite_manifest_revision(status: ManifestPinStatus) -> None:
    west_manifest_file = status.keyboard.west_manifest_file
    revision_line_pattern = re.compile(
        rf"^(\s*revision:\s*){re.escape(status.pinned)}\s*$", re.MULTILINE
    )
    manifest_text = west_manifest_file.read_text()
    if len(revision_line_pattern.findall(manifest_text)) != 1:
        raise PinUpgradeError(
            f"{west_manifest_file} does not have exactly one revision line for {status.pinned}"
        )
    west_manifest_file.write_text(
        revision_line_pattern.sub(rf"\g<1>{status.latest}", manifest_text)
    )
