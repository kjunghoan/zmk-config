set shell := ["bash", "-euo", "pipefail", "-c"]

zmk_shell := justfile_directory() / "shell.nix"
config_dir := justfile_directory() / "config"
workspace_dir := justfile_directory() / ".zmk"
board := "nice_nano_v2"

default: left right

init:
    mkdir -p {{workspace_dir}}/config
    ln -sf {{config_dir}}/west.yml {{workspace_dir}}/config/west.yml
    cd {{workspace_dir}} && nix-shell {{zmk_shell}} --run '([ -d .west ] || west init -l config) && (west config -d manifest.group-filter || true) && (west config -d manifest.project-filter || true) && west update && west zephyr-export'

build side:
    cd {{workspace_dir}} && nix-shell {{zmk_shell}} --run 'west build -p auto -s zmk/app -d build/{{side}} -b {{board}} -- -DSHIELD=corne_{{side}} -DZMK_CONFIG={{config_dir}} -DZMK_EXTRA_MODULES={{justfile_directory()}}'
    cp {{workspace_dir}}/build/{{side}}/zephyr/zmk.uf2 {{workspace_dir}}/corne_{{side}}.uf2
    @echo "built {{workspace_dir}}/corne_{{side}}.uf2"

left: (build "left")

right: (build "right")

flash side:
    @echo "double-tap reset on the {{side}} half..."
    until [ -d /Volumes/NICENANO ]; do sleep 1; done
    cp {{workspace_dir}}/corne_{{side}}.uf2 /Volumes/NICENANO/ || true
    @echo "flashed {{side}}"
