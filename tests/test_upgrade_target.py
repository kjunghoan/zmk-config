import json
from collections.abc import Sequence
from pathlib import Path

from keyboard_directory_factory import SPLIT_WITH_SHIELDS_DEFINITION, make_keyboard_directory
from pin_status import describe
from zmk_keyboard import pin_statuses_for_upgrade_target

PINNED_COMMIT = "1111111111111111111111111111111111111111"
NEWER_COMMIT = "2222222222222222222222222222222222222222"
WEST_MANIFEST = (
    "manifest:\n"
    "  remotes:\n"
    "    - name: zmkfirmware\n"
    "      url-base: https://example.invalid/zmkfirmware\n"
    "  projects:\n"
    "    - name: zmk\n"
    "      remote: zmkfirmware\n"
    f"      revision: {PINNED_COMMIT}\n"
)


class ScriptedOutputReader:
    def __init__(self) -> None:
        self.commands: list[tuple[str, ...]] = []

    def read_output(self, arguments: Sequence[str], working_directory: Path) -> str:
        command = tuple(arguments)
        self.commands.append(command)
        if command[:2] == ("uv", "lock"):
            return "Update packaging v26.3 -> v26.4\n"
        return f"{NEWER_COMMIT}\t{command[-1]}\n"


def make_repository_with_two_keyboards(tmp_path: Path) -> Path:
    for name in ("first-keyboard", "second-keyboard"):
        keyboard_directory = make_keyboard_directory(
            tmp_path / "config", name, SPLIT_WITH_SHIELDS_DEFINITION
        )
        (keyboard_directory / "west.yml").write_text(WEST_MANIFEST)
    (tmp_path / "flake.lock").write_text(
        json.dumps(
            {
                "nodes": {
                    "nixpkgs": {
                        "locked": {"rev": PINNED_COMMIT},
                        "original": {"owner": "nixos", "repo": "nixpkgs", "ref": "nixos-unstable"},
                    }
                }
            }
        )
    )
    return tmp_path


def subjects(tmp_path: Path, upgrade_target: str | None) -> list[str]:
    repository_directory = make_repository_with_two_keyboards(tmp_path)
    statuses = pin_statuses_for_upgrade_target(
        upgrade_target, repository_directory, ScriptedOutputReader()
    )
    return [describe(status).split(":")[0] for status in statuses]


def test_no_target_covers_every_keyboard_nixpkgs_and_python_packages(tmp_path: Path) -> None:
    assert subjects(tmp_path, None) == [
        "zmk for first-keyboard",
        "zmk for second-keyboard",
        "nixpkgs",
        "python package packaging",
    ]


def test_python_target_covers_only_python_packages(tmp_path: Path) -> None:
    assert subjects(tmp_path, "python") == ["python package packaging"]


def test_nixpkgs_target_covers_only_nixpkgs(tmp_path: Path) -> None:
    assert subjects(tmp_path, "nixpkgs") == ["nixpkgs"]


def test_keyboard_directory_target_covers_only_that_keyboard(tmp_path: Path) -> None:
    keyboard_directory = tmp_path / "config" / "second-keyboard"

    assert subjects(tmp_path, f"{keyboard_directory}/") == ["zmk for second-keyboard"]
