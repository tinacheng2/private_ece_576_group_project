{
  description = "Meridian remote-attestation lab and patient portals";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
  };

  outputs =
    { self, nixpkgs }:
    let
      systems = [
        "x86_64-linux"
        "aarch64-linux"
      ];

      forAllSystems =
        f: nixpkgs.lib.genAttrs systems (system: f nixpkgs.legacyPackages.${system} system);
    in
    {
      packages = forAllSystems (
        pkgs: system: {
          default = pkgs.callPackage ./nix/package.nix { };
          meridian = self.packages.${system}.default;
        }
      );

      nixosModules = {
        default = import ./nix/module.nix;
        meridian = import ./nix/module.nix;
      };

      devShells = forAllSystems (
        pkgs: _system: {
          default = pkgs.mkShell {
            packages = [
              pkgs.curl
              pkgs.jq
              (pkgs.python3.withPackages (
                ps: with ps; [
                  flask
                  cryptography
                  requests
                  pyjwt
                  waitress
                ]
              ))
            ];
          };
        }
      );

      checks = forAllSystems (
        pkgs: system: {
          # Building the package exercises the asset copying and wrapper.
          meridian = self.packages.${system}.default;

          # Run the stdlib unittest suite against the source tree. The tests
          # create their own temporary SQLite database, so they do not need
          # any deployment secrets.
          tests =
            let
              python = pkgs.python3.withPackages (
                ps: with ps; [
                  flask
                  cryptography
                  requests
                  pyjwt
                  waitress
                ]
              );
            in
            pkgs.runCommand "meridian-tests" {
              nativeBuildInputs = [ python ];
              PYTHONDONTWRITEBYTECODE = "1";
            } ''
              cp -r ${self} source
              chmod -R u+w source
              cd source
              python -m unittest discover -s tests -v
              touch $out
            '';
        }
      );
    };
}
