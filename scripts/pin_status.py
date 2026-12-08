import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import yaml

from command_runner import CommandOutputReader
from keyboard_definition import KeyboardDefinition
from tool_errors import ToolError

NIXPKGS_INPUT_NAME = "nixpkgs"
COMMIT_PATTERN = re.compile(r"[0-9a-f]{40}")
RELEASE_TAG_PATTERN = re.compile(r"v(\d+)\.(\d+)")
PYTHON_UPDATE_PATTERN = re.compile(r"Update (\S+) v(\S+) -> v(\S+)")
SHORT_COMMIT_LENGTH = 12


class PinStatusError(ToolError):
    pass


@dataclass(frozen=True)
class ManifestPinStatus:
    keyboard: KeyboardDefinition
    project_name: str
    pinned: str
    latest: str

    @property
    def subject(self) -> str:
        return f"{self.project_name} for {self.keyboard.name}"


@dataclass(frozen=True)
class NixpkgsPinStatus:
    pinned: str
    latest: str

    @property
    def subject(self) -> str:
        return "nixpkgs"


@dataclass(frozen=True)
class PythonPackagePinStatus:
    package_name: str
    pinned: str
    latest: str

    @property
    def subject(self) -> str:
        return f"python package {self.package_name}"


PinStatus = ManifestPinStatus | NixpkgsPinStatus | PythonPackagePinStatus


@dataclass(frozen=True)
class ManifestProject:
    name: str
    repository_url: str
    revision: str


def is_current(status: PinStatus) -> bool:
    return status.pinned == status.latest


def describe(status: PinStatus) -> str:
    pinned = _shortened(status.pinned)
    if is_current(status):
        return f"{status.subject}: up to date ({pinned})"
    return f"{status.subject}: {pinned} -> {_shortened(status.latest)}"


def manifest_pin_statuses(
    keyboard: KeyboardDefinition,
    output_reader: CommandOutputReader,
    working_directory: Path,
) -> list[ManifestPinStatus]:
    statuses: list[ManifestPinStatus] = []
    for project in _manifest_projects(keyboard.west_manifest_file):
        if COMMIT_PATTERN.fullmatch(project.revision):
            latest_revision = _remote_default_branch_commit(
                project.repository_url, output_reader, working_directory
            )
        else:
            latest_revision = _newest_release_tag(
                project.repository_url, output_reader, working_directory
            )
        statuses.append(
            ManifestPinStatus(
                keyboard=keyboard,
                project_name=project.name,
                pinned=project.revision,
                latest=latest_revision,
            )
        )
    return statuses


