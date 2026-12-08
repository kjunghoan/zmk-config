# ZMK Config

Firmware configuration and build tooling for my ZMK keyboards.

## Setup

* `direnv allow` loads the flake and the Python environment.
* Copy `.envrc.local.example` to `.envrc.local`.

## Commands

* `just update`: list pins that are behind.
* `just upgrade [python|nixpkgs|config/<keyboard>]`: move pins forward, everything by default.
* `just rebuild config/<keyboard>`: build every part.
* `just apply config/<keyboard> [part]`: flash every part in order, or one.

## Keyboards

Each directory under `config/` is one keyboard:

* `keyboard.toml`: boards, shields and bootloader drive name.
* `keys.keymap`: includes `config/corne-42.base.keymap`.
* `settings.conf`: build options.
* `west.yml`: pinned ZMK and board definitions.

Current keyboards:

* [boardsource-corne-42](https://github.com/boardsource/wireless-corne_zmk_config)
* keebmaker-corne-42
