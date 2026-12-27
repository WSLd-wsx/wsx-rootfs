# SPDX-License-Identifier: GPL-2.0-or-later
{ lib, pkgs, ... }:
{
  imports = [ ./NixOS-WSL/modules ];
  system.stateVersion = "@version@";
  wsl = {
    enable = true;
    defaultUser = "wsx-runtime";
    useWindowsDriver = false;
    interop.includePath = false;
    wslConf = {
      general.guiApplications = false;
      interop.appendWindowsPath = false;
      user.default = lib.mkForce "root";
    };
  };

  # WSX provisions the desktop account and starts GNOME itself.
  users.groups.wsx-runtime = {};
  users.users.wsx-runtime = {
    isNormalUser = lib.mkForce false;
    isSystemUser = true;
    group = "wsx-runtime";
    uid = lib.mkForce null;
    extraGroups = lib.mkForce [];
  };
  services.desktopManager.gnome.enable = true;
  services.displayManager.gdm.enable = lib.mkForce false;
  services.xserver.enable = true;
  programs.firefox.enable = true;
  hardware.enableRedistributableFirmware = lib.mkForce false;
  networking.networkmanager.enable = lib.mkForce false;
  services.resolved.enable = lib.mkForce false;
  systemd.defaultUnit = lib.mkForce "multi-user.target";
  systemd.mounts = lib.mkForce [];
  environment.systemPackages = [ pkgs.python3 pkgs.xwayland ];
  system.activationScripts.wsx = ''
    mkdir -p /usr/bin
    for tool in ${pkgs.python3}/bin/python3 ${pkgs.coreutils}/bin/* ${pkgs.shadow}/bin/* ${pkgs.systemd}/bin/*; do
      ln -sfn "$tool" "/usr/bin/''${tool##*/}"
    done
  '';
}
