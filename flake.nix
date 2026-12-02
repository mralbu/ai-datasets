{
  description = "ai-datasets development shell (optional: CI does not use Nix)";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";

  outputs =
    { nixpkgs, ... }:
    let
      systems = [
        "aarch64-darwin"
        "x86_64-darwin"
        "x86_64-linux"
        "aarch64-linux"
      ];
      forAllSystems = f: nixpkgs.lib.genAttrs systems (system: f nixpkgs.legacyPackages.${system});
    in
    {
      devShells = forAllSystems (pkgs: {
        default = pkgs.mkShell {
          # Keep Node in step with node-version in .github/workflows/deploy.yml.
          # uv provides Python from .python-version.
          packages = [
            pkgs.uv
            pkgs.just
            pkgs.nodejs_22
          ];
        };
      });
    };
}
