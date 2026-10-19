{
  pkgs ? import <nixpkgs> { },
}:

let
  zephyrPython = pkgs.python3.withPackages (
    python-packages: with python-packages; [
      west
      pyelftools
      pyyaml
      pykwalify
      packaging
      intelhex
      colorama
      jsonschema
      setuptools
    ]
  );
in
pkgs.mkShell {
  buildInputs = with pkgs; [
    zephyrPython
    cmake
    ninja
    dtc
    gcc-arm-embedded
  ];

  shellHook = ''
    export ZEPHYR_TOOLCHAIN_VARIANT=gnuarmemb
    export GNUARMEMB_TOOLCHAIN_PATH=${pkgs.gcc-arm-embedded}
  '';
}
