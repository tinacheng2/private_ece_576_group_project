{
  config,
  lib,
  pkgs,
  ...
}:

let
  cfg = config.services.meridian;
  inherit (lib)
    mkEnableOption
    mkIf
    mkOption
    types
    ;

  origin =
    if cfg.publicOrigin != null then
      cfg.publicOrigin
    else if cfg.enableCaddy then
      "https://${cfg.domain}"
    else
      "http://${cfg.domain}:${toString cfg.port}";

  # The second EnvironmentFile is read last, so the deployment-controlled
  # values below always win over anything in the user's secrets file.
  computedEnv = pkgs.writeText "meridian-computed.env" ''
    APP_ORIGIN=${origin}
    SESSION_COOKIE_SECURE=${if lib.hasPrefix "https://" origin then "1" else "0"}
    DATABASE_PATH=${cfg.dataDir}/progress.db
    HOST=${cfg.bindAddress}
    PORT=${toString cfg.port}
    THREADS=${toString cfg.threads}
    ${lib.concatStrings (
      lib.mapAttrsToList (name: value: "${name}=${value}\n") cfg.extraEnvironment
    )}
  '';
in
{
  options.services.meridian = {
    enable = mkEnableOption "the Meridian remote-attestation lab";

    package = mkOption {
      type = types.package;
      default = pkgs.callPackage ./package.nix { };
      defaultText = lib.literalMD "this flake's `meridian` package";
      description = "Meridian server package.";
    };

    domain = mkOption {
      type = types.str;
      example = "lab.example.com";
      description = ''
        Public DNS name of the server. Used for the Caddy virtual host and,
        unless {option}`publicOrigin` is set, for the browser-facing origin.
      '';
    };

    publicOrigin = mkOption {
      type = types.nullOr types.str;
      default = null;
      example = "https://lab.example.com";
      description = ''
        Exact origin the browser uses. This must match the Clerk allowed
        origin and {env}`APP_ORIGIN`. Defaults to `https://<domain>` with Caddy
        enabled, or `http://<domain>:<port>` without it.
      '';
    };

    port = mkOption {
      type = types.port;
      default = 8080;
      description = "Local TCP port the Waitress process listens on.";
    };

    bindAddress = mkOption {
      type = types.str;
      default = "127.0.0.1";
      description = ''
        Address Waitress binds to. Keep the default when Caddy is in front. Set
        to `0.0.0.0` only if you are terminating TLS elsewhere.
      '';
    };

    threads = mkOption {
      type = types.ints.positive;
      default = 4;
      description = "Waitress worker threads. Four is generous for a classroom.";
    };

    dataDir = mkOption {
      type = types.str;
      default = "/var/lib/meridian";
      description = "Directory holding the SQLite database.";
    };

    user = mkOption {
      type = types.str;
      default = "meridian";
      description = "System user that runs the service.";
    };

    group = mkOption {
      type = types.str;
      default = "meridian";
      description = "System group that runs the service.";
    };

    environmentFile = mkOption {
      type = types.nullOr types.path;
      default = null;
      example = "/run/secrets/meridian.env";
      description = ''
        File containing at least `FLASK_SECRET_KEY`, `CLERK_ISSUER`,
        `CLERK_CLIENT_ID`, `CLERK_PUBLISHABLE_KEY`, `CLERK_SECRET_KEY` and
        `FLAG_SECRET`. It may also contain `APP_ORIGIN` and `DATABASE_PATH`,
        but the module overrides those so they always match this deployment.

        For example, generate it with `systemd-creds`/sops-nix, or as root:

        ```
        install -m 0600 /dev/null /run/secrets/meridian.env
        ```
      '';
    };

    extraEnvironment = mkOption {
      type = types.attrsOf types.str;
      default = { };
      example = { SESSION_COOKIE_SECURE = "1"; };
      description = "Extra environment variables passed to the service.";
    };

    enableCaddy = mkOption {
      type = types.bool;
      default = true;
      description = ''
        Enable Caddy as an HTTPS reverse proxy for {option}`domain`. Caddy
        obtains and renews certificates automatically, so ports 80 and 443
        must be reachable from the internet.
      '';
    };

    acmeEmail = mkOption {
      type = types.nullOr types.str;
      default = null;
      example = "admin@example.com";
      description = "Optional ACME account email for Caddy.";
    };

    openFirewall = mkOption {
      type = types.bool;
      default = true;
      description = "Open the ports needed by Caddy (or the app port if Caddy is disabled).";
    };
  };

  config = mkIf cfg.enable (lib.mkMerge [
    {
      assertions = [
        {
          assertion = cfg.environmentFile != null;
          message = ''
            services.meridian.environmentFile must point at a file containing
            FLASK_SECRET_KEY, the CLERK_* values and FLAG_SECRET.
          '';
        }
      ];

      users.users.${cfg.user} = {
        isSystemUser = true;
        group = cfg.group;
        home = cfg.dataDir;
        description = "Meridian attestation lab";
      };

      users.groups.${cfg.group} = { };

      systemd.tmpfiles.rules = [
        "d ${cfg.dataDir} 0750 ${cfg.user} ${cfg.group} -"
      ];

      systemd.services.meridian = {
        description = "Meridian remote-attestation lab";
        documentation = [ "https://github.com/tinacheng2/private_ece_576_group_project" ];

        wantedBy = [ "multi-user.target" ];
        after = [ "network-online.target" ];
        wants = [ "network-online.target" ];

        serviceConfig = {
          Type = "simple";
          ExecStart = "${cfg.package}/bin/meridian";

          User = cfg.user;
          Group = cfg.group;
          WorkingDirectory = cfg.dataDir;

          EnvironmentFile =
            lib.optional (cfg.environmentFile != null) (toString cfg.environmentFile)
            ++ [ computedEnv ];

          Restart = "on-failure";
          RestartSec = 3;

          # The service only needs the Nix store (read-only) and its data dir.
          ReadWritePaths = [ cfg.dataDir ];
          ProtectSystem = "strict";
          ProtectHome = true;
          PrivateTmp = true;
          PrivateDevices = true;
          ProtectKernelTunables = true;
          ProtectKernelModules = true;
          ProtectControlGroups = true;
          ProtectClock = true;
          ProtectHostname = true;
          RestrictSUIDSGID = true;
          RestrictRealtime = true;
          RemoveIPC = true;
          LockPersonality = true;
          NoNewPrivileges = true;
          RestrictAddressFamilies = [
            "AF_INET"
            "AF_INET6"
            "AF_UNIX"
          ];
          SystemCallArchitectures = "native";
          SystemCallFilter = [
            "@system-service"
            "~@privileged"
            "~@resources"
          ];
          CapabilityBoundingSet = [ "" ];
          AmbientCapabilities = [ "" ];
          UMask = "0027";
        };
      };
    }

    (mkIf cfg.enableCaddy {
      services.caddy = {
        enable = true;
        email = mkIf (cfg.acmeEmail != null) cfg.acmeEmail;
        virtualHosts.${cfg.domain}.extraConfig = ''
          reverse_proxy 127.0.0.1:${toString cfg.port}
        '';
      };
    })

    (mkIf cfg.openFirewall {
      networking.firewall.allowedTCPPorts =
        if cfg.enableCaddy then
          [
            80
            443
          ]
        else
          [ cfg.port ];
    })
  ]);
}
