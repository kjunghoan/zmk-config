from pathlib import Path

import pytest

from keyboard_definition import (
    KeyboardDefinitionError,
    KeyboardPart,
    load_keyboard_definition,
)
from keyboard_directory_factory import (
    SINGLE_PART_WITHOUT_SHIELD_DEFINITION,
    SPLIT_WITH_SHIELDS_DEFINITION,
    make_keyboard_directory,
)


def test_split_keyboard_loads_parts_in_file_order(tmp_path: Path) -> None:
    keyboard_directory = make_keyboard_directory(
        tmp_path, "example-split", SPLIT_WITH_SHIELDS_DEFINITION
    )

    keyboard = load_keyboard_definition(keyboard_directory)

    assert keyboard.name == "example-split"
    assert keyboard.bootloader_volume == "NICENANO"
    assert keyboard.parts == (
        KeyboardPart(name="left", board="nice_nano_v2", shield="corne_left"),
        KeyboardPart(name="right", board="nice_nano_v2", shield="corne_right"),
    )


def test_part_without_shield_has_no_shield(tmp_path: Path) -> None:
    keyboard_directory = make_keyboard_directory(
        tmp_path, "example-single", SINGLE_PART_WITHOUT_SHIELD_DEFINITION
    )

    keyboard = load_keyboard_definition(keyboard_directory)

    assert keyboard.parts == (KeyboardPart(name="main", board="one_piece_board", shield=None),)


def test_trailing_slash_from_tab_completion_gives_the_same_name(tmp_path: Path) -> None:
    keyboard_directory = make_keyboard_directory(
        tmp_path, "example-split", SPLIT_WITH_SHIELDS_DEFINITION
    )

    keyboard = load_keyboard_definition(Path(f"{keyboard_directory}/"))

    assert keyboard.name == "example-split"


def test_file_paths_point_inside_the_keyboard_directory(tmp_path: Path) -> None:
    keyboard_directory = make_keyboard_directory(
        tmp_path, "example-split", SPLIT_WITH_SHIELDS_DEFINITION
    )

    keyboard = load_keyboard_definition(keyboard_directory)

    assert keyboard.keymap_file == keyboard_directory.resolve() / "keys.keymap"
    assert keyboard.settings_file == keyboard_directory.resolve() / "settings.conf"
    assert keyboard.west_manifest_file == keyboard_directory.resolve() / "west.yml"


def test_part_named_returns_the_matching_part(tmp_path: Path) -> None:
    keyboard_directory = make_keyboard_directory(
        tmp_path, "example-split", SPLIT_WITH_SHIELDS_DEFINITION
    )
    keyboard = load_keyboard_definition(keyboard_directory)

    assert keyboard.part_named("right").shield == "corne_right"


def test_part_named_rejects_an_unknown_part_and_lists_the_known_ones(tmp_path: Path) -> None:
    keyboard_directory = make_keyboard_directory(
        tmp_path, "example-split", SPLIT_WITH_SHIELDS_DEFINITION
    )
    keyboard = load_keyboard_definition(keyboard_directory)

    with pytest.raises(KeyboardDefinitionError, match="left, right"):
        keyboard.part_named("middle")


def test_directory_without_definition_file_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(KeyboardDefinitionError, match="keyboard.toml"):
        load_keyboard_definition(tmp_path)


@pytest.mark.parametrize("missing_file_name", ["keys.keymap", "settings.conf", "west.yml"])
def test_directory_missing_a_required_file_is_rejected(
    tmp_path: Path, missing_file_name: str
) -> None:
    keyboard_directory = make_keyboard_directory(
        tmp_path, "example-split", SPLIT_WITH_SHIELDS_DEFINITION
    )
    (keyboard_directory / missing_file_name).unlink()

    with pytest.raises(KeyboardDefinitionError, match=missing_file_name):
        load_keyboard_definition(keyboard_directory)


@pytest.mark.parametrize(
    ("definition", "expected_message"),
    [
        ('bootloader_volume = "X"\n', "at least one"),
        ('[[part]]\nname = "left"\nboard = "b"\n', "bootloader_volume"),
        ('bootloader_volume = "X"\n[[part]]\nname = "left"\n', "board"),
        ('bootloader_volume = "X"\n[[part]]\nboard = "b"\n', "name"),
        ('bootloader_volume = "X"\n[[part]]\nname = "left"\nboard = 3\n', "board"),
        (
            'bootloader_volume = "X"\n'
            '[[part]]\nname = "left"\nboard = "b"\n'
            '[[part]]\nname = "left"\nboard = "b"\n',
            "same name",
        ),
        ("bootloader_volume = \n", "not valid TOML"),
    ],
)
def test_malformed_definition_is_rejected(
    tmp_path: Path, definition: str, expected_message: str
) -> None:
    keyboard_directory = make_keyboard_directory(tmp_path, "example-broken", definition)

    with pytest.raises(KeyboardDefinitionError, match=expected_message):
        load_keyboard_definition(keyboard_directory)
