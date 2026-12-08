import shutil
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from keyboard_definition import KeyboardDefinition, KeyboardPart
from tool_errors import ToolError

POLL_INTERVAL_SECONDS = 0.5
BOOTLOADER_MARKER_FILE_NAME = "INFO_UF2.TXT"
DEFAULT_ATTACH_TIMEOUT_SECONDS = 300.0
DEFAULT_DETACH_TIMEOUT_SECONDS = 30.0


class FirmwareFlashError(ToolError):
    pass


@dataclass(frozen=True)
class FlashTiming:
    sleep: Callable[[float], None]
    monotonic_seconds: Callable[[], float]
    attach_timeout_seconds: float = DEFAULT_ATTACH_TIMEOUT_SECONDS
    detach_timeout_seconds: float = DEFAULT_DETACH_TIMEOUT_SECONDS


def flash_keyboard(
    keyboard: KeyboardDefinition,
    parts: Sequence[KeyboardPart],
    firmware_file_for_part: Callable[[KeyboardPart], Path],
    bootloader_mount_directory: Path,
    timing: FlashTiming,
    announce: Callable[[str], None],
) -> None:
    for part in parts:
        firmware_file = firmware_file_for_part(part)
        if not firmware_file.is_file():
            raise FirmwareFlashError(
                f"{firmware_file} does not exist, rebuild {keyboard.name} first"
            )

    bootloader_volume = bootloader_mount_directory / keyboard.bootloader_volume
    for part in parts:
        announce(
            f"plug in the {part.name.upper()} part of {keyboard.name} and double-tap reset"
            f" (waiting for {bootloader_volume})"
        )
        _wait_until(
            (bootloader_volume / BOOTLOADER_MARKER_FILE_NAME).is_file,
            timing,
            timing.attach_timeout_seconds,
            f"no {keyboard.bootloader_volume} drive appeared for the {part.name} part",
        )

        copy_failure = _copy_reporting_failure(
            firmware_file_for_part(part), bootloader_volume / f"{part.name}.uf2"
        )
        restart_timeout_message = f"the {part.name} part did not restart after the image was copied"
        if copy_failure is not None:
            restart_timeout_message = f"copying the {part.name} image failed ({copy_failure})"
        _wait_until(
            lambda: not bootloader_volume.is_dir(),
            timing,
            timing.detach_timeout_seconds,
            restart_timeout_message,
        )
        announce(f"flashed the {part.name} part")


def _copy_reporting_failure(firmware_file: Path, destination: Path) -> OSError | None:
    try:
        shutil.copyfile(firmware_file, destination)
    except OSError as error:
        return error
    return None


def _wait_until(
    condition: Callable[[], bool],
    timing: FlashTiming,
    timeout_seconds: float,
    timeout_message: str,
) -> None:
    deadline = timing.monotonic_seconds() + timeout_seconds
    while not condition():
        if timing.monotonic_seconds() >= deadline:
            raise FirmwareFlashError(
                f"{timeout_message}, gave up after {timeout_seconds:.0f} seconds"
            )
        timing.sleep(POLL_INTERVAL_SECONDS)
