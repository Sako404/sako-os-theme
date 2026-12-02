# Roadmap

## 1.0.0

Desktop components, logout screen, SAKO Terminal Theme integration
(contract v1), boot screen and login screen for the tested configurations,
SAKO Theme Manager and CLI, Arch packages on GitHub Releases.

## After 1.0.0 (not scheduled)

The single list of future work. Nothing here is promised or scheduled; an
item starts as a GitHub issue. Order = suggested priority.

Maintenance
1. GitHub Actions: move off the Node.js 20 runtime (`actions/checkout@v4`,
   `actions/upload-artifact@v4` warn about its deprecation) before GitHub
   removes it. Not a reason for a release on its own.
2. README screenshots taken as a clean test user.
3. Logout screen: test new KDE Plasma versions as they appear (until then
   SAKO falls back to KDE's look by itself).

Features
4. SAKO Theme Manager: show the boot/login preflight result and the exact
   `sudo` command for this computer (no `sudo` from the GUI).
5. AUR package, then possibly a package repository.
6. More boot configurations for the boot screen (systemd-boot, other
   distributions, dracut, booster, unified kernel images), each only after
   it passes the VM matrix.
7. SDDM support for the login screen.
8. Repair: reinstall a component over a damaged copy.
9. Translations; a screen-reader review of SAKO Theme Manager.

Out of scope: boot loader theming (a separate project); a custom Plasma
style or icon theme (Breeze with the SAKO colours is a decision).
