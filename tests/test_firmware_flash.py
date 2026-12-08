import shutil
from pathlib import Path

import pytest

from firmware_flash import FirmwareFlashError, FlashTiming, flash_keyboard
from keyboard_definition import KeyboardDefinition, load_keyboard_definition
from keyboard_directory_factory import SPLIT_WITH_SHIELDS_DEFINITION, make_keyboard_directory


class SimulatedBootloaderDrive:
    def __init__(self, volume_directory: Path, halves_the_user_will_plug_in: int) -> None:
        self.volume_directory = volume_directory
        self.remaining_attachments = halves_the_user_will_plug_in
        self.restarts_after_an_image_is_copied = True
        self.elapsed_seconds = 0.0
        self.flashed_images: list[tuple[str, str]] = []

    def monotonic_seconds(self) -> float:
        return self.elapsed_seconds

    def sleep(self, seconds: float) -> None:
        self.elapsed_seconds += seconds
        if self.volume_directory.is_dir():
            copied_images = sorted(self.volume_directory.glob("*.uf2"))
            if copied_images and self.restarts_after_an_image_is_copied:
                for copied_image in copied_images:
                    self.flashed_images.append((copied_image.name, copied_image.read_text()))
                shutil.rmtree(self.volume_directory)
        elif self.remaining_attachments > 0:
            self.remaining_attachments -= 1
            self.volume_directory.mkdir(parents=True)
            (self.volume_directory / "INFO_UF2.TXT").write_text("UF2 Bootloader")

    def timing(self) -> FlashTiming:
        return FlashTiming(
            sleep=self.sleep,
            monotonic_seconds=self.monotonic_seconds,
            attach_timeout_seconds=10.0,
            detach_timeout_seconds=5.0,
        )


def make_keyboard_with_built_firmware(tmp_path: Path) -> tuple[KeyboardDefinition, Path]:
    keyboard = load_keyboard_definition(
        make_keyboard_directory(tmp_path, "example-split", SPLIT_WITH_SHIELDS_DEFINITION)
    )
    firmware_directory = tmp_path / "firmware"
    firmware_directory.mkdir()
    for part in keyboard.parts:
        (firmware_directory / f"{part.name}.uf2").write_text(f"{part.name} image")
    return keyboard, firmware_directory


def test_every_part_is_flashed_in_order_with_its_own_image(tmp_path: Path) -> None:
    keyboard, firmware_directory = make_keyboard_with_built_firmware(tmp_path)
    mount_directory = tmp_path / "mount"
    drive = SimulatedBootloaderDrive(mount_directory / "NICENANO", halves_the_user_will_plug_in=2)
    announcements: list[str] = []

    flash_keyboard(
        keyboard,
        keyboard.parts,
        lambda part: firmware_directory / f"{part.name}.uf2",
        mount_directory,
        drive.timing(),
        announcements.append,
    )

    assert drive.flashed_images == [("left.uf2", "left image"), ("right.uf2", "right image")]
    assert [line for line in announcements if line.startswith("plug in")] == [
        f"plug in the LEFT part of example-split and double-tap reset"
        f" (waiting for {mount_directory / 'NICENANO'})",
        f"plug in the RIGHT part of example-split and double-tap reset"
        f" (waiting for {mount_directory / 'NICENANO'})",
    ]
    assert announcements[-1] == "flashed the right part"


def test_a_single_named_part_is_flashed_alone(tmp_path: Path) -> None:
    keyboard, firmware_directory = make_keyboard_with_built_firmware(tmp_path)
    mount_directory = tmp_path / "mount"
    drive = SimulatedBootloaderDrive(mount_directory / "NICENANO", halves_the_user_will_plug_in=1)

    flash_keyboard(
        keyboard,
        (keyboard.part_named("right"),),
        lambda part: firmware_directory / f"{part.name}.uf2",
        mount_directory,
        drive.timing(),
        lambda _: None,
    )

    assert drive.flashed_images == [("right.uf2", "right image")]


def test_a_drive_attached_before_starting_is_used_for_the_first_part(tmp_path: Path) -> None:
    keyboard, firmware_directory = make_keyboard_with_built_firmware(tmp_path)
    mount_directory = tmp_path / "mount"
    (mount_directory / "NICENANO").mkdir(parents=True)
    (mount_directory / "NICENANO" / "INFO_UF2.TXT").write_text("UF2 Bootloader")
    drive = SimulatedBootloaderDrive(mount_directory / "NICENANO", halves_the_user_will_plug_in=1)

    flash_keyboard(
        keyboard,
        keyboard.parts,
        lambda part: firmware_directory / f"{part.name}.uf2",
        mount_directory,
        drive.timing(),
        lambda _: None,
    )

    assert drive.flashed_images == [("left.uf2", "left image"), ("right.uf2", "right image")]


