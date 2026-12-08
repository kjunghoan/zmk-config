from pathlib import Path

SPLIT_WITH_SHIELDS_DEFINITION = """
bootloader_volume = "NICENANO"

[[part]]
name = "left"
board = "nice_nano_v2"
shield = "corne_left"

[[part]]
name = "right"
board = "nice_nano_v2"
shield = "corne_right"
"""

SINGLE_PART_WITHOUT_SHIELD_DEFINITION = """
bootloader_volume = "BS_KBD"

[[part]]
name = "main"
board = "one_piece_board"
"""


def make_keyboard_directory(parent_directory: Path, name: str, definition: str) -> Path:
    keyboard_directory = parent_directory / name
    keyboard_directory.mkdir(parents=True)
    (keyboard_directory / "keyboard.toml").write_text(definition)
    (keyboard_directory / "keys.keymap").write_text("")
    (keyboard_directory / "settings.conf").write_text("")
    (keyboard_directory / "west.yml").write_text("")
    return keyboard_directory
