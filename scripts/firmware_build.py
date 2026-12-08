import hashlib
import shutil
from pathlib import Path

from command_runner import CommandRunner
from keyboard_definition import KeyboardDefinition, KeyboardPart
from tool_errors import ToolError

WORKSPACE_MANIFEST_DIRECTORY_NAME = "config"
WORKSPACE_MANIFEST_FILE_NAME = "west.yml"
FETCHED_MANIFEST_DIGEST_FILE_NAME = "fetched-manifest.sha256"
FIRMWARE_DIRECTORY_NAME = "firmware"


class FirmwareBuildError(ToolError):
    pass


def workspace_directory_for(keyboard: KeyboardDefinition, workspaces_directory: Path) -> Path:
    return workspaces_directory / keyboard.name


def firmware_file_for(workspace_directory: Path, part: KeyboardPart) -> Path:
    return workspace_directory / FIRMWARE_DIRECTORY_NAME / f"{part.name}.uf2"


def link_workspace_manifest(keyboard: KeyboardDefinition, workspace_directory: Path) -> None:
    manifest_directory = workspace_directory / WORKSPACE_MANIFEST_DIRECTORY_NAME
    manifest_directory.mkdir(parents=True, exist_ok=True)
    manifest_link = manifest_directory / WORKSPACE_MANIFEST_FILE_NAME
    if manifest_link.is_symlink() or manifest_link.exists():
        manifest_link.unlink()
    manifest_link.symlink_to(keyboard.west_manifest_file)


def synchronize_workspace(
    keyboard: KeyboardDefinition,
    workspace_directory: Path,
    command_runner: CommandRunner,
) -> None:
    link_workspace_manifest(keyboard, workspace_directory)
    if not (workspace_directory / ".west").is_dir():
        command_runner.run(
            ["west", "init", "-l", WORKSPACE_MANIFEST_DIRECTORY_NAME], workspace_directory
        )

    manifest_digest = hashlib.sha256(keyboard.west_manifest_file.read_bytes()).hexdigest()
    fetched_manifest_digest_file = workspace_directory / FETCHED_MANIFEST_DIGEST_FILE_NAME
    if (
        fetched_manifest_digest_file.is_file()
        and fetched_manifest_digest_file.read_text() == manifest_digest
    ):
        return
    command_runner.run(["west", "update"], workspace_directory)
    fetched_manifest_digest_file.write_text(manifest_digest)


def build_directory_for(part: KeyboardPart) -> Path:
    return Path("build") / part.name


def zephyr_package_directory_for(workspace_directory: Path) -> Path:
    return workspace_directory / "zephyr" / "share" / "zephyr-package" / "cmake"


def build_arguments_for(
    keyboard: KeyboardDefinition,
    part: KeyboardPart,
    workspace_directory: Path,
) -> list[str]:
    arguments = [
        "west",
        "build",
        "-p",
        "auto",
        "-s",
        "zmk/app",
        "-d",
        str(build_directory_for(part)),
        "-b",
        part.board,
        "--",
        f"-DKEYMAP_FILE={keyboard.keymap_file}",
        f"-DEXTRA_CONF_FILE={keyboard.settings_file}",
        f"-DZephyr_DIR={zephyr_package_directory_for(workspace_directory)}",
    ]
    if part.shield is not None:
        arguments.append(f"-DSHIELD={part.shield}")
    return arguments


def rebuild_keyboard(
    keyboard: KeyboardDefinition,
    workspaces_directory: Path,
    command_runner: CommandRunner,
) -> list[Path]:
    workspace_directory = workspace_directory_for(keyboard, workspaces_directory)
    synchronize_workspace(keyboard, workspace_directory, command_runner)

    firmware_files: list[Path] = []
    for part in keyboard.parts:
        command_runner.run(
            build_arguments_for(keyboard, part, workspace_directory), workspace_directory
        )
        built_image = workspace_directory / build_directory_for(part) / "zephyr" / "zmk.uf2"
        if not built_image.is_file():
            raise FirmwareBuildError(f"the build for {part.name} did not produce {built_image}")
        firmware_file = firmware_file_for(workspace_directory, part)
        firmware_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(built_image, firmware_file)
        firmware_files.append(firmware_file)
    return firmware_files