def test_flashing_gives_up_when_no_drive_appears(tmp_path: Path) -> None:
    keyboard, firmware_directory = make_keyboard_with_built_firmware(tmp_path)
    mount_directory = tmp_path / "mount"
    drive = SimulatedBootloaderDrive(mount_directory / "NICENANO", halves_the_user_will_plug_in=0)

    with pytest.raises(FirmwareFlashError, match="no NICENANO drive appeared for the left part"):
        flash_keyboard(
            keyboard,
            keyboard.parts,
            lambda part: firmware_directory / f"{part.name}.uf2",
            mount_directory,
            drive.timing(),
            lambda _: None,
        )

    assert drive.elapsed_seconds >= 10.0


def test_flashing_stops_after_the_first_part_when_the_second_never_appears(
    tmp_path: Path,
) -> None:
    keyboard, firmware_directory = make_keyboard_with_built_firmware(tmp_path)
    mount_directory = tmp_path / "mount"
    drive = SimulatedBootloaderDrive(mount_directory / "NICENANO", halves_the_user_will_plug_in=1)

    with pytest.raises(FirmwareFlashError, match="right part"):
        flash_keyboard(
            keyboard,
            keyboard.parts,
            lambda part: firmware_directory / f"{part.name}.uf2",
            mount_directory,
            drive.timing(),
            lambda _: None,
        )

    assert drive.flashed_images == [("left.uf2", "left image")]


def test_flashing_fails_when_the_part_does_not_restart_after_the_copy(tmp_path: Path) -> None:
    keyboard, firmware_directory = make_keyboard_with_built_firmware(tmp_path)
    mount_directory = tmp_path / "mount"
    drive = SimulatedBootloaderDrive(mount_directory / "NICENANO", halves_the_user_will_plug_in=1)
    drive.restarts_after_an_image_is_copied = False

    with pytest.raises(FirmwareFlashError, match="did not restart"):
        flash_keyboard(
            keyboard,
            keyboard.parts,
            lambda part: firmware_directory / f"{part.name}.uf2",
            mount_directory,
            drive.timing(),
            lambda _: None,
        )


def test_nothing_is_flashed_when_any_image_is_missing(tmp_path: Path) -> None:
    keyboard, firmware_directory = make_keyboard_with_built_firmware(tmp_path)
    (firmware_directory / "right.uf2").unlink()
    mount_directory = tmp_path / "mount"
    drive = SimulatedBootloaderDrive(mount_directory / "NICENANO", halves_the_user_will_plug_in=2)

    with pytest.raises(FirmwareFlashError, match="rebuild example-split first"):
        flash_keyboard(
            keyboard,
            keyboard.parts,
            lambda part: firmware_directory / f"{part.name}.uf2",
            mount_directory,
            drive.timing(),
            lambda _: None,
        )

    assert drive.flashed_images == []


def test_an_empty_mount_point_is_not_mistaken_for_a_ready_drive(tmp_path: Path) -> None:
    keyboard, firmware_directory = make_keyboard_with_built_firmware(tmp_path)
    mount_directory = tmp_path / "mount"
    (mount_directory / "NICENANO").mkdir(parents=True)
    drive = SimulatedBootloaderDrive(mount_directory / "NICENANO", halves_the_user_will_plug_in=0)

    with pytest.raises(FirmwareFlashError, match="no NICENANO drive appeared"):
        flash_keyboard(
            keyboard,
            keyboard.parts,
            lambda part: firmware_directory / f"{part.name}.uf2",
            mount_directory,
            drive.timing(),
            lambda _: None,
        )

    assert list((mount_directory / "NICENANO").iterdir()) == []


def test_a_failed_copy_is_reported_with_its_cause(tmp_path: Path) -> None:
    keyboard, firmware_directory = make_keyboard_with_built_firmware(tmp_path)
    mount_directory = tmp_path / "mount"
    volume_directory = mount_directory / "NICENANO"
    volume_directory.mkdir(parents=True)
    (volume_directory / "INFO_UF2.TXT").write_text("UF2 Bootloader")
    volume_directory.chmod(0o500)
    drive = SimulatedBootloaderDrive(volume_directory, halves_the_user_will_plug_in=0)

    try:
        with pytest.raises(FirmwareFlashError, match="copying the left image failed.*Permission"):
            flash_keyboard(
                keyboard,
                keyboard.parts,
                lambda part: firmware_directory / f"{part.name}.uf2",
                mount_directory,
                drive.timing(),
                lambda _: None,
            )
    finally:
        volume_directory.chmod(0o700)
