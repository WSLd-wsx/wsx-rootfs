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
  security.sudo.wheelNeedsPassword = true;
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
  # logind needs udev to classify WSX input and DRM devices on seat0.
  services.udev.enable = true;
  programs.firefox = {
    enable = true;
    # Use the session's Mesa Venus adapter and respect profile overrides.
    preferences."dom.webgpu.enabled" = true;
    preferencesStatus = "default";
  };
  hardware.enableRedistributableFirmware = lib.mkForce false;
  networking.networkmanager.enable = lib.mkForce false;
  services.resolved.enable = lib.mkForce false;
  systemd.defaultUnit = lib.mkForce "multi-user.target";
  # Keep NixOS mounts such as /run/wrappers, which PAM and sudo require.
  systemd.units."tmp-.X11\\x2dunix-X0.mount".enable = lib.mkForce false;
  environment.systemPackages = with pkgs; [
    python3 xwayland acl kmod util-linux dbus pipewire
    python3Packages.pygobject3 tzdata
  ];
  system.activationScripts.wsx = ''
    mkdir -p /usr/bin /usr/sbin
    for tool in ${pkgs.python3}/bin/python3 ${pkgs.coreutils}/bin/* ${pkgs.shadow}/bin/* ${pkgs.systemd}/bin/*; do
      ln -sfn "$tool" "/usr/bin/''${tool##*/}"
    done
    for tool in ${lib.getBin pkgs.util-linux}/bin/{nsenter,runuser,mount,umount} \
      ${lib.getBin pkgs.kmod}/bin/{modinfo,modprobe,insmod,rmmod} \
      ${lib.getBin pkgs.acl}/bin/setfacl ${lib.getBin pkgs.pipewire}/bin/pw-cat \
      ${lib.getBin pkgs.dbus}/bin/dbus-update-activation-environment ${pkgs.gnome-shell}/bin/gnome-shell; do
      ln -sfn "$tool" "/usr/bin/''${tool##*/}"
    done
    for tool in useradd chpasswd runuser modinfo; do
      ln -sfn "../bin/$tool" "/usr/sbin/$tool"
    done
    ln -sfn /init /usr/bin/wslpath
  '';
}
