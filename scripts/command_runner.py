import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from tool_errors import ToolError


class CommandFailedError(ToolError):
    pass


class CommandRunner(Protocol):
    def run(self, arguments: Sequence[str], working_directory: Path) -> None: ...


class CommandOutputReader(Protocol):
    def read_output(self, arguments: Sequence[str], working_directory: Path) -> str: ...


class SubprocessCommandRunner:
    def run(self, arguments: Sequence[str], working_directory: Path) -> None:
        try:
            completed = subprocess.run(list(arguments), cwd=working_directory, check=False)
        except FileNotFoundError as error:
            raise CommandFailedError(
                f"{arguments[0]} is not on PATH, load the dev shell first"
            ) from error
        if completed.returncode != 0:
            raise CommandFailedError(
                f"{' '.join(arguments)} exited with status {completed.returncode}"
            )

    def read_output(self, arguments: Sequence[str], working_directory: Path) -> str:
        try:
            completed = subprocess.run(
                list(arguments),
                cwd=working_directory,
                check=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
        except FileNotFoundError as error:
            raise CommandFailedError(
                f"{arguments[0]} is not on PATH, load the dev shell first"
            ) from error
        if completed.returncode != 0:
            raise CommandFailedError(
                f"{' '.join(arguments)} exited with status {completed.returncode}:"
                f" {completed.stdout.strip()}"
            )
        return completed.stdout
