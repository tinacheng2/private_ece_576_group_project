{
  lib,
  stdenvNoCC,
  python3,
  writeShellScriptBin,
  symlinkJoin,
}:

let
  version = "0.1.0";

  # Keep the original source layout (site/ next to student/) so Flask's
  # template_folder="." and the verifier paths keep working unchanged.
  src = lib.cleanSourceWith {
    src = ../.;
    filter =
      path: type:
      let
        base = baseNameOf path;
      in
      !(
        base == ".env"
        || base == ".git"
        || base == "__pycache__"
        || lib.hasSuffix ".pyc" base
      );
  };

  assets = stdenvNoCC.mkDerivation {
    pname = "meridian-assets";
    inherit version;

    dontBuild = true;
    dontConfigure = true;
    # The sources are referenced directly from ${src} below, so there is
    # nothing for the default unpackPhase to do.
    dontUnpack = true;

    installPhase = ''
      runHook preInstall
      mkdir -p "$out/site" "$out/student"
      cp ${src}/site/app.py \
         ${src}/site/lab.py \
         ${src}/site/portal_data.py \
         ${src}/site/stage_material.py \
         ${src}/site/*.html \
         "$out/site/"
      cp -r ${src}/site/static "$out/site/static"
      cp ${src}/student/verify_stage*.py "$out/student/"
      runHook postInstall
    '';
  };

  python = python3.withPackages (
    ps: with ps; [
      flask
      cryptography
      requests
      pyjwt
      waitress
    ]
  );

  runner = writeShellScriptBin "meridian" ''
    export PYTHONPATH="${assets}/site''${PYTHONPATH:+:$PYTHONPATH}"
    export STUDENT_DIR="''${STUDENT_DIR:-${assets}/student}"
    export VERIFIER_SUFFIX="''${VERIFIER_SUFFIX:-.py}"

    exec ${python}/bin/waitress-serve \
      --host="''${HOST:-127.0.0.1}" \
      --port="''${PORT:-8080}" \
      --threads="''${THREADS:-4}" \
      app:app
  '';
in
symlinkJoin {
  name = "meridian-${version}";
  paths = [
    assets
    runner
  ];

  meta = {
    description = "Meridian remote-attestation lab and patient portals";
    license = lib.licenses.mit;
    platforms = lib.platforms.linux;
    mainProgram = "meridian";
  };
}
