# Brisk application context actions

The Devuan `brisk-menu` 0.6.2-2 package exposes only actions declared by an
application's desktop file. `0001-add-spaced-context-actions.patch` adds the
four distribution actions requested in issue #354 and hands the selected
desktop file to `spaced-app-action`. It also fixes the lifetime of the
`GDesktopAppInfo` stored by existing desktop actions.

`0002-support-alacarte-menu-editor.patch` prefers Mozo, the MATE-native menu
editor shipped by Spaced, while retaining MenuLibre and Alacarte as upgrade
fallbacks (#391).

`0003-configurable-menu-button-icon.patch` adds **Change Menu Icon** to the
panel menu context menu and a separate **Restore Default Menu Icon** action.
The chooser supports Cancel, and the per-user setting survives panel restarts
(#379). Reset lives outside the chooser because desktop file-picker portals
do not expose custom dialog buttons.

`0004-per-instance-apps-backend.patch` keeps each application backend's own
list of menus so a panel holding two Menu buttons no longer leaves the first
one empty (#595).

`sources.sha256` pins the Devuan source archives. Build with `make marco`, or
prepare the patched source without compiling with
`scripts/iso/build-brisk-menu.sh --prepare-only`. The package version is
`0.6.2-2+spaced12.26.4`.
