import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from tool_errors import ToolError

DEFINITION_FILE_NAME = "keyboard.toml"
KEYMAP_FILE_NAME = "keys.keymap"
SETTINGS_FILE_NAME = "settings.conf"
WEST_MANIFEST_FILE_NAME = "west.yml"


class KeyboardDefinitionError(ToolError):
    pass


@dataclass(frozen=True)
class KeyboardPart:
    name: str
    board: str
    shield: str | None


@dataclass(frozen=True)
class KeyboardDefinition:
    name: str
    directory: Path
    bootloader_volume: str
    parts: tuple[KeyboardPart, ...]

    @property
    def keymap_file(self) -> Path:
        return self.directory / KEYMAP_FILE_NAME

    @property
    def settings_file(self) -> Path:
        return self.directory / SETTINGS_FILE_NAME

    @property
    def west_manifest_file(self) -> Path:
        return self.directory / WEST_MANIFEST_FILE_NAME

    def part_named(self, part_name: str) -> KeyboardPart:
        for part in self.parts:
            if part.name == part_name:
                return part
        known_names = ", ".join(part.name for part in self.parts)
        raise KeyboardDefinitionError(
            f"{self.name} has no part named {part_name!r}, it has: {known_names}"
        )


def load_keyboard_definition(keyboard_directory: Path) -> KeyboardDefinition:
    directory = keyboard_directory.resolve()
    definition_file = directory / DEFINITION_FILE_NAME
    if not definition_file.is_file():
        raise KeyboardDefinitionError(f"{directory} has no {DEFINITION_FILE_NAME}")

    for required_file_name in (KEYMAP_FILE_NAME, SETTINGS_FILE_NAME, WEST_MANIFEST_FILE_NAME):
        if not (directory / required_file_name).is_file():
            raise KeyboardDefinitionError(f"{directory} has no {required_file_name}")

    try:
        document: Mapping[str, object] = tomllib.loads(definition_file.read_text())
    except tomllib.TOMLDecodeError as error:
        raise KeyboardDefinitionError(f"{definition_file} is not valid TOML: {error}") from error

    parts = _parts_from(document.get("part"), definition_file)
    return KeyboardDefinition(
        name=directory.name,
        directory=directory,
        bootloader_volume=_required_string(document, "bootloader_volume", definition_file),
        parts=parts,
    )


def discover_keyboard_directories(config_directory: Path) -> list[Path]:
    return sorted(
        definition_file.parent
        for definition_file in config_directory.glob(f"*/{DEFINITION_FILE_NAME}")
    )


def _parts_from(raw_parts: object, definition_file: Path) -> tuple[KeyboardPart, ...]:
    if not isinstance(raw_parts, list) or not raw_parts:
        raise KeyboardDefinitionError(f"{definition_file} needs at least one [[part]] entry")

    parts: list[KeyboardPart] = []
    for raw_part in cast(list[object], raw_parts):
        if not isinstance(raw_part, dict):
            raise KeyboardDefinitionError(f"{definition_file} has a [[part]] that is not a table")
        part_table = cast(Mapping[str, object], raw_part)
        parts.append(
            KeyboardPart(
                name=_required_string(part_table, "name", definition_file),
                board=_required_string(part_table, "board", definition_file),
                shield=_optional_string(part_table, "shield", definition_file),
            )
        )

    part_names = [part.name for part in parts]
    if len(set(part_names)) != len(part_names):
        raise KeyboardDefinitionError(f"{definition_file} has two parts with the same name")
    return tuple(parts)


def _required_string(table: Mapping[str, object], key: str, definition_file: Path) -> str:
    value = _optional_string(table, key, definition_file)
    if value is None:
        raise KeyboardDefinitionError(f"{definition_file} is missing {key}")
    return value


def _optional_string(table: Mapping[str, object], key: str, definition_file: Path) -> str | None:
    value = table.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise KeyboardDefinitionError(f"{definition_file} needs {key} to be a non-empty string")
    return value