def nixpkgs_pin_status(
    repository_directory: Path,
    output_reader: CommandOutputReader,
) -> NixpkgsPinStatus:
    lock_file = repository_directory / "flake.lock"
    try:
        lock: Mapping[str, object] = json.loads(lock_file.read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise PinStatusError(f"{lock_file} could not be read: {error}") from error

    node = _mapping_at(_mapping_at(lock, "nodes", lock_file), NIXPKGS_INPUT_NAME, lock_file)
    locked = _mapping_at(node, "locked", lock_file)
    original = _mapping_at(node, "original", lock_file)
    repository_url = (
        f"https://github.com/{_string_at(original, 'owner', lock_file)}"
        f"/{_string_at(original, 'repo', lock_file)}"
    )
    latest_commit = _remote_reference_commit(
        repository_url,
        f"refs/heads/{_string_at(original, 'ref', lock_file)}",
        output_reader,
        repository_directory,
    )
    return NixpkgsPinStatus(pinned=_string_at(locked, "rev", lock_file), latest=latest_commit)


def python_package_pin_statuses(
    repository_directory: Path,
    output_reader: CommandOutputReader,
) -> list[PythonPackagePinStatus]:
    output = output_reader.read_output(
        ["uv", "lock", "--upgrade", "--dry-run"], repository_directory
    )
    return [
        PythonPackagePinStatus(package_name=match[1], pinned=match[2], latest=match[3])
        for match in PYTHON_UPDATE_PATTERN.finditer(output)
    ]


def collect_pin_statuses(
    repository_directory: Path,
    keyboards: Sequence[KeyboardDefinition],
    output_reader: CommandOutputReader,
) -> list[PinStatus]:
    statuses: list[PinStatus] = []
    for keyboard in keyboards:
        statuses.extend(manifest_pin_statuses(keyboard, output_reader, repository_directory))
    statuses.append(nixpkgs_pin_status(repository_directory, output_reader))
    statuses.extend(python_package_pin_statuses(repository_directory, output_reader))
    return statuses


def _manifest_projects(west_manifest_file: Path) -> list[ManifestProject]:
    try:
        document: object = yaml.load(west_manifest_file.read_text(), Loader=yaml.BaseLoader)
    except (OSError, yaml.YAMLError) as error:
        raise PinStatusError(f"{west_manifest_file} could not be read: {error}") from error
    if not isinstance(document, dict):
        raise PinStatusError(f"{west_manifest_file} is not a west manifest")

    manifest = _mapping_at(cast(Mapping[str, object], document), "manifest", west_manifest_file)
    remote_url_bases = {
        _string_at(remote, "name", west_manifest_file): _string_at(
            remote, "url-base", west_manifest_file
        )
        for remote in _mappings_at(manifest, "remotes", west_manifest_file)
    }

    projects: list[ManifestProject] = []
    for project in _mappings_at(manifest, "projects", west_manifest_file):
        project_name = _string_at(project, "name", west_manifest_file)
        remote_name = _string_at(project, "remote", west_manifest_file)
        if remote_name not in remote_url_bases:
            raise PinStatusError(f"{west_manifest_file} has no remote named {remote_name}")
        projects.append(
            ManifestProject(
                name=project_name,
                repository_url=f"{remote_url_bases[remote_name]}/{project_name}",
                revision=_string_at(project, "revision", west_manifest_file),
            )
        )
    if not projects:
        raise PinStatusError(f"{west_manifest_file} lists no projects")
    return projects


def _remote_default_branch_commit(
    repository_url: str,
    output_reader: CommandOutputReader,
    working_directory: Path,
) -> str:
    return _remote_reference_commit(repository_url, "HEAD", output_reader, working_directory)


def _remote_reference_commit(
    repository_url: str,
    reference: str,
    output_reader: CommandOutputReader,
    working_directory: Path,
) -> str:
    output = output_reader.read_output(
        ["git", "ls-remote", repository_url, reference], working_directory
    )
    for line in output.splitlines():
        commit, _, listed_reference = line.partition("\t")
        if listed_reference == reference and COMMIT_PATTERN.fullmatch(commit):
            return commit
    raise PinStatusError(f"{repository_url} has no {reference}")


def _newest_release_tag(
    repository_url: str,
    output_reader: CommandOutputReader,
    working_directory: Path,
) -> str:
    output = output_reader.read_output(
        ["git", "ls-remote", "--tags", "--refs", repository_url], working_directory
    )
    release_versions: list[tuple[int, int]] = []
    for line in output.splitlines():
        _, _, reference = line.partition("\t")
        match = RELEASE_TAG_PATTERN.fullmatch(reference.removeprefix("refs/tags/"))
        if match:
            release_versions.append((int(match[1]), int(match[2])))
    if not release_versions:
        raise PinStatusError(f"{repository_url} has no release tags")
    major, minor = max(release_versions)
    return f"v{major}.{minor}"


def _shortened(revision: str) -> str:
    if COMMIT_PATTERN.fullmatch(revision):
        return revision[:SHORT_COMMIT_LENGTH]
    return revision


def _mapping_at(table: Mapping[str, object], key: str, source_file: Path) -> Mapping[str, object]:
    value = table.get(key)
    if not isinstance(value, dict):
        raise PinStatusError(f"{source_file} has no {key} table")
    return cast(Mapping[str, object], value)


def _mappings_at(
    table: Mapping[str, object], key: str, source_file: Path
) -> list[Mapping[str, object]]:
    value = table.get(key)
    if not isinstance(value, list):
        raise PinStatusError(f"{source_file} has no {key} list")
    entries: list[Mapping[str, object]] = []
    for entry in cast(list[object], value):
        if not isinstance(entry, dict):
            raise PinStatusError(f"{source_file} has a {key} entry that is not a table")
        entries.append(cast(Mapping[str, object], entry))
    return entries


def _string_at(table: Mapping[str, object], key: str, source_file: Path) -> str:
    value = table.get(key)
    if not isinstance(value, str) or not value:
        raise PinStatusError(f"{source_file} is missing {key}")
    return value
