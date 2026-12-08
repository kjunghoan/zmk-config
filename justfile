set shell := ["bash", "-euo", "pipefail", "-c"]

scripts_dir := justfile_directory() / "scripts"

default:
    @just --list

update:
    python3 {{scripts_dir}}/zmk_keyboard.py update

[no-cd]
upgrade upgrade_target="":
    python3 {{scripts_dir}}/zmk_keyboard.py upgrade {{upgrade_target}}

[no-cd]
rebuild keyboard_directory:
    python3 {{scripts_dir}}/zmk_keyboard.py rebuild {{keyboard_directory}}

[no-cd]
apply keyboard_directory part_name="":
    python3 {{scripts_dir}}/zmk_keyboard.py apply {{keyboard_directory}} {{part_name}}
