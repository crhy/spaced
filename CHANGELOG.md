# Changelog

## 1.27 (unreleased)

- Switching from Hyprland to Mac OS X now replaces the running dock even when the two profile paths start alike (#606).
- Live boot only skips locale setup when the image actually contains the prepared US English locale. Boot language and time zone choices remain independent (#610).
- Cairo Dock keeps the visibility and module choices saved in each dock profile across logins and theme changes (#606).
- Android gets an independent Cairo Dock profile on first use, carrying over existing launchers and preferences from the shared Mac OS X profile (#606).
- Compiz now uses theme-specific switcher, window picker and fade settings while preserving custom CCSM values (#612).
- The website shows the themes first and compares Spaced with other distros in one fair test (#618). The old comparison measured Spaced in a different way than the others, so those numbers are gone.
- Based Spaced adds a black and crimson desktop, matching window frames and the 4K Spaced wallpaper in spaced-wallpapers 2027.01-1 (#611).
- The Linux Mint theme uses a charcoal launcher, a bordered search field and pale green selection highlights (#609).
- The theme monitor scans once for stale watchers at login and uses a kernel signal to detect supervisor exit, removing a polling process (#610).
- The desktop icon watcher no longer starts two programs every two seconds for ever once an icon has been moved (#610). In 12.26.4 its own lock file woke it up again.
- Computers without a graphics card, such as virtual machines, load a 4K cube sky instead of the 8K one: about 90 MB less memory (#610).
- Panels, applets and other programs no longer wake the processor twice a second for ever after loading an icon (#610): the image library is rebuilt with a correction its authors have made but not released. This is a rebuilt `glycin` (`2.2.6+ds-3+spaced27.1`).
- Every icon theme has its cache again (#610). Without it each program read 88,000 icon files at its start and kept 26 MB of names in memory: almost 300 MB for the desktop. Installed systems get the caches with this update.
- Update sharing sleeps until there is something to share instead of looking every second, and free memory is no longer rearranged in the background (#610).
- Only adding the hardware clock triggers startup clock setup. Later device changes and removal leave the running clock alone (#610).
- Installed systems start up to 10 seconds faster (#610). Setting the clock waited for a tick that some computers never send, and everything else waited with it.
- New installs show the boot menu for 2 seconds instead of 5 (#610). Press any key to stop the countdown. With Windows or another system on the computer it stays 5 seconds.
- The live USB reaches the desktop in half the time (#610). The image is packed with zstd instead of xz, and the language and time zone are prepared when it's built instead of at every start. That makes the ISO about 5 % bigger.
- The live USB starts without first loading 155 MB of Nvidia firmware on every computer (#610), which also saves 110 MB. The driver still loads by itself a moment later on computers with an Nvidia card.
- The live image build skips firmware and driver directories reached through symbolic links so it leaves files outside the image alone (#610).
- The iPhone monitor runs only when the program it asks, `usbmuxd`, is installed (#610). It used to ask once a second, for ever, without ever getting an answer.
- A panel applet that goes missing comes back by itself, and the Hyprland clock sits in the middle, on every computer. Both need the `dconf` command, which was missing from the 12.26 images; only computers that got it from another package had them working.
- The keyboard layout indicator shows up right away and at full size when you add a second layout (#605). It used to be one pixel wide until something else changed.
- Spaced Workspaces 1.7.0, by Logansfury: a slideshow, a video or a panel of its own for every workspace (#621).
- Spaced Update shows the full Clean Up package list in a scrollable area (#596).
- The desktop themes keep keyboard focus visible in the application list (#607).
- The January APT packages use epoch 1 so they upgrade December installations.
- The portal watcher now follows the X session even when its parent exits during startup.
- Appearance Preferences opens the MATE-Look GTK theme catalog and raises its existing window when launched again from the menu (#608).
- Restarting a panel applet over and over no longer leaves a little memory behind each time (#594). This is a rebuilt `mate-panel` (`1.27.1-6+spaced27.1`).
- "Custom" shows up in Appearance only when you really changed something (#608). A theme you saved yourself is recognised, instead of being listed next to a second "Custom", and so is a theme that was changed somewhere else. Switching themes with Appearance open no longer leaves a "Custom" behind. This is a rebuilt `mate-control-center` (`1.28.1-3+spaced27.2`).
- Made your own theme? There is a form to send it to us, see [docs/user/SHARE-YOUR-THEME.md](docs/user/SHARE-YOUR-THEME.md) (#608).
- Fewer programs sit in the background at an idle desktop (#641): the frame scale, icon, wallpaper and display-repair watchers share their event readers, and the five-minute display check now lives in the unlock loop (#644). Two to six fewer resident processes, measured in virtual machines.
- The document portal check no longer lists every shared file every 15 seconds (#641).
- Startup does less: the hardware clock flag is read with a shell built-in, the PCI bus is scanned once during graphics firmware recovery, and unchanged firmware settings are not rewritten at every boot (#641).
- Update sharing starts only when there is something to download or share, and stops again afterwards (#647). Switched off, it does nothing at all during an update.
- Laptops save power on battery by themselves (#598): the processor prefers saving energy, the platform profile goes to low-power where offered, and an idle NVIDIA card may sleep. Plugged in, everything is as before. Measurements against Omarchy follow in docs/benchmarks/1.27-battery.md.
- The battery settings no longer fail quietly (#598): a setting that does not take, or an NVIDIA card whose driver cannot power it off, is reported in the kernel log. Hardware that appears late during startup, such as the platform profile on an IdeaPad Gaming 3, is now switched too. A laptop whose firmware remembers the low-power profile goes back to its normal one on the charger, also after running flat.
- The USB printer service (`ipp-usb`) runs only while an IPP-over-USB printer or scanner is plugged in, instead of all the time (#648): about 11 MB and one process less on most computers. Plugging one in starts it, unplugging the last one stops it.
- The Flatpak document portal check no longer keeps a process of its own awake every 15 seconds (#654): the display watcher checks the mount on its own timer, and the repair runs only when the mount is really lost.
- The print queue icon starts at login only on computers that have a printer (#649), saving about 20 MB and a wake-up every 30 seconds everywhere else. Opening the Printers app starts it too, so a printer you add gets its notifications right away. Adding a printer never needed it.
- Desktop icons stranded off screen are still brought back after monitor changes, but by Caja itself instead of a separate 19 MB program (#651).
- The theme and display watchers follow their settings with one `dconf watch` each instead of seven separate settings listeners and their helper shells (#646): five fewer resident processes. Switching themes still applies only the theme you stop on, and other settings changing at the same time no longer delay it.
- Spaced tells you when updates are ready (#666). Once a day it checks quietly, never on a metered connection, and at login a notice says how many updates are waiting, with a button that opens Spaced Update. Nothing stays running for it. Turn it off under Settings in Spaced Update; off means no check and no notice.
- The application menu takes the shape of the system each theme recreates (#619): the two-column Start menu of Windows XP and 7, the centred grid of Windows 11, Launchpad's large icons on macOS, Ubuntu's app grid, Mint's sidebar, Geoworks' Express Menu, the Windows 3.11 Program Manager and an Android drawer. A layout you change yourself stays yours.
- Compared side by side with each original: Launchpad and Ubuntu's app grid fill the screen; the Windows XP and 7 menus are Start menus again (your picture, pinned apps and All Programs, My Documents and Control Panel, Log Off and Turn Off Computer); Windows 11 shows Pinned with All apps; Mint has its search on top. Glass is real where the original had it (Windows 7 Aero, Windows 11 acrylic, Launchpad over a blurred desktop), and every menu keeps its proportions from a 1366x768 laptop to 4K (#619).
- The docks and the menu of every theme start with the same five icons: Brave, Files, Control Center, Spaced Monitor and Spaced Welcome (#700). A dock you changed stays as it is. With nothing pinned the menu opens on all apps instead of an empty list, and Brhysk no longer crashes when you unpin an app from Mint's favorites strip (#619).
- The release refuses a Brhysk Menu package built from any commit but the pinned one: its version does not change with a new pin, and a build left from an older pin was taken into a test ISO.
- Apps are shared by everyone on the computer (#670): an app installed from the terminal goes to the system installation, so every account sees it; administrators are not asked for a password, a standard user is asked for an administrator's. At the next login, apps an administrator installed for themselves move to the shared installation (their data stays theirs).
- The Users app sets any password you choose (#669): the strength check is advice, not a lock.
- Laptops wait a minute without input before dimming the screen on battery instead of 10 seconds (#667). Spaced Welcome 0.1.25 installs apps for every user (#670).
- The Mac OS X dock ends with a separator and the Trash, and the Hyprland dock follows nwg-dock-hyprland: 48 px icons, a 12 px radius, no magnification and an outline on the active window (#619).
- `fastfetch` no longer breaks its logo in a narrow terminal: long lines are cut at the edge instead of wrapping under the logo.
- Windows network discovery uses the small native `wsdd2` instead of the Python `wsdd` (#650): about 29 MB less memory, the same name and workgroup in Windows' Network view. A start that does not serve fails loudly in the log.
- Compiz starts with about half the work: each setting is looked up once in its metadata instead of searching the whole file for every option (about 100 ms less CPU at login), and X errors are logged instead of silently dropped, each kind once and then at 10, 100, 1000. This is a rebuilt `compiz` (`2:0.8.18-9+spaced27.1`); 80 of 80 panel logins kept every applet (#601).
- The release gate is faster and checks more: its steps run in four lanes side by side; it adds the multi-user check, three consecutive boots of an installed system (#659) and two update-and-undo cycles with unchanged home files (#660); and the soak is 20 minutes of a desktop in use instead of an idle hour: Brave with the Spaced websites, Brutal Chess, Pluma, Samba and local file copies, archives, theme and dock switches, a lock and unlock, a Timeshift snapshot, printing, the real printers and Samba shares on the network, and checks for bugs that shipped before (#601, #594, #398, #513, #436, #540, #442, #583, #363).
- `spaced-mirrors` can show and change the Devuan mirror too (#451): `show` prints the Devuan source and its mirror, and `set-devuan URL` rewrites only the Devuan `ceres` source URI (http/https, ending in `/merged`), leaving every other repository alone; documented in `docs/user/MIRRORS.md`.
- Themes get matching icon sets, and Linux Mint, Android and Hyprland get their own Compiz keys and window snapping (#680). Shortcuts you already use for something else are left alone.
- The cube's sky, blur, window opacity and Compiz settings follow every theme again (#685). After Mac OS X, Android or Hyprland they stayed as they were until the next login, which showed as a plain white sky: the switcher replaced the settings file that the running Compiz was watching.
- The Bluetooth, network and battery icons in the panel have one size that matches the other icons (#681). The speaker icon stays as it was.
- Spaced Update scrolls only its package list, never the whole page (#682).
- PrtSc takes a screenshot on laptops where it sends Super+Shift+S while Fn Lock is on (#686), such as the IdeaPad Gaming 3. Print, Alt+Print and Shift+Print work as before.
- "Touchpad disabled" shows up again when the touchpad key turns it off (#687). Only "Touchpad enabled" did: the keyboard tables of xkb-data 2.48 lose that key.
- At a nearly empty battery Spaced shuts down cleanly instead of trying to hibernate, which a default install cannot do (#683). Battery settings offers hibernation once it is set up.
- Spaced's background watchers end together with their session instead of piling up after each login (#684).
- NVIDIA laptop cards turn themselves off again on Linux 7.3 (#689): 7.9 W instead of 12.5 W at an idle desktop on an RTX 3050 Ti laptop. Spaced's driver installer applies NVIDIA's own correction while the packaged driver lacks it, and says so if it cannot.
- Each theme's windows and keys now behave like the system it is named after (#680): Windows snaps and has Super+E, R, L, D and Tab, Mac OS X has Command as Super with its screenshot, full screen and app switching keys, Ubuntu has Super+A for all apps. All of them are listed in `docs/user/THEME-KEYS.md`.
- The Hyprland theme tiles its windows like Omarchy (#680): new windows split the tile you are in, with Omarchy's keys to focus, swap, resize, float and send them, a scratchpad, and Super+K for the list. It works on top of Compiz; another theme puts every window back where it was. This adds the small package `python3-xlib`.
- The list of its keys (Super+K) also opens on computers that have GTK 4 programs for Python installed (#680). There it used to close right away.
- Windows 7, Windows 11 and Linux Mint show open windows as icons in the taskbar, with pinned apps, as the originals do; on Mac OS X, Ubuntu and Android the dock does that (#680). Running apps are marked the way each original does it; before, the mark was hidden behind the icon. If the dock cannot run, the normal window list comes back by itself.
- Windows 11 has its menu button in the middle of the taskbar, Ubuntu its dock along the full left side, and folders look like the folders of each original system (#680).
- The three dots beside each panel applet are gone, and so are the light frames around entries of the panel's right-click menu (#680).
- Alt+F10 maximizes and restores windows in the Linux Mint theme (#680). It never did: another shortcut held the key.
- Favorites in the Brhysk menu can be moved by dragging them, and closing down an open menu no longer crashes it.
- Holding Super to drag a window, or together with another key, no longer opens the Brhysk menu as well. With Num Lock on it even kept Super+left drag from reaching Compiz.
- A step that hangs can no longer stop a theme switch half way (#685): it ends after a while and the log names it.
- A single theme change starts about a second sooner, and leaving Mac OS X, Ubuntu or Android closes their dock together with the wallpaper instead of after everything else (#678).
- Flatpak apps can use the NVIDIA card again after a driver is installed or updated. They need their own copy of that driver version, which was missing without any message; Spaced now adds it at login and says so if it cannot.
- No more "Connection Established" popup at every login (#677). A lost connection is still announced.
- The Desktop folder shows a screen instead of the house of the home folder.
- Spaced Monitor 0.1.13 opens at a size that shows the whole overview (#688).
- Spaced Monitor 0.1.14 lets a laptop's NVIDIA card sleep while its window is open. It kept the card awake, which costs battery (#704).
- Notifications have the colours of the theme, gray with a silver edge in Spaced, instead of cream and blue.
- There is one copy of every theme again. Spaced kept a second one in each home folder for Flatpak apps, and the panel read it first: after an update the first login still showed the old theme, with Bluetooth and battery icons of the wrong size (#681). Flatpak apps now use the installed themes directly.
- The monthly test build of the ISO on GitHub finds the release tags it needs (#691).
- The menu button of the Windows 11 dock and "Show Apps" in the Ubuntu dock work every time. After one click Cairo-Dock waited 15 seconds for a window to appear and ignored the next clicks. Docks you already have are corrected too.
- On Mac OS X, Hyprland and Android a maximized window ends above the dock instead of under it. If you prefer it the old way, choose "Always on top" in the dock's settings.
- Header bars have the title colours of their theme: in Spaced Update the title and icons were white on white in Ubuntu, GeoWorks, Windows 3.11 and XP.
- The page behind tabs has the colour of the window, not of the panel. It was black in Ubuntu's Appearance Preferences.
- Links are readable in every theme; twelve of them were too faint. Windows XP has blue links without a button frame.
- Windows 7 Dark has the app icons of Windows 7. The near-black ones looked like black tiles in the menu.
- The cube's sky is a real gradient in Spaced Light, Mac OS X, Windows 11 Light, Ubuntu, GeoWorks and Windows 3.11, where it looked plain white, and Linux Mint's has a brighter green.
- The buttons at the bottom of Spaced Update are centred.
- The GeoWorks menu has a teal title bar and flat entries instead of boxes in boxes. In the Windows 3.11, GeoWorks and Linux Mint menus the list has one colour to its end, and in Windows XP's the name of the selected app can be read again.
- In the default Spaced theme the window in use is nearly solid, so its text is easy to read. The other windows stay as clear as they were.
- The Ubuntu theme is dark all over, in the colours of Ubuntu's own dark theme: its windows were a cream colour between a black top bar and a black dock. The cube's sky is aubergine instead of orange.
- Desktop, Documents, Downloads, Music, Pictures and Videos have their own colours in both Windows 11 themes, as in the original. Other folders stay yellow.
- The theme pictures in Appearance Preferences show each theme as it looks now.
- Changing the theme while the cube turns, a window is moved or the window switcher is open no longer locks the keyboard and the mouse (#696).
- The Windows 7 menu has a Log out button (#697).
- The icons beside the menu button are no longer dim after login in themes where the dock is the taskbar, such as Windows 7 (#698).
- Files in the dock of the Ubuntu and macOS themes opens your files also while a Trash window is open (#699).
- A dock icon opens its app also when your finger moves a little during the click; the dock took that for a drag and opened nothing. The icons' positions are locked now; right-click the dock to unlock them (#702).
- Brave and other Flatpak apps open from the dock also after you log out and in again. The dock was still connected to the session before (#703).
- The volume slider of the speaker icon stays under the pointer while you drag it. It jumped back and forth (#705).
- The Windows 3.11 menu shows all categories at once, in two rows (#701).
- Turning the cube no longer shows dark lines beside the windows on its far side.
- Hyprland's cube has the same purple sky as HyprSpaced's.
- The cube's sky in Windows XP, Windows 7 and Windows 7 Dark is sky and clouds all round. It had a horizon with the clouds upside down below it, and the dark one a second moon.
- In the Android theme the application menu fills the screen with the search bar on top, like Android's own app drawer and the Mac OS X and Ubuntu menus.
- The dock always starts after a quick change of themes. It could stay away when the dock of the theme before was still ending.
- Spaced Welcome 0.1.26 has the colours of your theme. In light themes most of its text could not be read.
- The GPU Manager and the Sound Manager have the colours of your theme: crimson in Based Spaced, violet in Hyprland. In every dark theme they were navy, and an open GPU Manager kept its old colours when you changed the theme.
- The GPU Manager's header no longer has a cut-off planet at the right.

## 12.26.4 - 2026-12-23

- `apt autoremove` works again: the package `grub-common`, empty since GRUB 2.14, may be removed (#599).
- The Menu is no longer empty when the panel has two of them (#595).
- Spaced Monitor 0.1.12: Intel graphics usage without administrator rights (#471), and the real name of AMD cards.
- Programs you install for yourself, such as Claude Code, work in every terminal right away: `~/.local/bin` is now always searched for commands. It used to end in "command not found", even after logging in again (#597).
- If Compiz quits by itself in the middle of a session, it is started again instead of leaving the desktop without a window manager.
- Your panel, terminal colours and window buttons stay the way you set them (#509). Every login used to put the theme's values back; now only choosing a theme does.
- The tray no longer crashes and stays away after a program has used its own D-Bus session (#513).
- Modern USB printers work without a driver again (#510): the service for them never started, because its start script mistook itself for the running program.
- Spaced Update asks before it removes anything, and never removes the login service, the X server, administrator rights, the kernel or the boot loader (#518). It stops before a full disk (#523), names packages on hold instead of blaming the mirrors (#514), leaves a customised package source alone (#517), and one Flatpak that cannot update no longer fails a good system update (#522).
- Undo Last Update says so when a restore point contains home folders (#520) and when an undo stopped half-way (#519).
- The progress of an update moves evenly and marks the right step (#515, #563, #564), Cancel stops the whole check (#561), Clean Up removes the unused packages even when one must stay (#562), and the window fits the monitor it is on (#558). A stray file can no longer block all updates (#516).
- Files in `/etc` that you edited survive updates (#526). Spaced's own settings there are now registered with dpkg; start scripts, the kernel hook and the APT protection are still replaced.
- System logs are rotated (#527), and a program that crashes again and again keeps one crash file instead of filling the disk (#557).
- A new kernel becomes the default only when the login screen appears and the NVIDIA module exists for it (#547). Where GRUB cannot remember a first try - btrfs, LVM, RAID - the old kernel stays the default until the new one was started once by hand (#555).
- A graphics card of another brand added later gets its firmware automatically (#545). The installer asks for 20 GB instead of 5 (#546) and keeps `lvm2` for a system on an LVM volume (#576).
- GPU Manager: Restore Graphics brings back the driver you replaced (#531), nothing freezes during a check or a restore (#532), an interrupted driver installation is offered for repair (#535), a cancelled password keeps the trial question open (#534), built-in Ryzen graphics are recognised (#528), AMD drivers are offered only for AMD cards (#530), and the main screen gets the offer to double its size (#529).
- AI programs find the graphics card also when its driver was slow at the start (#533).
- Sound Manager: the Effects page works (#536), the window follows light themes (#537), it opens and offers a repair when the sound server is down (#538), Bluetooth headsets show their real profiles (#539), and left/right balance is kept (#570).
- Icon repair, Ctrl+Alt+M and the Sound Manager work in every language (#541). Copying several files to the desktop repairs all their icons (#540).
- Shift+Super keyboard shortcuts work (#542): the zoom plug-in no longer takes the keyboard. This is a rebuilt `compiz-plugins-main` (`0.8.18-8+spaced12.26.4.1`).
- The Menu or another panel applet that fails to load in the middle of a session comes back in its place, instead of staying gone until the panel is restarted (#594, #479). This is a rebuilt `mate-panel` (`1.27.1-6+spaced12.26.4`).
- The Menu, the window list and Show Desktop no longer come up blank after login: Compiz leaves panel applets alone once the panel has taken them (#601, #479). This is a rebuilt `compiz` (`0.8.18-9+spaced12.26.4`).
- Compiz and its window decorator no longer crash when the accessibility or session bus is missing (#601).
- Sound Manager's pages scroll: with several outputs its window no longer runs off a 1366x768 screen.
- Printing: paper jams and empty trays are reported (#544), printers with accents in their name or an IPv6 address are found (#543), and a slow printer gets up to three minutes (#591).
- Network printers are set up reliably. At some starts the printer service came up before the print server and was then refused every printer it found, until it was restarted (#600).
- `flatpak install flathub <app>` no longer asks which installation to use (#521). Built-in apps such as Pluma or Eye of MATE can be removed, and the menu says what happened (#525).
- Spaced Workspaces 1.6.0, by Logansfury: a new window in the look of the GPU and Sound Managers, light or dark like your theme.
  Turning it off waits until every desktop file is back (#548). A theme or wallpaper you choose while it runs is kept at logout.
  Widgets for every workspace keep running when you switch, and Conkys you started yourself are left alone. A damaged settings
  file is set aside instead of ending the program, unsaved changes are asked about, and Conky can be installed from the window.
  The example widgets appear (#580).
- One damaged settings file no longer stops all other repairs at login (#565).
- The lock screen has a picture (#590). A Cairo-Dock you started yourself is left alone (#583), and so is the Adwaita pointer (#584).
- Update sharing pauses on phone hotspots and other metered connections, unless you allow it (#524).
- Safe Browsing, search suggestions and the other settings Brave permits as defaults can be changed again (#579).
- Control Center has **Users** (#593): add people to the computer, change passwords and account types.
- The installer says how to choose a login and computer name: short, small letters, no symbols (#592).
- Smaller fixes: #534, #556, #559, #560, #566 to #569, #571 to #575, #577, #578, #581, #582.
- For maintainers: one list of release tests (#553), tied to the exact ISO and packages (#551); publishing builds nothing again (#550, #552); `make iso-build` is the way to only build an ISO (#549); skipped printing cases fail a release (#585); `make check` runs the suite once (#586); a rebuilt ISO is installed again for the soak test (#512).
- The GPU Driver Manager can install the driver for GTX 10-series cards (#507). Devuan names that driver's modules `nvidia-current`; the installer took them for missing or blocked and always removed the driver again.
- Undo Last Update says before it starts that the computer restarts by itself at the end, and asks you to save your work first (#506). It used to promise a restart you could postpone, and unsaved work was lost.
- Spaced Update offers Flatpak updates to a new major version, such as 3.9 to 4.0 or 25.8 to 26.2, which it used to hide (#505).
- Sound Manager no longer rebuilds itself without end, using a whole CPU core, after you choose another connector or card profile (#508).
- The ISO can be built from a clean checkout again (#511): the temporary `xkb-data 2.47-1` pin is gone. The mirror deleted that file, and today's `keyboard-configuration` needs 2.48.
- "The update did not boot" is shown only when the new kernel was really tried and failed (#503). On a PC with several systems, another system's start menu can keep starting the older Spaced kernel; Spaced now says that, says the update is fine, and no longer suggests undoing it. Thanks to Logansfury for the report.
- Issue closure no longer runs text from an issue comment: `scripts/close-issues.sh` takes its acceptance check from
  `config/issue-acceptance.txt` in the merged tree, and comments "shipped, awaiting confirmation" only when a merged
  commit references the issue. The release gate refuses a dirty working tree and never treats the candidate's own tag as
  the previous release.
- The migration check (#417) now says what happens to every apt repository: the old distribution's own ones, such as MX Linux's `mx.list`, are marked as WILL BE DISABLED, and third-party ones as kept. It reads the origin each repository declares, so mirrors are recognised and Docker's `/debian` address is not mistaken for one. `.sources` files, the default on Ubuntu 24.04 and Debian 13, are read too. Thanks to loonylion for the report.
- Firmware that only ARM phones, routers and Chromebooks can use is no longer on the ISO or installed (#488): about 90 MB less on disk and about 20 MB less to download. Firmware for every PC Wi-Fi card, GPU and sound chip stays.
- Sound Manager's "Set level for me" says so when your speech was clipping during the measurement, and asks for a second
  run (#498): a clipped sample hides how loud it really was, so one correction may not be enough.
- The default Spaced theme is one clear pane of glass (#499): window frame and application are see-through together, in
  an even neutral tint, clearer than HyprSpaced. The old frame was a two-tone band with a hard edge, stray diagonal
  lines and blurry buttons that were dimmer on the active window than on the others. Inactive windows recede, corners
  are rounder, and the frame's colours no longer come from the GTK theme, which could leave white borders and an
  unreadable title. The buttons are crisp at 1x and 2x and easier to hit: 36x28 px each, and on a maximized window
  Close reaches the corner of the screen. A maximized window shows Restore instead of a second Maximize.
- Appearance Preferences is sharp on a 4K screen (#476): the theme tiles and the wallpaper thumbnails were small pictures
  blown up to size. The rebuilt `mate-control-center` (`1.28.1-3+spaced12.26.4`) draws every pixel the screen has.
- Every theme has its own window frame (#502). Fifteen of them shared one stock frame and its generic buttons. macOS
  has its coloured lights, on the left; Windows XP its glossy blue and red; Windows 3.11 and GeoWorks raised buttons;
  Windows 7 glass plates; Windows 11 thin marks, and so on, with the application's icon in the titlebar where it
  belongs. All of them get the big buttons, Close in the corner of a maximized window, Restore, and sharp artwork.
- Window corners are the right size on a 4K screen. They were cut at half their size, in every theme.
- The theme chooser shows each theme's real frame and buttons, and glass themes as glass.
- The panel is one even colour. In macOS, Windows 3.11, XP, Windows 11 Light, Spaced Light, Mint and GeoWorks the
  wallpaper showed through behind the volume icon, and the applets were a different shade than the panel (#387).
- Hard black lines beside scrollbars in Spaced Light and GeoWorks, and near-white ones in Hyprland, HyprSpaced and
  Windows 7 Dark, are soft again. Documents are white in Windows 3.11, and text areas match the file manager in Spaced
  Light and Dark. A link no longer sits in a white box.
- Appearance Preferences no longer comes up without any themes in a long, busy session: the desktop ran out of file
  watchers, and it only lists what it can watch. The limit is raised from 128 to 1024 per user.
- Text areas keep their colours when their window is not the active one. A fixed dark blue-grey took over in every
  theme, even the light ones, so an editor in the background looked broken.
- `docs/THEME-POLISH.md` records how a theme gets this finish, and `scripts/render-frame-live.sh` and
  `scripts/render-desktop-live.sh` photograph any theme's frame and whole desktop in real Compiz at any size.
- "Open in Terminal" is back on the right-click menu of the desktop and of the empty space inside a folder (#500);
  Spaced's own extension only offered it on a folder's icon. It steps aside when the upstream plugin is installed.
- Spaced Update can undo the last update (#449): every upgrade takes a Timeshift restore point first, "Undo Last Update…" restores the newest one, and a machine that fails to boot after an update comes back up on the previous entry with a notice pointing at the Undo button.
- `scripts/check.sh` runs the whole test suite hermetically (private user namespace, fake /run and /etc, service-command shims) and fails if the run leaks a process.
- A 60-minute release soak gate (`scripts/vm/soak-gate.sh`) soaks a real installed system and fails on runaway memory, missing services, duplicate singletons or kernel oops.
- The remote `spaced-testing` APT suite is retired (#489); `scripts/spaced-upgrade-testing.sh` now requires an explicit `--repository` URL.
- Battery and hibernation design doc plus the read-only `spaced-battery-status` tool (#447).
- Battery and hibernation controls (#447): a Battery settings dialog (Settings menu) with a charge-limit toggle
  (sysfs first, the firmware's UPower threshold as fallback; off means 100, and limit changes go through pkexec)
  and hibernation offered only where it can work — `spaced-hibernation-setup` creates a RAM-sized swap file and
  activates it, resumes from the largest single swap, writes `resume=` onto the boot line and into the initramfs,
  and explains Secure Boot, kernel lockdown, encrypted-swap-without-resume and re-keyed-swap cases; on a btrfs
  root it says a swap partition is needed, because an active swap file there blocks Timeshift snapshots. Setup
  runs off the dialog thread and ends with a restart notice; Hibernate now appears only once the running kernel
  has `resume=`. Hibernate runs through elogind (`loginctl hibernate`), never a second power daemon.
- Graphics recovery is offered at login after an interrupted NVIDIA install
  (docs/ROADMAP.md, accepted in 11.26.1): a transaction killed before its
  completion record left the machine on a black screen with only the console
  rollback. `spaced-nvidia-postboot` now detects the interrupted transaction
  and offers the restore dialog once at login; cancelling acknowledges it and
  a completed recovery suppresses it. See `tests/test_driver_recovery.py`.
- NVIDIA's keyring ships with Spaced Linux (docs/ROADMAP.md a05-4):
  `cuda-keyring` is bundled under `/usr/share/spaced-linux/nvidia` with its
  record in `nvidia-keyring.conf`, which Spaced Update can refresh, so a
  driver install no longer fails when NVIDIA re-releases or removes the exact
  download. The download stays as a fallback whose checksum error names the
  expected version. See `tests/test_nvidia_keyring_data.py`.
- Secure Boot is checked before the graphics prerequisites are installed
  (docs/ROADMAP.md a05-6): a Secure Boot user is no longer told "No
  graphics-driver changes were made" after build-essential, dkms and kernel
  headers were already installed. `mokutil` installs alone first when it is
  missing. See `tests/test_nvidia_secure_boot_order.py`.
- The NVIDIA module dry run fails when the running kernel rejects the module
  (docs/ROADMAP.md a05-7): it was piped through `tee`, so verification read
  `tee`'s status and a module that could not load passed silently. It now
  redirects to the run log and fails with code 42. See
  `tests/test_driver_recovery.py`.
- The driver helper's dead desktop-user path is removed (docs/ROADMAP.md
  a05-10): `run_as_desktop_user` was never called and the `desktop_user=`
  field written into the pending marker was never read.
- The maintainer installer ships the AMD configuration and the keyring data
  (docs/ROADMAP.md a05-11): a machine maintained with
  `scripts/spaced-nvidia-installer.sh` had neither, so AMD repair failed with
  code 21 and the NVIDIA install with code 24. See
  `tests/test_driver_recovery.py`.
- The slim live ISO and the install-time firmware prune land on 12.26.3
  (#488): the byte-identical duplicate `/boot/initrd.img-*` is excluded from
  `filesystem.squashfs` (~156 MiB), and Calamares runs
  `spaced-firmware-prune` on the installed target, which removes a firmware
  family only when no PCI or USB device of its vendor is present. The live
  ISO keeps the full firmware tree, and a new "Keep All Firmware" GRUB entry
  (`spaced.firmware=full`) skips the prune, so nothing needed by common
  laptops and desktops is lost: Intel/AMD/NVIDIA GPU, Realtek/MediaTek/
  Atheros/Broadcom/Intel Wi-Fi and Bluetooth and SOF/HDA audio all survive on
  the hardware that uses them; the postinstall initramfs rebuild now runs
  after the prune so it sees the trimmed tree.
- The desktop icon repair runs once per login and reads all icons'
  metadata in one `gio info` call (docs/ROADMAP.md a02-3): the pre-Caja
  pass forked one `gio info` per icon and the watcher repeated the whole
  pass at start-up, so a 20-icon desktop cost about 44 forks per login.
  Measured on a 20-icon desktop: 44 -> 3 forks per login, 72 ms -> 38 ms
  for the pass that remains. See `tests/test_desktop_reliability.py`.
- First-login user directories follow the user's own XDG configuration
  (docs/ROADMAP.md a02-9): the hard-coded English loop recreated a stray
  empty `~/Desktop` after the user moved the directory and targeted
  `/Desktop` when `HOME` was unset. The script now runs the packaged
  `xdg-user-dirs-update` when it ships and otherwise creates only the
  directories the user's `user-dirs.dirs` names. See
  `tests/test_xdg_user_dirs.py`.
- The "no Compiz" notice marker is keyed on the user and the boot id and
  is cleaned up (docs/ROADMAP.md a02-12): it used to be one world-readable
  file per login attempt in `/tmp`, keyed on the parent PID and never
  removed. A session that keeps failing graphics no longer accumulates
  markers, and a failed dialog removes its marker so the component can
  retry. See `tests/test_desktop_reliability.py`.
- The Flatpak theme migration claims its one-shot marker before the
  cleanup and its caller no longer hides errors (docs/ROADMAP.md a02-13,
  a03-9): a failed `flatpak override` left the marker unwritten, so the
  migration repeated at every login and theme switch, invisibly. The
  override failure is now tolerated and logged to syslog. See
  `tests/test_flatpak_theme_migration.py`.
- 4 GB machines get a memory configuration (docs/ROADMAP.md a09 F9): the
  image ships `zram-tools` compressed swap (started at boot by a sysvinit
  wrapper the settings package installs, because the package ships only a
  systemd unit), `earlyoom` as a userspace low-memory killer and
  `vm.swappiness=100`. Measured in a 4 GB VM: the stock kernel was OOM-killed
  at 3.7 GiB of anonymous memory, while the configured image absorbed 4.4 GiB
  and earlyoom ended the stress process gracefully with no kernel OOM. See
  `tests/test_memory_policy.py`.
- The theme monitor child has a supervisor watchdog (docs/ROADMAP.md
  a03-3): the child runs in its own session, so a SIGKILLed supervisor used
  to leave the monitor and its four `gsettings monitor` watchers running
  unsupervised. The child now carries the supervisor's PID and a small
  watchdog that stops the child as soon as the supervisor is gone - whether
  reaped or still an unreaped zombie - so the child's trap reaps its
  watchers. See `tests/test_desktop_reliability.py`.
- Theme switching repositions only the panel toplevels that exist
  (docs/ROADMAP.md a03-4): every shipped layout defines only `bottom`, but
  the switch forced orientation, size and background onto both `bottom` and
  `top`, so a session with a second panel had it forced onto the theme's
  edge too. The loop now iterates the session's own main toplevel from
  `gsettings get org.mate.panel toplevel-id-list`.
- A broken theme registry is reported as such (docs/ROADMAP.md a03-5): a
  missing or corrupt `themes.json` printed "Unknown Spaced Linux theme" and
  the monitor discarded the traceback, so a broken install looked like a
  typo. The switcher now reports "cannot read the theme registry" with its
  own exit status and keeps the unknown-theme message for unknown ids only.
- The libadwaita palette helper rejects theme names that are not a single
  path component (docs/ROADMAP.md a03-7): a name with `/`, a leading `.` or
  a NUL used to leave the themes root and publish another stylesheet's
  colours as the session palette. Such names are rejected with the usage
  line before any path is built or written. See
  `tests/test_libadwaita_palette.py`.
- Switching to an unregistered GTK theme removes the previous palette
  (docs/ROADMAP.md a03-8): the palette files and the RustDesk preference
  kept the previous Spaced theme's colours for the rest of the session. The
  monitor now deletes both palette files before attempting a palette derived
  from the selected theme's own stylesheet, so applications fall back to the
  portal colour scheme. See `tests/test_desktop_reliability.py`.
- Theme switching no longer forces the wallpaper mode to `zoom`
  (docs/ROADMAP.md a03-10): a picture mode chosen in the Background
  preference was silently discarded on every switch. The switcher now only
  re-asserts `picture-options` while it still holds the schema default.
- The two icon-repair copies no longer write the Caja metadata file at the
  same time (docs/ROADMAP.md a04-3): the read-modify-write was unlocked, so
  the pre-Caja pass and the watcher could silently revert positions written
  by the other copy or by Caja itself. The pass is guarded by `fcntl.flock`
  on a lock file next to `desktop-metadata` and skipped while the lock is
  held. See `tests/test_external_desktop_boundaries.py`.
- The icon watcher repairs only the file the directory-monitor event named
  (docs/ROADMAP.md a04-4): it threw the named file away, rescanned the whole
  Desktop for one change, and its own write re-triggered another full scan.
  Events inside the Caja config directory now repair the shared metadata
  file; everywhere else a single `gio info` call queries just the named
  file. See `tests/test_desktop_reliability.py`.
- The home traversal helper parses a passwd line whose GECOS field contains
  a colon (docs/ROADMAP.md a04-5): such an account had its home field
  shifted into the wrong variable, so its home was never opened to traversal
  and its guest shares stayed unreachable. The loop now reads exactly four
  fields positioned from both ends of the line. See
  `tests/test_home_traverse.py`.
- The `reboot` wrapper points desktop users somewhere usable
  (docs/ROADMAP.md a04-6): a non-root user used to see only sysvinit's raw
  "must be superuser" error. They now get one line pointing at the logout
  menu or `sudo reboot` and exit 1; root's `exec` is unchanged. See
  `tests/test_reboot_wrapper.py`.
- The "Image build and size" roadmap section is closed (docs/ROADMAP.md
  a07-03, a07-05..a07-14, a07-17..a07-23): the desktop image drops about
  67 MiB of post-install package weight (git and git-man, htop, xvfb,
  python3-packaging/psutil/xdg, usbmuxd, the xserver-xorg-video-all
  metapackage, and the xorg development and source binaries that stay in
  the APT archive), `config/iso.yaml` keeps only the keys that are read,
  GRUB waits 5 seconds as advertised, the dead `config/desktop.yaml` and
  `config/vm-spec.yaml` are gone, every `scripts/iso/build-*.sh` cleans up
  its build tree on exit, the build-host package logs no longer ship in the
  image, `lb build` is reproducible via `SOURCE_DATE_EPOCH`, the safe
  resolution test boots at that resolution, the dead xorg-server patch is
  replaced by a patch-set README, the monthly ISO workflow pins its actions
  to commit SHAs, `make apt-clone` clones with a verified branch and
  commit, and the transition staging script is wired into `make prepare`
  so the pinned `xkb-data 2.47-1` is staged.
- The optional VirtualBox try-out image (`VDI=1`) and the VirtualBox release
  smoke gates are removed; the KVM BIOS and UEFI smokes stay the boot proof.
- The settings package declares `/etc/apt/sources.list.d/spaced-apt.list` a conffile, so an administrator's mirror override survives the next settings upgrade; `scripts/spaced-upgrade-testing.sh` opts into testing through its own `spaced-testing.list` and no longer rewrites the package-owned file.
- `scripts/build-apt-repo.sh` and `scripts/publish-apt-package.sh` now stage the `.deb` copies in the work directory and move them into the output tree only in the final commit step, so a failed build or publish leaves the repository byte-identical and the immutability guard never sees a half-published package.
- `scripts/prune-apt-repo.sh` prunes the superseded source archives of every component it stages (compiz, compiz-plugins-main, caja, elogind, brisk-menu, mate-control-center and xorg-server), not just Marco's, so old source tarballs no longer accumulate in the published repository.
- `make apt-repo` now hands the exact `(= X)` pins declared by the packages it is about to stage to `scripts/prune-apt-repo.sh` as extra protected entries, so a revision pinned by the new metapackage is never pruned in the same run before it is staged.
- `make apt-repo` also protects the `dependency.json` transition pins (the held-back Ceres `xkb-data 2.47-1`) when pruning, so the pinned revision stays in the published suite and installed systems never lose the `keyboard-configuration` dependency it satisfies.
- Spaced Update can be stopped (a01 row 3): a Cancel button in the window header ends the step that is running, and a step that produces no output for 30 minutes is stopped on its own, so a password prompt nobody answers or a hung Flatpak remote no longer leaves the window with every button disabled. A root helper that has already started is never killed; Spaced Update waits for it to finish, as f620 requires.
- No Spaced Update step is given a GUI timeout any more (a01 row 4, fixed by f620): a timeout used to kill pkexec while the root helper went on holding the transaction lock, so the next update failed with "Another Spaced Update transaction is running". Every step now reports what it is doing on the status card while the helper bounds its own wait.
- A machine that never shares a folder keeps its home private (a08-04): the first `spaced-meta` configuration `chmod 0711`ed every desktop user's `0700` home, so a user who keeps a private home lost it on a machine that never shared a folder. The traverse now runs only where a Samba usershare already exists; a folder shared later is opened by the next update, or once with `sudo /usr/lib/spaced-linux/spaced-home-traverse` as the troubleshooting guide already says.
- Spaced Update announces the restart an elogind update requires before the transaction starts, while the work can still be saved, and the release upgrade test now counts `loginctl list-sessions` and the entries under `/run/user/<uid>` before and after it, so a restarted login service can no longer drop the running desktop session unnoticed (the 11.26.1 regression behind #427).
- The login banners no longer make `base-files` look tampered (a08-03): `/etc/issue` and `/etc/issue.net` are conffiles of Devuan's `base-files`, and `spaced-meta` rewrote both in place, so every `base-files` upgrade prompted about a locally modified conffile and answering with the maintainer's version put the Devuan banner back. `spaced-meta` now diverts both to its own `.distrib` copies first, so dpkg keeps the upstream file under that name and the Spaced banners stay at the paths the getty and sshd read.
- `overlays/etc/apt/apt.conf.d/99no-modernize-warning` is gone (a01 row 8, a08-11). It set `APT::Get::ModernizeSources "false"`, an option no shipped apt reads: apt 3.3 has an `apt modernize-sources` command and prints a hint to run it, but has no configuration key of that name, so the file suppressed nothing and only suggested a suppression that did nothing.
- Spaced no longer replaces LightDM's package-owned conffiles (a09 F8). `/etc/lightdm/lightdm.conf` and `/etc/lightdm/lightdm-gtk-greeter.conf` are conffiles of the `lightdm` and `lightdm-gtk-greeter` packages; Spaced's overlay replaced both, so a `lightdm` upgrade raised a conffile prompt and answering "install the maintainer's version" dropped the greeter session, the greeter setup script and the MATE session. Both files are gone from the overlay; their keys now live in the non-conffile drop-ins `lightdm.conf.d/60-spaced-installed.conf` and `lightdm-gtk-greeter.conf.d/60-spaced-installed.conf`, which dpkg never prompts about.
- The image ships no SSH host keys (audit a07-01): the cleanup hook removes the build-time ones and a new `spaced-ssh-hostkeys` boot service generates the missing keys on every boot before ssh starts, so every live session and every install presents keys of its own.
- The APT repository generators accept any key the shipped keyring holds, not just its first fingerprint, so a key rotation no longer breaks the build (audit a08-12).
- `XDG_RUNTIME_DIR` no longer falls back to a predictable per-uid path under `/tmp` (audit a02-8): it uses the elogind `/run/user/<uid>` path, creates a missing directory privately with `install -d -m 700`, and the graphical session loads the same logic through Xsession.d.
- The release gate now runs shellcheck over every shipped shell file (a10-08), with the current diagnostics fixed at the root and the few accepted ones disabled individually with a reason, so quoting, unset-variable and unused-variable bugs no longer ship silently.
- The website part of the gate walks every published page and checks each link, in-page anchor and asset actually resolves (a10-09), instead of three string matches; a dead image or anchor is caught before release.
- The root and login-time scripts gained fake-environment tests (a10-04): the Flatpak remote registration honours a test `flatpak` stub and the LightDM greeter and session setup are exercised against stubbed `xset`, `pkill` and `pgrep`, so a regression is caught without booting an ISO.
- The GTK reboot prompt tests wait for the real window instead of a fixed two-second sleep (a10-13), so they no longer lose the key or click when the prompt maps late on a loaded machine.
- The GPU driver manager entry point is covered (a10-16): the menu shim is checked to be executable, its `exec` target to exist, and the `.desktop` `Exec=` to name an executable in the overlay, so a typo or a lost executable bit no longer ships a silently failing menu item.
- Four substring-only tests now exercise real behaviour (a10-17): the GParted polkit rule is evaluated in a stub harness that confirms a non-live user is denied, the display watcher is run against a fake `gsettings monitor`, the xkill cursor is rebuilt and its output compared, and the Calamares sequence is parsed as YAML to confirm the fstab guard runs right after `fstab`.
- The live installer launcher restores a leftover `/etc/fstab.orig.calamares` before it renames `/etc/fstab` (a06-4): a run killed by an untrappable signal used to leave the session without `/etc/fstab` for the rest of its life, and the next launch refused to put it back.
- The live installer launcher reports early refusals in a `zenity --error` dialog, with `xmessage` when zenity is missing (a06-5): the desktop launcher has no terminal, so a user who clicked Install and was refused saw nothing at all (#218).
- Documentation is split into `docs/user/` (user guides), `docs/dev/` (developer guides) and `docs/releases/<line>/` (per-release records), with every link updated (a11 row 28); `docs/README.md` remains the index and a layout test checks that every Markdown link under `docs/` resolves.
- Every Spaced package now installs a DEP-5 copyright file at `/usr/share/doc/<package>/copyright` with the rhY License 1.0 and its GPL-3-or-later fallback (a11 row 29): an installed system carries the licence that covers the code, and upstream artwork keeps its own licences.
- The website sets a strict Content-Security-Policy under `/*` (W07): `default-src 'self'`, `img-src 'self' data:`, `style-src 'self'`, `script-src 'self'`, `frame-ancestors 'none'`, `base-uri 'self'` and `form-action 'self'`. The pages use external scripts and styles only, so nothing is loosened, and the site build test checks the policy and the pages' cleanliness.
- The migration readiness check (#417) now reports what moving an existing Devuan/Debian/Ubuntu-derivative install to Spaced would change: the apt sources and their replacement with Devuan Ceres mirrors plus the Spaced repository, the packages Spaced adds and removes (systemd* is pinned to -1 and removed; the two standalone sysusers/tmpfiles packages are kept), and the init system. It stays read-only and always exits 0. A systemd host is reported as not migratable in place and is never converted: the path is a fresh Spaced install that reuses the data partition as /home. See [docs/user/MIGRATION.md](docs/user/MIGRATION.md).

## 12.26.3-2 (unreleased)

- Spaced Update can fetch and share signed Spaced APT packages over
  BitTorrent (#9). The settings package includes the client and the
  machine-wide Sharing control. All machines, including those upgrading from
  earlier releases, default to 2 MB/s total upload, including on metered
  networks. Upgrades preserve Off and custom limits. Peers can see IP
  addresses and package identifiers.
  See [Update sharing](docs/user/UPDATE-SHARING.md) for limits and verification.

## 12.26.3-2 - 2026-12-23

Delivered to installed systems through the `12.26.3-2` APT packages (`spaced-meta`,
`spaced-mate-default-settings`, `spaced-themes`, `spaced-nm-focus`), `mate-panel`
`1.27.1-6+spaced12.26.4` and `mate-applet-brisk-menu` `0.6.2-2+spaced12.26.4`. This is a Debian
package revision, not a new ISO. Log out and in once after the update.

- The Menu, or another part of the panel, no longer vanishes during a session (#594). The panel asks
  again when the program behind it is just restarting, instead of giving up at once.
- The Menu is no longer empty when the panel has two of them (#595).
- The tray no longer crashes and stays away after a program has used its own D-Bus session (#513).
- A stray file can no longer block all updates (#516). If Spaced Update already stops with "status 66"
  and "Permission denied", restart the computer once, or run
  `sudo rm -f /run/lock/spaced-update.lock`, and update again.
- Programs you install for yourself, such as Claude Code, work in every terminal (#597):
  `~/.local/bin` is now always searched for commands.

## 12.26.3 - 2026-12-18

Emergency release: a new ISO and the `12.26.3-1` APT packages (`spaced-meta`,
`spaced-mate-default-settings`, `spaced-themes`, `spaced-nm-focus`).

- **Flatpak apps and Spaced Welcome work on fresh installs again (#496).** On a
  computer installed from the 12.26.2 ISO, every `flatpak run` and every Spaced
  Welcome install failed with "Permission denied". The boot-time GPU cache
  warm-up (`spaced-gpu-guard`) ran as root and created the user's `~/.cache`
  owned by root on the first boot. It now runs as the user, and at the next
  boot it hands a root-owned `~/.cache` back to its owner, so 12.26.2 installs
  heal after this update and one restart.
- **Spaced Welcome 0.1.24 checks the internet connection first.** Offline it
  says so, offers the network settings and Try again, and keeps installs off
  instead of failing every app.
- **Network printers are found automatically on fresh installs again.** The
  12.26.2-6 cups-browsed memory cap (#495) wraps Debian's init script; on an
  image built from scratch the wrapper was installed before Debian's script
  had been moved aside, so cups-browsed never started. The settings package now
  makes dpkg finish installing cups-browsed and NetworkManager first
  (Pre-Depends), and the release checks verify cups-browsed runs. Upgraded
  systems were not affected.
- New release gate: the live image must leave nothing in the desktop user's
  home owned by another user, and Flatpak must work for that user, before a
  release can ship.

## 12.26.2-6 - 2026-12-17

Delivered to installed systems through the `12.26.2-6` APT packages
(`spaced-meta`, `spaced-mate-default-settings`, `spaced-themes`,
`spaced-nm-focus`). This is a Debian package revision, not a new ISO: the
12.26.2 ISO and the reported release version are unchanged. It stops
cups-browsed from ballooning to gigabytes of RAM (#495). The panel applet
background work (#387) is deliberately not in this revision: its branch is
parked until its real-panel gate passes.

- cups-browsed stays within its memory budget on machines with shared LAN
  printers (#495). The daemon runs four threads, and glibc grows a separate
  mmap'd heap per thread under the discovery/event churn; on the reference
  machine the system daemon reached 3191 MiB and was earlyoom-killed, and a
  reproduced ten-instance storm grew at 15-19 MB/s to 2.8 GB in three
  minutes. The growth is arena retention of the churn, not a code leak. The
  settings package now diverts Debian's init script and ships a wrapper that
  exports `MALLOC_ARENA_MAX=1` before starting the daemon: 14x less growth
  under the same reproduced load and flat RSS in the single-daemon case,
  with LAN printer discovery unchanged. The printing gate gained case j,
  which fails if the daemon passes 100 MB or grows over 5 MB/min in three
  minutes. The diagnosis, the per-variant RSS tables and the root restart
  command for the reference machine are in the task notes.

## 12.26.2-5 - 2026-12-17

Delivered to installed systems through the `12.26.2-5` APT packages
(`spaced-meta`, `spaced-mate-default-settings`, `spaced-themes`,
`spaced-nm-focus`). This is a Debian package revision, not a new ISO: the
12.26.2 ISO and the reported release version are unchanged. It ships the
reopened half of the Sound Manager report (#492): the meter and slider now
track the real volume, and the per-app sliders work.

- The Sound Manager follows volume changed outside the app (#492).
  Delivered in `spaced-mate-default-settings`: keyboard volume keys, the
  panel applet, `pactl` or any other mixer now move the Sound Manager's
  slider and percent pill within about a third of a second, and switching
  the default output between the speakers and a USB DAC retargets the main
  card like the keyboard keys always did. Dragging a slider never fights
  the tracking: the server events a drag causes are coalesced and deferred
  until the pointer is released, and each user action writes the volume
  exactly once.
- The per-app volume sliders work (#492). Delivered in
  `spaced-mate-default-settings`: each per-app slider sets that app's own
  stream volume, and its row appears as an app starts playing and
  disappears when it stops, exactly like pavucontrol.
- Five new end-to-end tests run the real app against a private PulseAudio
  server with null sinks, so the tracking and the per-app sliders are
  covered without touching a live audio session.

## 12.26.2-4 - 2026-12-17

Delivered to installed systems through the `12.26.2-4` APT packages
(`spaced-meta`, `spaced-mate-default-settings`, `spaced-themes`,
`spaced-nm-focus`). This is a Debian package revision, not a new ISO: the
12.26.2 ISO and the reported release version are unchanged. It ships the
printing coverage that gives every printer class a driver path (#495), the
panel-recovery follow-up for minimized windows (#479, #484) and the early
HiDPI scaling hook for small dense screens (#485); the cold-boot benchmark
(#490) ships with the repository, not through APT.

- Printing works on every printer class the machine can reach (#495). The
  ISO selection and `spaced-meta` now ship `ipp-usb` (with a new sysvinit
  init script, because Debian's unit is systemd-only and inert here),
  `hplip` and the seven `printer-driver-*` packages (brlaser, escpr,
  foo2zjs, gutenprint, hpcups, postscript-hp, splix), so a USB-only
  IPP/AirPrint printer, an HP device, a Brother/Samsung laser, an Epson or
  legacy photo inkjet, a ZjStream MFP or an HP PCL/PostScript device has a
  driver path. The print-stall button test now runs on every machine
  (`scripts/check.sh` fails on a missing prerequisite rather than skipping),
  and the settings postinst test no longer leaks a host `cups-browsed`
  daemon. The full inventory, the measured ISO deltas and the deliberate
  omissions are in `docs/notes/printing-coverage.md`.
- Minimized windows keep a panel restore path (#479, #484). The panel
  recovery helpers use a shared durable full-subtree journal, restore keys
  before IDs, retain failed transactions for retry, and Hyprland keeps
  Window List and Show Desktop. Delivered in
  `spaced-mate-default-settings`; the original reporter's theme
  reproduction is still pending, so #484 stays open.
- Small dense screens are offered 2x scaling at session start (#485). The
  new `spaced-hidpi-scaling` hook (now committed executable, together with
  six shebang helpers that had the same defect) offers 2x from validated
  EDID density alone (>= 200 dpi), so a 7-inch Full-HD panel (~315 dpi)
  qualifies while an ordinary 1080p monitor does not. Delivered in
  `spaced-mate-default-settings`; the reporter's input/graphics half still
  needs one measurement, so #485 stays open.
- The cold-boot benchmark is measured and published in the repo (#490).
  Median 19.569 s from power-on to a signed-in idle desktop (median of 5
  cold boots on the footprint rig); the rig, raw samples and methodology
  are in `boot.json` and `docs/BOOT-BENCHMARK.md`. The website page stays
  a draft pending re-verification, like the footprint page (#487).

## 12.26.2-3 - 2026-12-16

Delivered to installed systems through the `12.26.2-3` APT packages
(`spaced-meta`, `spaced-mate-default-settings`, `spaced-themes`,
`spaced-nm-focus`), the rebuilt `mate-control-center` package
(`1.28.1-2+spaced12.26.2`) and the new optional `spaced-themer` package
(`1.5.1`). This is a Debian package revision, not a new ISO: the 12.26.2
ISO and the reported release version are unchanged. It ships the 12.26.2
test-machine fixes (#481, #492, #493, #494, #495), the theme polish that
landed on main after 12.26.2-2 (#472, #473, #474, #476, #477, #478), the
panel image fix (#387) and the optional Spaced Workspaces component
(#482); the repo-side documentation work (#375, #483, #487) ships with the
repository, not through APT.

- USB eject works from Caja and udisks again (#481). The desktop tried to
  run `eject "/dev/sdb"` and failed with `"eject" not found` because the
  Debian `eject` package was never selected. It is now part of the ISO
  package selection (`config/packages.yaml`, system group) and a hard
  dependency of `spaced-meta`, so installed systems receive it through the
  `12.26.2-3` APT revision. Immediate recovery for an affected install:
  `sudo apt install eject`.
- The Sound Manager volume slider acts again (#492). Delivered in
  `spaced-mate-default-settings`: the slider was wired to nothing, so
  dragging it changed only the widget. It now writes the sink volume
  through the pactl backend and resolves the current default sink when it
  moves, following default-sink switches like the keyboard keys always did.
- Window frame buttons are no longer tiny at 4K or huge after switching to
  1080p (#478, #493). The HiDPI metacity variants are written into the
  Flatpak theme export Marco reads first and are restored to the installed
  frames when the desktop scale drops back to 1 (#478), and the new
  `spaced-frame-scale-watch` autostart watcher re-runs the frame scaling
  and restarts the decorator whenever the desktop's effective scale changes
  live (#493). Both delivered in `spaced-mate-default-settings`.
- The panel gap on the test machine is gone (#472). The tray is now the
  outermost end applet in all twelve layouts and Hyprland parks Show
  Desktop in the end slot its centred clock vacates, so the end group stays
  flush; a one-time migration canonicalises existing panels to the v2
  order. Delivered in `spaced-mate-default-settings`.
- The Hyprland clock is centred at any panel width (#473). Delivered in
  `spaced-mate-default-settings`; an Xvfb probe measures the offset at
  1920 and 3840.
- The attached titlebar carries the focused glass in every Spaced theme,
  and Win7 Light's legacy titlebar becomes Aero glass blue (#474, #477).
  Delivered in `spaced-themes`.
- The theme chooser shows every card scaled to the 128 px shipped tile at
  any screen scale and no longer unrefs the borrowed monitor reference
  (#476). Delivered in the rebuilt `mate-control-center` package
  (`1.28.1-2+spaced12.26.2`) and the matching square preview tiles in
  `spaced-themes`. The App Preferences background-tab crash and the
  repeated skybox are still being verified on hardware.
- Panel applet children inherit the panel picture in image and colour
  modes again (#387). Delivered in `spaced-themes` (Spaced-Dark GTK 3
  overrides).
- The CUPS test page prints with no printer/job text block over the design
  (#495). `spaced-mate-default-settings` diverts the Debian banner to
  `testprint.distrib` and ships a two-line Template-only banner, so the
  page prints clean while Letter and A4 selection keeps working; a
  dnssd:// queue that stalls surfaces the Spaced error and an IP fallback
  through `spaced-print-stall` and the printer-properties override
  (`spaced-configure-printing`) rather than failing silently.
- Spaced Update fits any screen (#494). The update window derives its size
  limits from the monitor workarea and scrolls its content while the
  action row stays pinned, so no button hides behind the panel at
  1366x768, 1920x1080 or at scale 2. Delivered in
  `spaced-mate-default-settings` and, from the crhy/spacedupdate tree, as
  the Spaced Update 0.2.3 Flatpak.
- Spaced Workspaces ships as an optional component (#482): the new
  `spaced-themer` package carries the vendored app binaries and an
  enable/disable/status CLI. Its default state is off; enabling it writes
  only the XDG autostart entry, sysvinit-safe.
- The GitHub README and website show current Hyprland and Spaced Clear
  theme captures (#483); the sticker masters, exports and ordering steps
  ship in `artwork/stickers/` (#375); and the ErdOS-comparable footprint
  benchmark rig, `docs/FOOTPRINT.md` and `footprint.json` land in the
  repository (#487), with the website page still a draft pending
  re-verification. None of these is delivered through APT.
- Spaced Update can undo the last update (issue #449 item 2): "Undo Last
  Update…" restores the newest `Spaced update:` Timeshift snapshot (rsync
  restore, the same transaction lock as updates) and offers "Restart now" or
  "Later". The confirmation names what is undone (the update of that date, N
  packages) and what is kept (home folders are never touched); a snapshot
  without the marker is always refused. The polkit rule is unchanged: it
  authorizes the helper's exec path only, so the new modes need no broader
  rule. Delivered in `spaced-mate-default-settings`;
  `tests/test_update_undo.py` covers the helper modes and the GUI wording.
  With the button in place, the boot-fallback notice (#449 item 3) is back
  to the sentence the issue asks for — "Spaced started the previous system
  because the update did not boot. Open Spaced Update to undo it." — with an
  Open Spaced Update button, replacing the interim Timeshift wording that
  12.26 shipped while the button did not exist yet.

## 12.26.2-2 - 2026-12-15

Delivered to installed systems through the `12.26.2-2` APT packages
(`spaced-meta`, `spaced-mate-default-settings`, `spaced-themes`,
`spaced-nm-focus`). This is a Debian package revision, not a new ISO: the
12.26.2 ISO and the reported release version are unchanged. The remaining
12.26.2 test-machine bugs (issues #479, #470, #480) are fixed by it.

- The Brisk menu no longer goes missing after a reboot (#479). Delivered in
  `spaced-mate-default-settings`: a login-time repair reloads any panel
  applet that is still listed but whose process failed to start, crash-safe
  (an interrupted reload is recovered on the next run) and serialized with
  theme switches, and `spaced-panel-arrange`'s applet reload is crash-safe
  the same way.
- Spaced Update shows Timeshift restore-point progress again (#470).
  Delivered in `spaced-mate-default-settings`: the update helper collapses
  Timeshift's carriage-return progress stream into one
  "Taking a restore point… N%" step and keeps Timeshift's real exit status.
- Every Sound Manager control acts again (#480). Delivered in
  `spaced-mate-default-settings` (device settings, make-default, move,
  connector and profile controls wired to the sound backend, and a test
  sound that plays on the output sink with a shipped WAV) and in
  `spaced-themes` (the app ships and uses its own hicolor icon).

## 12.26.2 - 2026-12-13

### Themes and wallpapers

- Spaced Clear is the new default theme (#466): a clear glass panel and Brisk
  menu in pure greys with Win7 Aero gloss on the panel bar, the menu and the
  frame top edge, a light inner border and a reflection streak on the
  metacity frame, and frame opacity 0.64/0.54 when blur is off. Its default
  wallpaper is rhY's Roman Carina Nebula, and its skybox is the generated
  real-space sky from NASA SVS Gaia DR2 star maps. It is registered as the
  default among the sixteen themes, with proof renders and tests.
- HyprSpaced joins the theme list (#462): Hyprland colours and glass on the
  Spaced bottom panel, the Oxidized S nebula wallpaper, and the generated
  Into the Cavity skybox with a per-theme skydome picture.
- Every wallpaper ships at 4K (#466, #462): the 3840x2160 originals are
  restored, the eight Spaced-* wallpapers are replaced with the 12.26 4K art,
  rhY's Roman Orion/Carina and the Spaced Oxidized S nebulae are added, the
  Euclid imagery is dropped, and accounts that still carried a Euclid
  wallpaper move to their theme's default at login. optimize-wallpapers caps
  at 3840 px and quality 85.
- Windows 7 Light, Windows XP and Windows 7 Dark get photographic cloud
  skyboxes (#466): Poly Haven cumulus HDRIs tone-mapped like photos into
  16k/8k equirectangles with a horizon-haze underside, the XP sky over Table
  Mountain 1, the dark theme graded into moonlight through clouds with a
  seeded faint star field, and brighter blue skies; the gradients stay as
  fallback and the skyboxes stay 16k+8k.
- The desktop wallpaper is sharp on 4K screens again (#460). With a 2x window
  scale the desktop drew every wallpaper at half its resolution and stretched
  it, so 4K art appeared as blurry 1080p. The desktop now renders the
  background at the screen's device resolution and maps it one-to-one, and
  the wallpaper crossfade is skipped at 2x instead of being shown stretched.
  Delivered as an APT package revision of Caja (1.26.4-3+spaced12.26.1);
  `scripts/vm/4k-wallpaper-rmse.sh` measures the result in a 3840x2160 VM and
  `docs/HIDPI.md` records the numbers and the remaining scaling knobs.
- The wallpaper chooser lists every image once, and each wallpaper group has
  a slideshow stack like the Cosmos one (#463). The .png alias symlinks next
  to the .jpg files could make MATE show the same wallpaper twice when an old
  profile still carried an alias entry; the symlinks are gone, and the login
  migration rewrites those selections to the canonical .jpg. The Spaced,
  Windows, other-systems and sky groups each gain a slideshow entry with the
  Cosmos timings; the GRUB wallpaper stays a single picture. Delivered as an
  APT package revision of the wallpapers (spaced-wallpapers 2026.12-2).
- The theme chooser shows a rendered preview tile for every theme (#461):
  square tiles generated from the theme registry answer "what will it look
  like" instead of listing names. The eight icon themes that inherited a
  Papirus variant but still said "over Papirus Dark" no longer make a light
  theme's action icons look missing or invisible, and the scaled-window
  variant now symlinks the installed GTK directories, so the chooser stops
  claiming "the required GTK+ theme is not installed" for every theme at
  scale 2.
- Compiz loads the .jpg skyboxes again (#466). Every Spaced skybox picture
  is a JPEG, but imgjpeg was missing from the active plug-in list, so the
  cube could not decode its skydome image and showed no skybox at all. The
  seed profile now lists imgjpeg right after png, existing accounts get the
  plug-in inserted once at login - before Compiz starts, through an Xsession
  fragment - and `spaced-theme-opacity` activates it whenever it sets a .jpg
  skydome picture. The list is only ever edited textually: enabling plug-ins
  through compizconfig re-sorts the whole list and can drop the decorator
  (measured 2026-12-12). Delivered as an APT package revision of the desktop
  settings (spaced-mate-default-settings), which carries the seed profile,
  the migration and the Xsession fragment.

### Desktop

- Login is faster (#424): portal repair and GPU environment generation moved
  off the login critical path, so the desktop appears without waiting for
  them.
- The Compiz hot corner is off by default and only the top-panel themes
  (Mac OS X, Android, Ubuntu) keep it (#464).
- The live USB session picks the Letter or A4 print test page too (issue
  #455): `spaced-testpage-live` runs the test-page selector at boot, ordered
  before cups. The live image still carries no locale or region, so it falls
  back to A4 until a hint exists; installed systems are unchanged.

### Spaced Update

- Spaced Update no longer calls an update successful when the Spaced APT
  source is missing, disabled, or missing its signing key (issue #468). That
  source is the only channel through which a running system learns about a
  newer release, so when it was absent "Update System" completed without ever
  seeing a newer `spaced-meta` and the system stayed on the old release with
  no explanation. Spaced Update now checks the source when it opens and after
  each release check, says exactly what is wrong, and offers a one-click
  "Restore it" that re-installs the package-owned `spaced-apt.list` and the
  archive keyring. The root helper also warns - instead of staying silent -
  whenever an upgrade runs without a usable source. The keyring is bundled
  beside Spaced Update so the restore needs no network. Delivered as an APT
  package revision of the desktop settings (spaced-mate-default-settings),
  which carries Spaced Update and the bundled keyring.
- Spaced Update removes the debug-symbol packages that block an upgrade
  (issue #468): an orphaned `elogind-dbgsym` from Devuan's debug archive
  depends on the exact old elogind version, so the newer Spaced elogind
  forced its removal and the `--no-remove` transaction stopped with
  "Packages need to be removed but remove is disabled." When the plan's only
  removals are debug-symbol packages, the helper says so ("Removing debug
  symbols that block the update: ..." on the status card), removes exactly
  those packages and reruns the same transaction. Any other removal keeps
  the refusal, and nothing is ever removed broadly. Delivered as an APT
  package revision of the desktop settings (spaced-mate-default-settings),
  which carries Spaced Update.
- The update transaction lock can never outlive its helper run (#454): a
  killed or crashed helper no longer leaves the lock behind, so the next
  update is not blocked.

### Sound

- The Sound Manager lists and switches audio outputs (#467): sinks and sources
  are read through `pactl -f json` for human names, the output list is
  selectable, and the dead About and old-preferences buttons are wired -
  About shows the name, version, licence and website.

### Languages

- Chinese, Japanese and Korean text renders natively (#456): fonts-noto-cjk
  ships (89 MB installed, one package covering zh/ja/ko), so Brave and Caja
  no longer draw squares. The package's own fontconfig prefers Noto CJK for
  zh/ja/ko only, so Latin rendering is unchanged. Installed systems get it on
  upgrade, Recommended from spaced-meta.

### Speed and reliability

- No duplicate file-sharing daemon and no duplicate D-Bus session bus
  (#424). The rc runlevel link and the NetworkManager dispatcher both called
  `spaced-wsdd start` from the same DHCP event, so a race or a stale pidfile
  spawned a second ~42 MiB daemon in 2 of 3 boots; and the portal guard ran
  before the session-bus fragment, autolaunching a second session bus (and
  its `xdg-permission-store`) on every boot. The start path now holds an
  exclusive lock, skips when a daemon is already running, and the backgrounded
  daemon closes the lock descriptor; the guard moved after the fragment that
  sets the session bus. Proven over three live-VM boots of the fixed ISO: one
  wsdd, one session bus, one permission-store, no autolaunch, idle at
  11.26.3-level memory (mean 1100.4 MiB vs 12.26.1's 1112.5). The release
  gate fails when a singleton daemon runs twice.

## 12.26.1 - 2026-12-11

- Fixed a black screen after login (#459), seen on AMD graphics. Compiz waited
  for the monitor's refresh signal with no time limit, and when that signal was
  lost right after a cold boot it never drew the desktop. Compiz now holds a
  frame back for at most a tenth of a second, carries on without the signal,
  and picks syncing up again by itself. This applies to every graphics card,
  and nobody's Compiz settings are changed.

## 12.26 - 2026-12-10

- Ship Spaced Monitor 0.1.11 (#453, #438): a new icon, Intel GPU stats and
  names, built-in AMD shared memory, and a window class/icon that match its
  launcher (no '?' dock entry). spaced-meta requires spaced-monitor >= 0.1.11.
- Printing: a normal print job is no longer shown as "Printer error" (#440).
  system-config-printer counted every unlisted printer-state reason (such as
  `cups-waiting-for-job-completed` or `media-low` during a successful job) as
  an error; Spaced ships a corrected copy (Debian's diverted to
  statereason.py.distrib).
- Opening a network folder no longer creates a top-level Network icon on the
  desktop (#442).
- The Compiz Grid plug-in is on by default (#446).
- Docks: the Mac OS X and Android themes get their own dock looks with dot
  indicators; docks follow the desktop's HiDPI scale (Cairo-Dock runs without
  GTK scaling and the preset is scaled), restart by themselves when they quit,
  and the Spaced Monitor launcher names its icon file.
- The installer's boot-loader location (#448) is covered by a VM proof and a
  regression test: a partition target gets GRUB on that partition, a disk
  target gets the MBR. The report did not reproduce.
- The automatic kernel fallback really falls back (12.26 release review):
  GRUB's default is saved by the kernel's own menu entry ID
  (`/usr/lib/spaced-linux/spaced-grub-entry-id`), not menu position 0, which
  after update-grub is the NEW kernel and would have booted a failing kernel
  again. Upgraded systems still on Spaced's old `GRUB_DEFAULT=0` move to
  `GRUB_DEFAULT=saved` (the menu is regenerated); any other value, such as a
  pinned kernel, is left alone and the fallback stays off on that machine.
- Release review fixes (2026-12-10):
  - A failed update of your own Flatpak apps is reported as a failure, never as
    "Updates installed successfully".
  - GPU Manager's Games role says what it really does today: Steam started
    from the Spaced menu entry uses the Games card; Flatpak Steam, Lutris,
    Bottles and Wine are not steered yet.
  - NVIDIA cards ticked for AI whose UUID cannot be read are really hidden from
    CUDA (an empty CUDA_VISIBLE_DEVICES), as the GPU Manager already said. With
    no card ticked for AI nothing is hidden, and the help text now says so.
  - The native Steam menu entry only shows when native Steam is installed
    (TryExec=/usr/bin/steam).
- NetworkManager survives being restarted. Devuan's init script stops it and
  starts it again at once, before the system bus has released its name, so the
  new NetworkManager quit with "Service already taken" (2 of 5 restarts in a
  test VM) and the machine had no network until a reboot. The 11.26.x -> 12.26
  upgrade restarts it, so both upgraded test machines lost their network.
  spaced-mate-default-settings now diverts Devuan's script to
  /usr/lib/spaced-linux/network-manager.init.distrib and installs a wrapper that
  waits (at most 10 s) for the name to be free before starting: 10 of 10
  restarts in a VM kept the network.
- Upgrading from 11.26.x (issue #451): those releases point APT at a Devuan
  mirror that has shut down, so their Spaced Update cannot refresh. Run this
  once in a terminal, then use Spaced Update as usual (it is also in
  `docs/old-mirror-fix.txt`; the upgrade gates run exactly this command):

  ```
  grep -rlZ mirror.hootsoftware.com /etc/apt | sudo xargs -0r sed -i 's#http://mirror\.hootsoftware\.com/devuan/merged#http://deb.devuan.org/merged#g'
  ```

  12.26 itself uses deb.devuan.org and repairs any leftover entry on its own.
- `spaced-wallpapers` is now `2026.12-1`: it adds the Hyprland and Sun
  wallpapers, so it needs a new version (the APT repository refused to
  replace the published `2026.10-2` bytes).
- Security: the X server on the ISO is rebuilt from Devuan's 21.1.26, which
  fixes eight X server CVEs (CVE-2026-109091 to -109096, -109903, -109904).
  Devuan removed the 21.1.25 source, so the 12.26 build could not fetch it.
  Installed systems already receive 21.1.26 from Devuan.
- The GPU Manager's "Move my screen" can no longer leave a black screen
  (issue #439): the Move page offers one button - "Prepare and shut down"
  (or "Prepare and restart" when the screen is already plugged into the
  target card) - that stages the trial and powers the PC off, so the cable
  is only ever moved while it is off; no card's outputs are enabled on a
  running X. The three-minute keep window starts at the login, not the boot,
  a generous boot cap reverts the trial when nobody logs in, and a hard
  reset does not burn the window. The revert says which socket the cable
  must return to, and the window manager forces one full repaint once
  Compiz is up after a move. After a confirmed move onto a 4K-or-wider
  screen that still runs 1x scaling, GPU Manager asks once to make
  everything twice as big (window-scaling-factor 2), remembers the answer
  in ~/.config/spaced/ so it never asks again, and offers "Log out now"
  or "Later" because programs already open read the new size only at
  start. See `tests/test_gpu_manager.py`.
- GPU Manager roles now apply at login (issue #426/#439): cards ticked for
  AI & compute are exported as `CUDA_VISIBLE_DEVICES` (UUID, PCI order) so AI
  programs see only those NVIDIA cards; the Games card gets render offload for
  Steam/Lutris/Bottles/Wine launches (PRIME for single NVIDIA, DRI_PRIME for
  Mesa, DXVK/VKD3D device name for Windows games). Off cards are excluded.
  Roles apply at the next login; the GPU Manager shows what will apply after
  saving. See `tests/test_gpu_roles_apply.py`.
- The release is one command now: `make release VERSION=<month.year[.n]>`
  runs every build step and gate the per-release scripts used to hard-code
  (the previous release is derived from the newest `v*` tag), with
  `DRY_RUN=1` to list the steps without building and `VDI=1` for the
  try-out image; the per-release scripts are stubs that point at it (#450).
- A machine that does not boot after a kernel update comes back up on its own
  (issue #449 item 3): the GRUB default is now `saved`, the kernel install hook
  `zz-spaced-boot-once` records the previously good entry and boots the new top
  entry once (`grub-reboot`), and the late sysvinit script `spaced-boot-good`
  marks that boot good. When the update did not boot, the next boot uses the
  previous saved entry by itself and the desktop shows "Spaced started the
  previous system because the update did not boot. To go back fully, open
  Timeshift and restore the newest "Spaced update" restore point." with an
  Open Timeshift button (a one-click Undo in Spaced Update follows in 1.26).
  sysvinit only; `tests/test_boot_fallback.py` covers the hook, the init
  script and the notice with fakes.
- Spaced Update takes a Timeshift restore point before every upgrade (issue
  #449 item 1): a `Spaced update:` snapshot is taken after the plan is accepted
  and before anything is downloaded, only the three newest update snapshots are
  kept, and a failed snapshot stops the update before any install with an offer
  to update anyway ("Update without a restore point", or the helper's
  `--no-restore-point`). Timeshift excludes `/home` by default, so only system
  files are snapshotted; a machine without Timeshift updates without asking.
  See `tests/test_update_restore_point.py`.
- Repair the Audacious Flatpak's chosen audio output at login. A fresh
  `org.atheme.audacious` (4.6.2) probes output plugins and always accepts
  its PipeWire plugin - that plugin's `init()` never connects to a server,
  and it sorts ahead of PulseAudio - so on Spaced's PulseAudio-only systems
  the new registry enables `pipewire.so`, and playback dies with "Error
  opening output stream" while other players work. When no PipeWire server
  answers and the app's registry enables `pipewire.so`, Spaced now switches
  only that one setting to `pulse_audio.so` at login (backup kept, one line
  logged to `~/.cache/spaced/`), and changes nothing otherwise. See
  `docs/fixes/audacious-pipewire.md` for the measured confirmation and a
  drafted upstream report; `tests/test_audacious_pipewire_fallback.py`
  covers the four cases.
- Add `spaced-mirrors` so the Spaced apt mirror can be seen and set (issue
  #451): `spaced-mirrors show` prints the Spaced source and its mirror, and
  `spaced-mirrors set URL` rewrites only the Spaced source URI (http/https
  only), leaving customized sources and every other repository alone;
  documented in `docs/MIRRORS.md`.
- The idle benchmark no longer counts its own sampling as the guest's context
  switches: guest-probe.sh sleeps once inside the idle window instead of polling
  every second, and release-measure.sh takes its io and interrupts snapshots
  outside the /proc/stat window (#424).
- APT now uses Devuan's official deb.devuan.org mirror; updates repair
  systems that pointed at the retired mirror.hootsoftware.com (#451).
- Add the Hyprland theme (issue #445): a Windows 7 Aero Dark remix with a
  violet palette, a thin 26 px translucent top panel, and Cairo Dock. It ships
  GTK2/GTK3/Metacity themes, violet-tinted folder icons, rhY's violet nebula
  wallpaper, its own panel layout, and a registry entry, and joins the theme
  gates, palette helpers, and docs counts.
- Upgraded systems now also get the Spaced-branded printer test page
  (issue #441): it ships in `spaced-mate-default-settings`, whose preinst
  dpkg-diverts cups-filters' `/usr/share/cups/data/default-testpage.pdf` to
  `default-testpage.pdf.distrib` (postrm removes the diversion on removal).
- Flatpak apps and runtimes without a version number are updated again.
  Locale, Codecs and GL extension runtimes carry no version at all, so the
  version comparison of crhy/spacedupdate#16 could never decide them and they
  were never offered; Spaced Update now falls back to flatpak's own
  commit-based update query for refs whose version is unknown on either side,
  and still never offers an equal or older build. See
  `tests/test_flatpak_versionless_updates.py`.
- The tray sits left of the volume icon, so no empty strip between them.
  mate-panel reserves a 10 px drag handle on the left edge of the tray slot
  (`HANDLE_SIZE` in `panel-applet-frame.c`); with the volume applet on the
  left, that handle left a 10 px empty strip between the two icons on every
  theme. The two positions are swapped in every layout file (twelve,
  including Hyprland), and a one-time migration in `spaced-panel-arrange`
  reloads both applets on the next theme switch on desktops that already
  exist, so upgraded systems lose the strip too.
  `scripts/vm/panel-tray-gap-probe.sh` measures the gap headlessly and
  `tests/test_panel_tray_gap.py` covers it. See `docs/matepanel.md`.
- Hyprland glass is opt-in by window class (issue #445): Compiz now frosts
  only the windows that suit it — the terminals (Mate-terminal,
  Xfce4-terminal, Tilix), the file manager (Caja), the text editor (Pluma),
  the MATE settings dialogs and the Spaced apps — while games (rhYciv),
  Steam, Wine, browsers, video players, image viewers and Office stay fully
  opaque, so the desktop no longer shows through a running game and
  translucency + blur no longer cost frame rate on every window. The dock
  keeps 78 % and the Brisk menu 85 %; a leftover catch-all from an
  unreleased dev build is removed on the next theme apply. The shipped
  Compiz 0.8.18 evaluates type/state/xid/rgba matches only, so the class
  rules take effect once the compositor learns class matching. See
  `tests/test_hyprland_theme.py`.
- Window frames follow the desktop HiDPI scale on every theme (issue #445).
  gtk-window-decorator forces GDK's window scale to 1, so Marco drew the
  title-bar glyphs at their 19x19 PNG size and the buttons at their XML size
  while a 2x desktop already doubled the title text and corner radii: tiny
  glyphs in a tall bar. `spaced-window-frame-scale` now regenerates scaled
  frame variants under `~/.themes` (which Marco searches before the system
  theme directories, so the decorator's command line and Marco's live theme
  reload stay untouched) before the decorator starts: the frame geometry
  doubles, the glyphs draw from shared 38x38 artwork and centre themselves at
  any scale, and a user's own `~/.themes` directory is never touched. A scale
  change applies at the next decorator start, like the dock preset.
  `tests/test_hyprland_theme.py` covers the variant, the cleanup and the
  user-directory guard.
   rules take effect once the compositor learns class matching. See
   `tests/test_hyprland_theme.py`.
- Hyprland blur follows the desktop's graphics (issue #445): when the card
  driving the screen is built-in — or has under 2 GB of dedicated VRAM —
  and the screen is wider than 2560 px, Compiz blur stays off while the
  dock and menu keep their translucency, and a plain-words notice says why
  once. A `~/.config/spaced/hyprland-force-blur` marker forces blur back
  on. See `tests/test_hyprland_theme.py`.
- NVIDIA's repository is disabled again once the driver install is verified
  (docs/ROADMAP.md a05-3): `spaced-nvidia-helper` enables it only inside the
  guarded transaction, so a later `apt full-upgrade` cannot replace a working
  driver with a newer, unchecked branch. The GTX 10-series legacy lock and the
  recovery path are unchanged. See `tests/test_nvidia_repo_disable.py`.

## 11.26.4-2 - 2026-12-02

Delivered to installed systems through the `11.26.4-2` APT packages
(`spaced-meta`, `spaced-mate-default-settings`, `spaced-themes`,
`spaced-nm-focus`). The 11.26.4 ISO and the reported release version are
unchanged, so no new ISO is required.

- Keep the documents portal alive for Flatpak. A portal filesystem mounted
  under `/run/user/.../doc` can go missing while `xdg-document-portal` keeps
  running - a crash, a lost mount, or a session that never got it at login.
  Since every Flatpak copies that path into its sandbox at launch, the next
  start then fails with `bwrap: Can't find source path ... /doc/by-app/...`
  (LibreOffice would not open, and attaching files in Telegram Web failed),
  and only restarting the app or logging out and in fixed it. A Spaced
  document-portal guard now checks that mount once at login, before any app
  starts, and every 15 seconds while the session lives; a lost or frozen
  mount is dropped and the portal is restarted, and the repair is logged to
  `~/.cache/spaced/portal-guard.log`. `tests/test_portal_guard.py` tests the
  repair (missing mount, dead mount, second instance) with fakes.

## 11.26.4-1 (APT package revision, unreleased)

**Fixed**

- Spaced Update now authenticates once per update run (crhy/spacedupdate#19,
  ported into this repository's shipped updater). The first admin action opens a
  single polkit prompt (`pkexec spaced-update-helper auth`), which primes the
  invoking user's sudo timestamp; every later privileged step (selected apt
  install, system Flatpak update, full system update, cleanup) reuses that
  cached credential through `sudo -n` and never opens another dialog. Closing the
  window stops the keep-alive. The read-only refresh stays a separate,
  password-free pkexec so checking never prompts (issue #277). Delivered as an
  APT package revision of the 11.26.4 line.
- Spaced Update now offers an installed crhy app whose newer version sits in a
  remote it was not installed from (crhy/spacedupdate#16, ported here). It
  stopped trusting `flatpak remote-ls --updates`, which compares an installed ref
  only against its recorded origin remote, and instead lists each enabled remote's
  versions and each installation's installed versions, offering an app when a
  remote of that installation carries the same application and branch with a
  strictly newer version. Delivered as the same APT package revision.

## 11.26.4 - 2026-11-26

**Added**

- The benchmark harness issue #424 needs before any cross-OS measurement can
  happen. `scripts/vm/bench/guest-probe.sh` prints the same metric names
  `scripts/vm/qemu/release-measure.sh` reports for whatever machine it runs on,
  reading `/proc` and its own clock only and printing
  `SKIP: <metric> not available on this distro` where a distro cannot provide
  one; `scripts/vm/bench/run-bench.sh` walks `scripts/vm/bench/matrix.conf`,
  boots each ISO through `common.sh`'s `build_common_args`, copies the probe in
  over the forwarded SSH port and writes one TSV row per OS under `build/bench/`,
  reporting `SKIP: <label> no iso at <path>` and a final
  `RESULT: measured=<n> skipped=<m>` instead of hiding a partial matrix; and
  `scripts/vm/bench/compare.py` (stdlib only) turns the rows into one table per
  metric with the best value marked, `not measured` in every empty cell, and an
  SVG bar chart, refusing to rank a metric with data for fewer than two OSes.
  `docs/VM-BENCHMARKS.md` records what is still open on #424: the 5-10 distro
  ISO matrix, installing and booting those distros, and the "adjust until 1st
  place" loop. The harness landed before any other operating system's image
  existed on the build machine, which had no general network; the ISOs arrived
  with the sweep below.
- The sweep issue #424 asks for: `run-bench.sh` now boots every
  `scripts/vm/bench/matrix.conf` ISO in a fresh KVM VM (4 vCPU, 8 GiB, 40G
  qcow2 virtio disk under `/media/rhy/data/bench-vms/<label>/`, `-display
  none`, VNC and QMP on 127.0.0.1 only), refuses to start with less than
  `BENCH_FREE_MIN_GB` (15) free on that device, and destroys the VM and its
  disk when that OS finishes, so the nine ISOs (Spaced, Debian, Mint, Fedora
  MATE/Compiz, Ubuntu, Zorin, CachyOS, Void, MX) run one machine at a time
  and nothing is left on disk. Live ISOs without SSH are driven by typing one
  command into the live desktop through QMP (`scripts/vm/bench/qmp-type.py`;
  `ctrl-alt-t`-style terminal shortcuts and root commands are recorded per
  distro in `matrix.conf`), which fetches `guest-probe.sh` and
  `guest-bootstrap.sh` from a host HTTP server on `10.0.0.2`/`10.0.2.2` and
  posts every result back to `http-report.py`; Spaced itself answers SSH and
  uses that. Each row carries the f093 probe metrics plus a capped Phoronix
  Test Suite run (`scripts/vm/bench/guest-pts.sh`), the host load while that
  row was measured, and whether Strata was running, because those numbers are
  only honest with the noise recorded.
- `scripts/spaced-init-gen` derives a sysvinit init script from a supplied
  systemd `.service` unit for software that no longer ships one (#431). It reads
  the unit as text only (`Description`, `After`/`Wants`, `Type`, `User`/`Group`,
  `PIDFile`, `ExecStart`/`ExecStop`) and writes an init script in the image's
  hand-written style (`### BEGIN INIT INFO`, `start-stop-daemon` start/stop with
  `--chuid`, and `restart`/`force-reload`/`condrestart`/`status`), refusing to
  emit anything for a unit with no `ExecStart`. It is a build/host aid in
  `scripts/` only: it never invokes, installs, enables or names systemd at
  runtime, and stays out of the image. `.socket`/`.timer`/`.target` units and
  `Restart=` supervising loops are not handled yet.
- Begin the Spaced Sound Manager naming layer for #429:
  `overlays/usr/lib/spaced-linux/spaced_sound_names.py` (stdlib only, importable
  with `PYTHONPATH=overlays/usr/lib/spaced-linux`, no audio server or system
  settings touched) turns a raw device descriptor into a friendly name and one
  fixed icon kind — speakers, headphones, microphone, webcam, hdmi_output or
  digital — preferring a stable port/media field over the driver string, so
  "HD-Audio Generic" names as speakers by its port and "HDA NVidia" names as an
  HDMI output carrying the GPU it drives. An unrecognised device falls back to
  its raw name with no icon kind (the panel then uses the generic icon, never a
  PCI card). `tests/test_sound_device_names.py` fixes the representative names
  from DESIGN.md §4. Headless naming only: no GTK/UI, colours or theme yet.

**Spaced GPU Manager** (#426, deferred from 11.26.3)

- Choose which GPU drives the desktop from one app (`spaced-gpu-manager`; the old
  `spaced-gpu-driver-manager` and `spaced-nvidia-installer` commands still work).
  A change is a trial: after the reboot it must be confirmed within three
  minutes, otherwise the `spaced-gpu-guard` boot service restores the previous
  configuration by itself, so a GPU that shows no picture never strands you.
  The root helper takes fixed actions only (never paths or commands), needs an
  administrator password through polkit, and refuses while an NVIDIA driver
  reboot is still pending. See `docs/GPU-MANAGER.md`.

- New look, shared by all Spaced apps from now on: a header with the Spaced
  planet logo, tabs with icons, one card per graphics card (vendor chip, role
  label such as "Desktop" or "AI & compute", VRAM bar, PCIe link, display and
  free ports in plain words) and a status footer. Follows the desktop theme,
  light or dark; first paint under a second; no timers while hidden. Intel Arc
  and other vendors' discrete cards are detected by bus position and PCI class.

**Spaced Sound Manager** (#429, new)

- A Spaced sound app replaces MATE Sound Preferences in the menu ("Sound"):
  Output, Input, Applications, Effects and Advanced pages in the same look as
  the GPU Manager. Devices get real names and icons ("LG monitor", "HDMI audio ·
  GeForce RTX 4070 Ti SUPER", "Speakers", "Headphones") instead of driver
  strings, with level meters, volume, connector choice and one-click "Use
  output". Raw ALSA/PulseAudio names only on Advanced. Uses the PulseAudio
  protocol, so it works on PipeWire too; opens a microphone for a meter only on
  the Input page. MATE's classic window stays installed.

**Spaced Bazaar 0.1.16** (spacedbazaar#35)

- AppImage is a third way to install, next to system packages and Flatpak, and
  every app page starts with "Recommended for you": the format that runs best on
  Spaced and why (FreeCAD: the AppImage, because the Flatpak freezes on this
  desktop), with all other formats listed underneath to choose instead.
  AppImages come only from the project's official releases with a matching
  published SHA-256, install to ~/Applications with a menu entry and icon, and
  uninstall cleanly.

**Fixes and release gates** (prepared on 2026-11-25 as an 11.26.3-2 APT revision, shipped in 11.26.4 instead)

- Restore Spaced-to-Spaced and Windows Network discovery after a late network
  connection. The NetworkManager dispatcher now recovers both `smbd` and
  `spaced-wsdd`, refuses to advertise when Samba failed, respects disabled
  services, and closes its lock descriptor before starting a daemon.
- Install the separate `cups-browsed` package, explicitly enable supported LAN
  IPP queue creation instead of inheriting Ceres's `LocalOnly` default, and
  start the printing services on both new and upgraded systems while preserving
  an administrator's active `CreateIPPPrinterQueues` choice.
- Strengthen the two-machine release gate. It now brings the test LAN up through
  NetworkManager without manually restarting Samba/WSDD, then requires remote
  IPP DNS-SD discovery, an automatic CUPS queue, job submission, and receipt of
  a nonempty print document by the other Spaced machine. The clean monthly ISO
  build now runs this gate as a fatal release check and retains its logs.
- Require release-to-candidate evidence before APT publication: a checksummed
  public ISO must complete a real signed-repository upgrade and then pass the
  SMB/GVfs and IPP gate between two upgraded clients. Publication is bound to
  the exact candidate `Packages` index, so rebuilding or changing it invalidates
  old evidence.
- Split the live-image configuration hook into ordered, strict-mode phases,
  remove its redundant rolling-repository install, and inventory upstream
  defaults that Spaced intentionally pins. Rename the expanded two-machine gate
  to `network-services-gate`, retaining the old Samba target as a compatibility
  alias.
- Printing keeps the legacy CUPS browsing protocol off (`BrowseRemoteProtocols none`,
  the CVE-2024-47176 path) beside `CreateIPPPrinterQueues All`; LAN discovery is
  DNS-SD only, and an administrator's own lines are kept.


## 11.26.3 - 2026-11-21

Delivered as the 11.26.3 ISO and through Spaced Update (APT packages `11.26.3-1`,
elogind `257.13-1+spaced11.26.3`, Compiz `+spaced11.26.3`, Spaced Monitor 0.1.10,
Spaced Welcome 0.1.23). Release evidence: `docs/11.26.3-RELEASE-PLAN.md`.

- Keep elogind restart guidance visible on both Spaced Update tabs, including
  recovery advice for lost app networking/audio or an unresponsive Restart
  button. Tell users to wait for package installation to stop before rebooting.
- Prevent the candidate elogind package from stopping/restarting the login
  daemon during upgrade, independently of desktop-settings configure order.
  Preserve fresh-install startup and removal behavior. Starting elogind while it
  already runs is now a no-op, so the upgrade never launches a second daemon. Spaced Update also
  validates session protection before pending package configuration, refusing
  unsafe custom policies without replacing them. Reboot after upgrading to
  activate the new daemon. Real skipped-revision VM upgrades remain a gate
  for #427; generated maintainer-script tests pass.
- Force the red-X cursor theme for PATH-based xkill launches without changing
  the user's desktop cursor preference (#422). The same red X also ships in the
  `default` cursor theme, which X falls back to for any theme without its own
  xkill cursor, so even `/usr/bin/xkill` started directly shows it; the
  close-window hotkey calls the wrapper by its full path. Private Xvfb pixel
  tests verify both the wrapper and plain `/usr/bin/xkill` with Adwaita selected.
- Apply OrcaSlicer's scoped WebKit rendering overrides at login and after a
  matching Flatpak installation (#423). Record completion only on success;
  failures remain retryable. Real application workflow validation is pending.
- Apply a per-user FreeCAD Flatpak workaround for the Qt accessibility logging
  deadlock (#425), covering both installation scopes without disabling
  accessibility. Preserve unrelated overrides; custom Qt logging rules and
  symlink-managed overrides require manual review. Application validation remains
  pending.
- Restore selected-calendar-date contrast using each theme's selection colors
  (#428), including unfocused popups. Real GTK color resolution passes across
  all 13 themes; live panel-popup review remains pending.
- Turn Shift+Super+left-drag back into Fire Writing. The Enhanced Zoom smooth-scroll
  fix takes a screen-wide pointer grab as soon as the Shift+Super wheel chord is
  held, which is needed to beat fractional scroll events to Qt clients, but a
  Compiz grab outlives a whole button press and plug-ins refuse to start while
  another screen grab exists. Fire Writing's own Shift+Super shortcut therefore
  painted nothing over the wallpaper or over windows, while Ctrl+Alt+Shift+left-drag
  worked because that chord takes no grab. The rebuilt
  `compiz-plugins-main` (`2:0.8.18-8+spaced11.26.3`) releases the wheel grab for
  the duration of a press on a button that is not a configured wheel button and
  takes it again when that button comes back up, so wheel scrolling stays
  suppressed and fire paints again. The seeded profile now states the shortcut
  explicitly, and the desktop migration restores it for accounts that carry the
  recorded Ctrl+Alt+Shift workaround without touching any other binding.
- Add the Compiz five-minute tutorial link to the shipped help and website (#158).
- Ship Spaced Monitor 0.1.10: CPU and memory first, then each GPU beside its VRAM, per-device detail views,
  Fahrenheit/Celsius toggle, two-minute histories and session maxima, and no guessed sensor readings; every GPU
  (for example a primary RTX 4070 Ti SUPER, a second RTX 3050 and an integrated Radeon) gets its own cards.
- Ship Spaced Welcome 0.1.23: in the live installer session it explains that Spaced Linux must be installed and the
  computer restarted before applications can be installed, instead of failing.
- Rebuild Compiz (2:0.8.18-9+spaced11.26.3) and compiz-plugins-main (2:0.8.18-8+spaced11.26.3) so the fire-writing
  and screenshot fixes reach every installation and sort above earlier test builds.
- Include `cryptsetup-initramfs` and verify encrypted-root crypttab mappings
  against Calamares's LUKS UUID (#420). Repair missing mappings with a real
  passphrase fallback; reject conflicting mappings and missing referenced
  keyfiles. Encrypted BIOS/UEFI installation validation remains pending.

## 11.26.2 - 2026-11-14

Built as the 11.26.2 ISO and `11.26.2-1` APT packages. This quick patch
release repairs the regressions reported after 11.26.1 in issue #419.

**Fixes**

- Make selected elogind updates atomic in Spaced Update. Selecting any one of
  `elogind`, `libelogind0`, `libelogind-compat` or `libpam-elogind` now adds
  every installed member of that exact-version family to the same transaction,
  instead of asking APT to solve an invalid partial upgrade. Other selected
  packages are unchanged, and the existing session guard still prevents an
  elogind update from tearing down the running desktop. The backport version is
  derived from the OS version so all four packages in this ISO and its signed
  repository carry the exact `+spaced11.26.2` suffix.
- Turn Compiz Fire Writing back on for upgraded accounts. The versioned,
  idempotent desktop migration activates `firepaint` without replacing any
  other Compiz plug-in choice and fills in only missing Fire Writing settings.
- Keep the red Spaced `xkill` cursor when a Spaced metatheme is selected. Every
  Spaced metatheme now names `Spaced-Cursors`; existing accounts are migrated
  only when a Spaced GTK theme is paired with the old `Adwaita` cursor, so a
  deliberately selected custom cursor is preserved.
- Reap the settings watchers stopped by the theme monitor. Its shutdown path
  now waits for every child it kills, and the live-image gate checks that theme
  switching does not leave zombie `gsettings` or theme-monitor processes.
- Add an isolated two-machine Samba release gate. It boots two copies of the
  candidate ISO, creates and discovers a usershare on one live desktop, and
  verifies SMB and Caja/GVfs file round trips from the other before the ISO can
  pass `make iso-smoke`.
- Let Spaced Update finish successfully when it is exercised from a live USB.
  It still refreshes every installed initramfs, but skips `update-grub` for the
  live session's overlay root because that root has no installed boot device
  for `grub-probe` to resolve. Installed systems continue to refresh GRUB.

The one report that Wi-Fi asked for its saved password again could not be
reproduced and has no evidence of a stored-connection change, so 11.26.2 does
not claim a speculative Wi-Fi credential fix.

## 11.26.1-2 - 2026-11-13

Delivered to installed systems through the `11.26.1-2` APT packages
(`spaced-meta`, `spaced-mate-default-settings`, `spaced-themes`,
`spaced-nm-focus`). The 11.26.1 ISO and the reported release version are
unchanged, so no new ISO is required.

**Known issue:** restart your PC right after the 11.26.1 update. 11.26.1 is a
large update: it replaces the kernel and the login service (elogind). Save your
work before you start. Once the update finishes, apps can lose network access
and sound until you restart. If **Restart** in the menu asks for your password
or does nothing, open a terminal and run `sudo reboot`.

- Keep the desktop alive through a login-service update. An `elogind` package
  upgrade used to stop and start the login service, which dropped the running
  session, emptied your session folder under `/run/user`, and left Flatpak
  applications such as Brave without name resolution or sound until the PC was
  restarted. A Spaced session guard now refuses only those stop or restart
  requests while a desktop is running; the updated login service starts at the
  next restart.
- The guard leaves every other service alone, always allows a start, is never
  installed over a policy script the administrator already owns, and is removed
  together with the package that installed it.
- An update that replaces the kernel or the login service still needs a PC
  restart right afterwards, exactly as the 11.26.1 notes say; this revision only
  stops the update from breaking the session you are already using.
- The website now tells people the install stick is also a rescue disk. The home
  page has a section for it - what it can fix, the tools it carries, a screenshot
  of GParted on the live stick taken from the released ISO, and a link to the
  rescue guide - and the download steps say the same ISO works as a rescue stick.

## 11.26.1 - 2026-11-13

Built as the 11.26.1 ISO and `11.26.1-1` APT packages. The source gate runs 429
unit tests and three GTK integration tests; the signed repository candidate
passes payload, 157 runtime dependency, trust/tamper and historical full-upgrade
checks. The ISO passed four live boot smoke tests, 35 live-image checks and a
five-round reboot loop; the VM upgrade, the installer reuse run and what is
still untested are in `docs/11.26.1-RELEASE-REVIEW.md`.

**Fixes**

- Repair a damaged Flatpak portal permission database without hiding unrelated
  Caja locations from applications (#408).
- Keep new, moved and hot-plugged Caja desktop icons inside the current monitor
  work area, including after the panel layout changes (#406, #407, #412).
- Restore a purpose-built X cursor for `xkill` (#414). The cursor is installed
  only as the Xcursor `pirate` action, so ordinary close buttons and pointers
  are unchanged.
- Add a Caja **Set as Wallpaper…** action that safely retains a private copy,
  recommends crop or fit from the image and screen ratios, and lets the user
  choose the final placement (#303).
- Hide Easy Effects from Spaced Bazaar while the distribution uses PulseAudio;
  its required PipeWire audio path is not supported in 11.26.1 (#397).
- Include Spaced Monitor 0.1.9. It adds About/version information, compact
  three-column hardware cards, and detailed double-click views (#4, #5, #6).
  Process stop controls use the existing red X only for protected session or
  system processes and an orange X for ordinary processes.
- Include Spaced Welcome 0.1.22. Its reviewed recommended set is Spaced Bazaar,
  Brave, LibreOffice and VLC; optional audio, RGB, voice and game applications
  remain individually available. The suggested-install button is visibly
  highlighted without animation (#11).
- Quiet the display power watcher and end it cleanly. It reconciles the X
  display power state every five minutes instead of every thirty seconds, and
  stopping it at logout now closes the settings and screensaver monitors it
  started instead of leaving them running in the session. The "Never" display
  sleep choice is unchanged.
- Keep login quiet and responsive. A system whose graphics cannot start the
  desktop no longer burns processor time offering its recovery dialog in a
  tight loop, and registering the signed application sources at login no longer
  asks Flatpak the same question twice per source.
- Stop a restarting theme monitor from re-theming the desktop. The monitor is
  still restarted whenever it dies and re-arms its setting watchers, but only
  the first monitor of a session restores the panel, dock, wallpaper and
  palette, so a monitor that keeps crashing no longer rewrites them forever.
- Make the NVIDIA startup report quick and honest. It stops re-checking a
  half-started desktop after one minute instead of possibly an hour, a login with
  no pending driver install no longer loads the dialog toolkit, **Restore
  Graphics and Reboot** now reports why the recovery stopped instead of staying
  silent, **Keep System Running** is remembered so the same modal does not
  return at every login, and the driver manager's **Copy Log** keeps the failure
  reason.
- Keep the spreadsheet shortcut from silencing the desktop. Ctrl+Alt+C now
  checks that a spreadsheet program is installed before touching the audio, so a
  system without one reports that it is missing and keeps playing sound instead
  of staying muted.
- Straighten three small desktop helpers. A shortcut that names a program in the
  current folder now runs that file instead of a program of the same name found
  elsewhere, the graphics report says "no Spaced session processes are running"
  instead of calling that a failed check, and a misused wallpaper dialog now
  prints how it is used.

**Safety and reliability**

- Stop an unhealthy APT transaction before it can unpack packages. Spaced
  Update now preserves and displays failed solver output, checks dependency and
  dpkg state before and after an update, and installs an APT transaction guard
  for command-line upgrades. APT repository publication must pass historical
  upgrade fixtures so a dependency regression like #415 cannot silently recur.
- Keep an update from stalling on one cosmetic step. A failed LightDM settings
  migration, crash-directory creation, daemon core-limit append or Samba
  usershare tweak no longer leaves the desktop or release metapackage
  unconfigured, so the next upgrade is not blocked (#415).
- Report Spaced Update cleanups truthfully. A cache-only cleanup now says the
  package cache was cleaned instead of announcing that unused packages were
  removed, and a failed cleanup always shows its message however long the
  command output was. A cleanup with only cached downloads to free now asks to
  clean the package cache, and selected installs report administrator warnings.
- Backport the upstream elogind fixes for the reboot-helper crash and XML entity
  lookup failure (#409). The privileged package build passes all 271
  chroot-safe upstream tests, and the installed-VM reboot gate is recorded in
  the release review: the 11.26 image segfaulted in every reboot round, the
  11.26.1 image rebooted five rounds and powered off with no segfault.
- Recover a graphics driver installation that was interrupted. A power loss or a
  stopped driver install no longer leaves the machine with Nouveau blocked and
  no automatic way back: **Restore Graphics** now recognises the unfinished
  transaction, says the previous installation was interrupted, and undoes the
  driver changes it had already made.
- Run daily maintenance on machines that are switched off at night. `anacron`
  is now installed, so crash-report pruning, log rotation and the other daily
  jobs run at the first boot after their due time instead of only when the
  machine happens to be awake at the fixed morning `cron` time.
- Expire the signed update repository when it stops being published. The
  generated `Release` now carries `Valid-Until` 180 days after its `Date`
  (`SPACED_APT_VALID_DAYS` overrides it), so a frozen or replayed copy of the
  archive is refused instead of accepted forever. The repository must be
  republished at least every 180 days, even with no package change.

**Live USB and installer**

- Guarantee that a separate or reused `/home` in Calamares' final partition
  plan reaches the installed `/etc/fstab` (#413). A post-write guard repairs
  the one exact missing entry and stops safely if the selected home vanished,
  became ambiguous or cannot be identified.
- Protect a reused `/home` during installation. The live account is now removed
  without its home directory whenever `/home` is a separate partition, so a
  "reuse my installation" install can no longer delete the previous system's
  files. Installed systems also no longer inherit the live image's SSH host
  keys, and a slow `update-grub` no longer reports a finished install as failed.
- Boot the failsafe entries from Ventoy and other loopback media. **Safe
  Graphics** and **verbose boot** now pass `findiso=` like the default entry
  instead of stopping with no live file system found. The text login banners now
  name 11.26.1, and unused Calamares artwork, an invalid MATE monitor file and
  the repository's `.gitkeep` placeholders no longer reach the image or a new
  user's home.
- Make the live USB a rescue system. The stick carries GParted, TestDisk,
  PhotoRec, ddrescue, `smartctl`, `cryptsetup`, `lvm2`, `ntfs-3g`, `exfatprogs`
  and `parted`, and a `Live session passwords.txt` note on the live Desktop
  states the live user and root passwords. The rescue tools stay on the stick:
  the installer removes them and updates no longer pull them in, so an installed
  system does not get them, including GParted, which earlier releases also
  installed to the disk; installed systems keep the GParted they have. The
  note and the live accounts disappear from an installed system.

**Under the hood**

- The release gate now runs every test in the tree, and four holes found in it
  were closed, so a shipped script or desktop file that stops matching its
  documentation fails the build instead of passing unnoticed.
- The privileged elogind package build now runs its upstream test suite the same
  way every time, so the 271-test result can be reproduced rather than taken on
  trust.
- Pin the released Welcome and Monitor source archives by SHA-256 and reject a
  release build if either component tag, version or archive digest drifts.
- Four new installed-system tests record how a release is proved: a reboot loop
  that looks for the elogind crash, a live-ISO check of what is on the image,
  a full Calamares install that reuses a `/home` partition, and a real upgrade
  from the previous release against the signed candidate repository.
- The website may only advertise a download once the ISO behind it exists and
  its checksum is read from that ISO; the page now also carries smaller images
  and corrected help text, headers and links.
- Documentation was corrected to match what the tree actually does, and the
  missing pieces were written: an upgrade guide, a release checklist,
  contributing and security policies, a documentation index, a bug report
  template, and a roadmap of everything the 11.26.1 audit left open.
- Spaced's own sources moved to the rhY License 1.0, with the GNU GPL-3.0-or-later
  as an alternative, so the freedoms stay with the same terms or with GPL.

## 11.26 - 2026-11-06

Prepared for the first November 2026 ISO and `11.26-1` APT packages.

- Include Spaced Monitor 0.1.8 in both the ISO and signed APT archive, with
  Fahrenheit temperature support, clearer process names, reliable card
  maximize/restore interaction and correctly refreshed network addresses.
  Hardware cards keep updating on systems without a supported GPU, closing
  the window exits the application, and the Overview scrolls instead of
  clipping in small windows.
- Make the desktop theme bridge resilient to monitor restarts and abandoned
  processes, extend coordinated libadwaita colors across all supported themes,
  and synchronize RustDesk's supported light/dark preference for native and
  Flatpak installations (#398, #403).
- Clean up the entire theme worker process group after a crash, and preserve
  unrelated RustDesk preferences when updating commented or quoted TOML files.
- Match Papirus fallback icons to both application and panel brightness, mute
  disabled labels consistently, and restore visible slider outlines across
  light and dark themes. Add GTK rendering-state regression checks.
- Treat the Windows XP and GeoWorks panels as dark, so their tray icons stay
  visible. Use dark Linux Light volume icons on its light panel, and a dark
  disk icon in Caja's sidebar for themes with a dark panel over light windows.
- Refresh exported user-local themes when nested assets change, including
  same-size CSS updates with preserved timestamps. Retry failed exports
  instead of recording them as successful and leaving stale theme copies.
- Rebase the X server on Devuan `2:21.1.25-2devuan1`, retaining Devuan's
  video-driver ABI compatibility patch while removing the obsolete source URL
  and duplicate local patch (#401).
- Measure new Caja desktop icons before positioning them, backporting upstream
  commit `333e272` so overflowing Gigolo volumes wrap within the active monitor
  work area. Repair older saved positions against top-panel and per-workspace
  layouts, and validate Caja and Brisk Menu through the live desktop smoke path
  (#389, #404).
- Replace Alacarte with Mozo throughout the default menu, migration, packaging,
  and Brisk Menu editor integration (#391).
- Launch executable text files as programs by default, while leaving users free
  to change Caja's preference (#388).
- Reset and refresh the X display before LightDM's greeter starts, and use the
  full-resolution Spaced medallion for the default account avatar (#384, #393).
- Keep keyboard focus off the Spaced Update What's New expander when the window
  opens (#392).
- Install `unrar-free` so Engrampa/Caja can extract RAR archives from the
  context menu (#400).
- Retain GDebi as the default `.deb` handler and the GUI workaround for local
  package installation (#399). Manually running APT on a package in a private
  directory can still print its harmless `_apt` permissions warning; APT's
  sandbox remains enabled.
- Pin and stage SpacedBazaar's signed catalog with its Easy Effects install-state
  correction, so completed transactions refresh to the installed state.
  Bazaar 0.1.15 also follows live Spaced light, dark and colored palettes.
  Easy Effects itself needs PipeWire; 11.26 keeps PulseAudio, so Easy Effects
  installs but cannot process audio. #397 stays open for a later PipeWire move.
- Add `pulseaudio-module-bluetooth` so Bluetooth headsets and speakers work
  with the shipped BlueZ stack, on new installs and through the APT update.
- Retain the removal of the Brave managed default-browser policy. The separate
  minimize/draft-loss report could not be reproduced (20 minimize/restore
  cycles kept drafts intact) and remains open, needing reproduction (#380).

## 10.26.8 - 2026-10-31

Prepared for the 10.26.8 ISO and `10.26.8-1` APT packages. This release is
limited to the verified changes below. The one-off greeter report (#374) and
the unreproduced minimized-window/data-loss report (#380) remain open and are
not claimed as fixed.

- Persist Caja’s Show Hidden Files choice in Caja itself, covering window
  closure and process restart (#379).
- Make Brisk Edit Menus open the installed Alacarte editor. Add Change Menu
  Icon and Restore Default Menu Icon actions for the panel button (#379).
- Consume high-resolution wheel events while the configured Compiz zoom
  modifiers are held, preventing simultaneous Qt application scrolling (#371).
- Pin released Spaced Welcome 0.1.21, which fixes Flatpak remote creation
  during suggested-app installation (#381). Expose the sysvinit D-Bus machine
  ID at `/etc/machine-id` in the live image for AccountsService clients.
- Remove the managed policy disabling Brave’s default-browser setting, a
  trigger of an upstream settings crash. The separate minimized-window/data
  loss report remains unresolved (#380).

## Component releases - 2026-10-30

- Publish Spaced RGB 0.1.0 as a standalone GitHub release and a signed Flatpak
  in Bazaar’s `spaced-github` catalog.
- Add Spaced RGB to suggested applications in Spaced Welcome 0.1.20, delivered
  through its standalone release and the Spaced APT repository.

## 10.26.7 - 2026-10-26

Prepared for the 10.26.7 ISO and `10.26.7-1` APT packages.

- Keep package maintainer scripts connected to their normal stdout during a
  Spaced Update. APT progress now uses a dedicated file descriptor instead of
  stdout, preventing DKMS and other post-install scripts from failing with
  `Bad file descriptor` during a large upgrade (#373).
- Preserve each user's **Show Hidden Files** preference. The first-login
  repair no longer resets Caja's setting after the user changes it (#361,
  #372).
- Enable Compiz Window Previews for new and existing accounts, fixing stale
  taskbar thumbnails without replacing any other Compiz preference (#350).
- Name Compiz screenshots with the capture date and time and add a numeric
  suffix when two captures happen in the same second (#362).
- Add conservative default global shortcuts for Voxa, xkill, audio mute,
  screen lock, LibreOffice Calc, the shortcut list and Sound Preferences.
  Existing bindings and commands are never replaced (#351).
- Make MATE's custom-shortcut application chooser store the desktop ID through
  `gtk-launch`, and add a file chooser for scripts and ordinary files (#351).
- Add Properties, Uninstall, Check for Updates and Change Icon actions to
  Brisk's application context menu. Package operations stay type-aware for
  Flatpak and native applications, and custom icons are per-user (#354).
- Make the menu's application-editor entry open the installed Alacarte editor
  instead of offering to install MenuLibre. Existing accounts are migrated,
  and SVG images remain associated with the installed Eye of MATE viewer
  (#372).
- Keep a currently loaded and working NVIDIA driver unless the user explicitly
  chooses to replace it. This prevents the driver manager from replacing a
  working legacy or Tesla branch merely because a newer repository candidate
  exists (#334).

## 10.26.6 - 2026-10-23

Prepared for the 10.26.6 ISO and `10.26.6-1` APT packages. Includes the
Samba network-ready fix first delivered as `10.26.5-3` (#344).

- Keep Compiz running when changing themes. Protecting window-decoration
  pixmaps during import fixes a race that could switch the session to Marco,
  reproduced during Windows 7 theme selection in VirtualBox.
- Restart reliably after removing the installation medium. A small resident
  input handler survives the loss of the live filesystem and Xorg, so the
  final key press or mouse click can still restart into the installed system.
- Backport MATE Caja's upstream fix for moving a file between filesystems
  after renaming it in the conflict dialog. Caja now preserves the chosen
  name instead of asking about the original conflict again (upstream PR #1888).
- Qt and LibreOffice applications follow the Spaced theme again. The theming
  variables in `/etc/profile.d/spaced-application-theming.sh` never reached
  the desktop because `/etc/X11/Xsession` does not read `/etc/profile.d`; a
  new `Xsession.d` script loads them into every session (#339).
- Right-click the desktop and choose **Change Theme…** to open the theme
  chooser (#346).
- Simpler theme names everywhere they are shown: Windows 7 Light, Windows 7
  Dark, Windows XP, Windows 11 Light and Dark, Mac OS X, Ubuntu, Linux Mint,
  GeoWorks, Android and more. Theme IDs are unchanged, so existing settings
  keep working (#347). The renamed background catalog ships in
  `spaced-wallpapers 2026.10-2`, required by the matching APT packages.
- xkill now shows a big red X with white highlights and a black shadow
  instead of X11's tiny fallback glyph, through a new `Spaced-Cursors` theme
  built on Adwaita (#356).
- New Compiz "paint fire" defaults: finer white fire with more particles and
  Shift+Super+right-click to clear. Existing accounts get them only where the
  Compiz default is still in place (#353).
- Spaced GPU Driver Manager never gives a GTX 10-series (Pascal) card a driver
  newer than the 580 branch, even if NVIDIA's repository is still enabled from
  an earlier run; it installs Devuan's compatible driver or keeps the current
  one (#334).
- New `spaced-open-target` helper for keyboard shortcuts: point a custom
  shortcut at a script, an app ID (Flatpaks included) or any file, and it runs
  or opens it in its default app (#351).
- GDebi is preinstalled and opens downloaded `.deb` packages.
- Smaller ISO: the live filesystem uses 1 MiB squashfs blocks and the x86 BCJ
  filter, measured at 131 MB (8.4%) smaller on the 10.26.5 tree
  (`docs/10.26.6-IMAGE-SIZE.md`).

## 10.26.5-3 - 2026-10-20

Delivered to installed systems through the `10.26.5-3` APT packages.

- Retry Samba after NetworkManager has actually brought an interface up. This
  removes the Wi-Fi boot race that could leave a discoverable Spaced computer
  refusing Windows file-sharing connections until another reboot (#344).

## 10.26.5-2 - 2026-10-20

Delivered to installed systems through the `10.26.5-2` APT packages and
included in the final 10.26.5 ISO.

- Make every newly opened MATE Terminal immediately use the active theme
  instead of inheriting stale colors from its shared factory process. Dark
  presets now use neutral gray on black, and Spaced Light and Dark retain 25%
  background transparency.
- Let the running theme monitor discover presets installed during the current
  desktop session.
- Switch registered wallpapers automatically without MATE Appearance showing
  a separate confirmation prompt.

## 10.26.5 - 2026-10-20

Prepared for the 10.26.5 ISO and `10.26.5-1` APT packages.

- Add **Spaced** and **Compiz** to Enchant's per-user dictionary for new and
  existing profiles, without overwriting words added by the user (#333).
- Remember each PulseAudio card's selected hardware profile, including the
  analog or digital profile chosen for a USB DAC, and restore it after login
  or when the device is reconnected (#336).
- If an OS update fails while configuring packages, repair pending dpkg state,
  validate dependencies and retry the exact transaction once. Persistent
  errors still stop and remain visible; the updater never loops (#337).
- Rename the Nvidia installer to **Spaced GPU Driver Manager**, add a guarded
  Nvidia 580 compatibility path for Pascal/GTX 10-series cards, and include
  the native Radeon/ATI compatibility drivers for older AMD hardware.
- Add polished Spaced Ubuntu, Windows 7 and Windows 7 Aero Dark presets with
  coordinated panel, Brisk Menu, terminal, window-decoration and application
  colors. Improve contrast and cross-toolkit light/dark behavior throughout
  the theme collection.
- Consolidate all Spaced wallpaper files and references under
  `/usr/share/backgrounds/spaced`, eliminating duplicate artwork.
- Refresh the website theme gallery and screenshots.

## 10.26.4 - 2026-10-18

Delivered through the 10.26.4 ISO and `10.26.4-1` APT packages.

- Remove the obsolete deb822 Spaced repository entry after an upgrade only
  when it exactly duplicates the signed package-owned source. Customized
  repository entries are preserved (#316).
- Make Help buttons in Screenshot and the MATE control-center tools open the
  installed MATE manual by including Yelp and `mate-user-guide` (#315).
- Give Caja's inline rename field an explicit dark surface, white text and a
  white insertion caret on the desktop, and use the theme text color for
  rename carets in ordinary Caja windows (#313, #318).
- Exclude Marco's transparent resize area from window screenshots by default,
  removing the unwanted border around captures (#301).

## 10.26.3-2 - 2026-10-15

- Spaced Update (0.2.3) no longer reports "System update failed" when the
  system update succeeded but one of your Flatpak apps could not update, for
  example a locally built app whose source is older than the installed copy.
  It now finishes with a warning and names the app in Technical details.
  Delivered through Spaced Update (APT packages `10.26.3-2`); no new ISO.

## 10.26.3 - 2026-10-14

Delivered through the 10.26.3 ISO and `10.26.3-1` APT packages, with the X
server rebuilt as `2:21.1.25-1devuan1+spaced10.26.3`.

- Fix the desktop not starting on AMD graphics after updating. X server
  21.1.25 changed an internal structure without telling drivers, so the
  amdgpu driver crashed the X server at startup and only a text login
  appeared. Spaced now ships 21.1.25 with the upstream fix (the same change
  as Debian's `2:21.1.25-2`), keeping all of 21.1.25's security fixes, and
  refuses to install the broken `2:21.1.25-1devuan1` from Spaced Update or
  `apt`. If you held the X server packages, run
  `sudo apt-mark unhold xserver-common xserver-xorg-core xvfb` and update;
  remove any `modesetting` workaround file you added afterwards so TearFree
  returns (#298).
- Fix folder sharing with "Everyone" (#297):
  - The Samba service now starts at every boot; before, a reboot could leave
    shared folders refusing connections.
  - Guests can open folders shared from inside your home folder. Home folders
    change from 0700 to 0711: others can pass through to a shared folder but
    cannot list your home.
  - New **Windows Sharing Password** (System > Preferences): Windows 10 and 11
    refuse guest access, so they sign in to your shares with your user name
    and this password.
  - Windows PCs now list Spaced computers under **Network**.
  - Gigolo's Open, and anything else opening a folder, uses Caja again instead
    of VSCodium.
- Spaced Update's "What's new" window now shows the release notes; it was
  empty (#295).
- Website: the ISO fits on a 2 GB USB stick, and the install steps mention F2
  or Delete for the BIOS setup (#296).
- New test tools: `scripts/tests/samba-network-test.sh` checks file sharing
  between real machines, and `scripts/tests/xorg-amdgpu-headless-test.sh`
  checks the X server on an AMD GPU.

## 10.26.2 - 2026-10-08

Delivered through the 10.26.2 ISO and `10.26.2-1` APT packages, with Compiz
`2:0.8.18-9+spaced10.26.2` and Spaced Welcome 0.1.19.

- New Brave profiles get two folders on the bookmark bar instead of five
  separate links: “🚀 Spaced” (project links, each with a symbol, now with
  Voxa at voxaai.me) and “📰 News” (Voat first, then ten news sites ordered by
  how quickly their front pages load) (#278, #289). Existing profiles are not
  changed.
- Link Spaced Linux's DistroWatch page from the Brave bookmarks, the website
  and the README.
- Website: the home page now leads with what a newcomer gets (a desktop you
  can talk to, no account), adds a three-step install section with a direct
  ISO link and checksum, a section for people coming from Windows, and a Voxa
  section.
- Make the minimize, maximize and close buttons easier to hit in all eleven
  themes: each clickable box grows from 24x24 to 32x27 px, the 4 px dead gaps
  between them and the 3 px dead strip above them are gone, and the icons and
  the title bar keep their size. `scripts/tests/titlebar-hit-test.sh` measures
  the boxes on a virtual screen (#279).
- Rebuild Compiz as `2:0.8.18-9+spaced10.26.2` with a fix to its window
  decorator: the click area of each title-bar button was displaced 10 px left
  of and 10 px below the drawn button, so only the lower-left part of minimize,
  maximize and close responded. Source and patch are under `patches/compiz/`
  (#279).
- Turn the remaining Brave reporting off by policy — Safe Browsing, extended
  reporting, metrics, URL-keyed data collection, search suggestions, alternate
  error pages, background mode, default-browser setting, promotional tabs,
  feedback surveys and AI chat — and disable Wallet, VPN and Talk. Private
  windows with Tor stay available (#282).
- Make a selected folder or icon on the desktop easy to see in every theme. A
  rule that keeps the desktop window transparent also erased the selection
  colour, so the selected icon was tinted almost black and its label box
  nearly vanished. Selected desktop items now use the theme's selection colour,
  darkened enough for the white label text, both while the desktop has the
  keyboard and after another window takes it (#275).
- Clicking a magnet or torrent link with no app to open it now asks "qBittorrent
  is needed to open this link. Install it now?" and opens Spaced Bazaar on
  qBittorrent's page when you choose Install. Once qBittorrent or any other
  torrent app is installed, the link goes straight to it (#290).
- "Find More in Software" in the "Open With" window now opens Spaced Bazaar;
  it used to do nothing, because it starts GNOME Software, which Spaced does
  not ship (#290).
- Spaced Update opens on the OS Release page and checks for a new release by
  itself. Checking for updates no longer asks for a password; installing still
  does. The progress bar follows APT's real download and install progress and
  names what it is working on, and "What's new" shows the release notes of the
  version found inside the app (#277).
- Spaced Welcome 0.1.19: buttons say "Open" for an application that is already
  installed and start it, and "Install" for one that is not, on both the Set Up
  and Help & Apps pages, including SpacedBazaar. A red notice at the top warns
  that closing Welcome without installing anything leaves no browser or media
  player (#285). Delivered by the Spaced Welcome release.
- Roboto replaces DejaVu Sans as the default font for applications,
  documents, the desktop and window titles (Roboto Bold). It fits about 12%
  more text on a line at the same line height. Fonts you chose yourself in
  Appearance are kept. `docs/font-comparison/` compares the fourteen
  candidates as the desktop renders them (#286).

## 10.26.1 - 2026-10-04

Delivered through the 10.26.1 ISO and `10.26.1-1` APT packages; wallpapers
use package revision `2026.09-3`.

- Remove the forced GTK3 theme from Flatpak's user-wide environment so GTK4
  applications can use their supported styling (#270). Existing profiles migrate
  once; GTK3 theme files remain available.
- Start new audio profiles at 50%, unmuted, while preserving saved levels (#271).
- Use a graphics-driver authentication description for both AMD and NVIDIA (#269).
- Show the supported Spaced session in LightDM. Retain live graphics fallbacks
  and label the GRUB fallback “Safe Graphics Because Nvidia Sucks” (#268).
- Start Samba once during upgrade so Caja can resolve share permissions (#266).
- Point the System Info menu entry to Spaced's expanded hardware details (#265).
- Default Num Lock to on (#264), stop generating Flatpak desktop shortcuts
  (#263), and default Caja to hiding hidden files with a one-time migration (#259).
- Make Clean System remove downloaded APT packages, and count cached file bytes
  rather than directory metadata (#262).
- Include the GNOME keyring PAM module for password-login unlocking (#260).
- Reduce shipped wallpapers from 55 MB to 13 MB, retaining compatibility paths.
  Include xdg-user-dirs so Compiz's screenshot gesture has a Desktop directory,
  and document the screenshot shortcuts (#261, #158).
- Omit package changelogs and generated APT binary indexes from the ISO.
  Keep licenses, upgrade notes, manuals, translations and hardware support.

## 10.26 - 2026-10-02
The 9.26.4 entries for issues #192, #234 and #235 did not hold on real
hardware. Each is fixed again below with the root cause found and a test
that exercises the real behaviour, not only the configuration text.

- Fix issues #251 and #192: with "Restart now" ticked, Calamares runs
  `spaced-reboot-after-install`, which in 9.26.4 called two methods GTK 3 does
  not have (`set_fullscreen`, `set_decorations`) and crashed before showing
  anything or restarting. The helper now closes the live desktop first
  (stopping `mate-session` so nothing respawns), then covers every monitor
  with a black screen reading "Remove the installation USB medium, then press
  any key to restart." Any key, click or the Restart now button restarts at
  once, and a failure in the prompt still restarts. It grabs the keyboard
  itself because no window manager is left to give it focus, and restarts
  through the `reboot()` system call, which shuts devices down cleanly and
  reads nothing from the removed medium; `/proc/sysrq-trigger` is only a
  fallback, because its emergency restart left one laptop reporting "No
  bootable device" until it was power-cycled.
  `tests/test_reboot_after_install.py` drives the real prompt under Xvfb with
  no window manager; `check.sh` rejects the two missing GTK calls. Needs one
  BIOS and one UEFI install on real hardware to confirm.
- Fix issue #234: selecting a Wi-Fi network puts the cursor in the password
  field. libnma 1.10 compiles out the code that did this, so its dialog
  focused the device combo (new network) or nothing (saved network); the
  9.26.4 Compiz `focus` plug-in does not exist in Compiz 0.8. The new
  `spaced-nm-focus` package ships a small GTK 3 module, loaded only into
  nm-applet through a `/usr/local/bin/nm-applet` wrapper, that focuses the
  password entry when the dialog maps. It is compiled by `make marco` in the
  isolated Ceres build chroot. Compiz now exempts nm-applet from
  focus-stealing prevention, and existing accounts are migrated once
  (`desktop-migration-10.26-v1`) to drop the non-existent plug-in.
- Fix issue #235: the Brisk menu power button shows a power symbol instead of
  a dot. The icon was drawn with strokes, and GTK fills every shape when it
  recolours a symbolic icon. The power and padlock icons are now filled
  outlines, `check.sh` rejects strokes in symbolic action icons, and the live
  image refreshes the icon caches of every Spaced theme.
- Fix issue #227: the first installed user gets UID and GID 1000. The live
  account (UID 1000) is now removed before Calamares creates the user, and
  groups Calamares may create are made system groups. Existing installs keep
  their current IDs.
- Fix issue #256: Preferences > Windows is hidden. It configures only Marco,
  so under Compiz it reported "The current window manager is unsupported".
- Fix issue #253: right-click a folder in Caja and choose Sharing Options to
  share it with Windows computers. `samba` and `caja-share` join `wsdd`; new
  users join the `sambashare` group, and `spaced-meta` adds existing desktop
  users once on upgrade. Samba disables user shares unless `usershare max
  shares` is set, and Debian's `smb.conf` leaves it commented out, so
  `spaced-meta` sets it to 100 unless an administrator chose a value.
- Fix issues #237 and #250 (Spaced Linux part): Spaced Update refreshes each
  Flatpak remote's AppStream before listing updates, so it shows the version
  actually being served. Two causes sit in other repositories and ship
  separately: SpacedBazaar committed its published AppStream with the CI
  user's file ownership, which made every system-wide AppStream refresh fail
  with "Corrupted file object" since 8 September (crhy/spacedbazaar), and a
  new rhYciv release waited up to a day for SpacedBazaar's scheduled rebuild
  (crhy/rhYciv now asks SpacedBazaar to publish at once).
- Require Spaced Welcome 0.1.18 (`crhy/spacedwelcome`). It fixes issue #252
  (rhYciv is described as "Classic 2D strategy game (Civ 2) reimagined in
  high resolution."), gives every suggested app its own Install button
  (crhy/spacedwelcome#10), and offers to install Brave when a web link is
  clicked with no browser installed, instead of opening it in Pluma.

## 9.26.4 - 2026-09-23
- `spaced-wallpapers` is republished as `2026.09-2` with unchanged content.
  Local packages now set every file timestamp to `SOURCE_DATE_EPOCH`, so a
  rebuild from a different checkout reproduces the same bytes.
- Fix issue #239: SpacedBazaar keeps its loading page while the Flathub catalog
  synchronizes, shows progress during that wait, and avoids the brief mostly
  empty screen. SpacedBazaar 0.1.12 is delivered separately through its Flatpak
  origin.
- Fix issue #240: add the missing Python and X compatibility packages required by
  desktop integrations and helpers: `python3-packaging`, `python3-psutil`,
  `python3-xdg`, `xbase-clients`, and `xvfb`.
- Fix issue #242: on the live session, GParted is authorized through pkexec's
  generic `org.freedesktop.policykit.exec` action only when the executable is
  `/usr/sbin/gparted`, and only for the active local live user `user`. The rule
  is live-only and Calamares removes it after installation.
  `tests/test_polkit_rules.py` covers the action, executable path, user guard,
  and the Calamares removal step.
- Fix issue #235: the Brisk menu uses canonical power symbols for shutdown,
  suspend, and related actions across menu surfaces.
- Fix issue #234: Compiz no longer steals focus while the wireless password
  dialog is waiting for input.
- Fix issue #192: the installer now asks users to remove the installation USB
  drive before restarting after installation.
- Fix issue #184: installed Flatpak applications now create real Desktop
  shortcuts while existing user shortcuts and mounted Caja links are preserved.
- SpacedBazaar's CRHY catalog now lists Voxa (the successor of Voice2Text AI)
  and rhYciv. Spaced Welcome is no longer offered as a Flatpak because the
  `spaced-welcome` Debian package is installed by default.
- Require Spaced Welcome 0.1.16 (`crhy/spacedwelcome` v0.1.16), which suggests
  Voxa in place of Voice2Text AI. The ISO pins its published Debian asset by
  SHA-256 in `config/external-artifacts.conf`.

## 9.26.3 - 2026-09-14
- VirtualBox ISO smoke test now exercises the configuration real users get
  (Refs #218). `scripts/vm/virtualbox/smoke-iso.sh` accepts
  `--graphics default|vboxsvga` (`SPACED_VBOX_GRAPHICS`); `default` leaves
  VirtualBox's own graphics defaults in place and records the chosen controller,
  reporting a "Compiz cannot start" outcome distinctly as
  `NO WINDOW MANAGER` (exit 3) instead of timing out. Both profiles now also
  launch the live installer over SSH, wait for a Calamares process and window
  (matched by its X window class, since the branded title is "Spaced Linux
  Installer"),
  screenshot it, and close it without installing. `make vbox-smoke`
  (VBoxSVGA) and `make vbox-smoke-default` (VirtualBox defaults) cover the
  release checklist; VirtualBox stays out of GitHub Actions.
- Fix issue #219: "Activate screen saver when computer is idle" no longer
  unticks itself when display sleep is "Never". Only a real display-sleep
  transition changes screensaver idle activation now; login, unlock and the
  30-second DPMS reconcile only reapply xset, and ticking the box while on
  Never discards the remembered state so it is not flipped back later.
- Prune superseded APT repository revisions before regenerating the signed
  index: `make apt-repo` now runs `scripts/prune-apt-repo.sh --apply` first
  (newest 2 per package plus exact `spaced-meta` pins, `SPACED_APT_KEEP`
  overridable), keeping the 1 GB GitHub Pages site from growing forever.
- Fix issue #190: the Network Servers desktop icon is gray again. The 9.26.2
  hicolor fallback never took effect because Caja requests the
  `network-workgroup` icon and every shipped theme inherits a
  Spaced-Menu-On-* theme before Papirus and hicolor, so the purple Papirus
  icon won. Both Spaced-Menu-On-Dark and Spaced-Menu-On-Light now ship the
  gray artwork as `scalable/places/network-workgroup.svg` (plus
  `network-server.svg` for individual hosts).
- When Compiz cannot start (no working 3D graphics), the session now shows a
  keyboard-usable explanation with the VirtualBox VBoxSVGA recovery steps and
  Log Out / Open Terminal actions, instead of a painted but unresponsive
  desktop (Refs #218).
- Add an optional, confirmed "Clean Up" action to Spaced Update (issue #217).
  The updates page offers a secondary Clean Up button that plans
  `autoremove`/`autoclean` through the privileged helper, shows what would be
  removed, and only proceeds on confirmation. Protected desktop, init, and
  running-kernel packages (or an unusually large removal set) disable removal
  for safety, leaving only the package cache. Updates themselves never clean
  up automatically.
- Make Network Servers discovery work (issue #80). The image now ships
  `avahi-daemon` and `libnss-mdns` for mDNS/DNS-SD browsing of Macs, Linux
  servers, NAS devices and printers (including `host.local` names), `wsdd` for
  Windows 10/11 PCs, and the `smbclient` diagnostic tool. `avahi-daemon` starts
  from its sysvinit script and `libnss-mdns` configures name resolution itself.
  `wsdd` has no service: `gvfs-backends` runs `wsdd --no-host --discovery` only
  while someone browses. The only new always-on listener is mDNS on UDP 5353.
 
- Split `spaced-mate-default-settings` into three packages: `spaced-wallpapers`
  (wallpapers, independently versioned), `spaced-themes` (themes, icons, and
  GRUB artwork), and a leaner `spaced-mate-default-settings` that depends on
  both. Desktop fixes no longer re-ship the full artwork payload on every APT
  update.
- Fix issue #158: Super+left-drag opened the Brisk menu instead of capturing
  the screen. The Compiz `screenshot` plugin's `initiate_button` stays on
  `Ctrl+Shift+left-drag` (`<Control><Shift>Button1`, plugin kept enabled),
  which avoids the Brisk menu's Super key and the existing `<Alt>Button1`
  (move) binding; existing user customizations are still preserved by the
  desktop migration, and the help documents `Shift+Print` /
  `Ctrl+Shift+left-drag`. `scripts/check.sh` now fails if any Compiz action
  is ever bound to plain `<Super>Button1` again (Refs #158).

## 9.26.2-2 - 2026-09-12
- Fix issue #209. The 9.26.2 GitHub release was published without its APT
  packages, so Spaced Update offered 9.26.2 but APT had nothing newer than
  9.26.1-6 to install. This revision is published to the APT repository. Spaced
  Update also now finalizes pending maintainer scripts and release-identity
  triggers after APT, and rereads `/etc/os-release` on every release check. The
  update is delivered through Spaced Update; no new ISO is required.
- Require Spaced Welcome 0.1.15, which clears the "Opening SpacedBazaar" status
  once Bazaar launches (issue #210).
- Fix issue #213: switching themes again moves the panel back to the bottom and
  closes Cairo-dock. The dock no longer inherits the theme-switch lock.
- Replace the Brave bookmark bar for new profiles with SpacedLinux,
  OpenAirShips, rhYciv, Cards and Devuan (issue #211).
- Use the Spaced medallion as the default About Me picture (issue #212).
- SpacedBazaar 0.1.12 (issue #195) is delivered separately through its Flatpak
  origin.

## 9.26.2 - 2026-09-12
- Preserve the selected audio output across sessions and flush the saved choice
  during logout.
- Stop first-login repair from overwriting MATE display scaling, and make the
  display repair continuously enforce the screensaver's Never setting without
  weakening manual locking.
- Add an installer USB-removal prompt, keep only the installer launcher on the
  live desktop, and improve installer and network-server icon visibility.
- Correct Brave privacy defaults and add Telegram Web to the shipped bookmarks.
- Repair desktop MIME and custom desktop-directory migrations without replacing
  explicit user choices.
- Repair unreachable Caja icon positions in a completed startup phase before
  Caja loads its cached virtual mount positions, while retaining the monitor
  watcher for later layout changes.
- Update Welcome to 0.1.14 and prepare SpacedBazaar 0.1.11 so suggested apps and
  startup synchronization match the 9.26.2 desktop.
- Add focused regression tests and troubleshooting capture instructions for the
  remaining hardware-dependent display, elogind, GIMP, and desktop-integration
  reports.

## 9.26.1-6 - 2026-09-10
- Made crash-dump collection actually reach daemons. 9.26.1-5 raised the core
  limit through /etc/security/limits.d, which PAM applies to login sessions
  only. sysvinit starts services from /etc/init.d/rc without PAM, so every
  daemon kept the default limit of 0 -- including elogind, whose poweroff
  helper is the crash that prompted the change (issue #198). The limit is now
  also set in /etc/default/rcS, which /etc/init.d/rc sources before it runs
  any service script. Note that rc is #!/bin/sh and dash counts ulimit -c in
  512-byte blocks rather than bash's 1024, so the value differs from the PAM
  one while granting the same 512 MB.

## 9.26.1-5 - 2026-09-10
- Fixed "Never" not keeping the screen on (issue #189). The Power Management
  choice was always honoured by mate-power-manager, which never blanks without
  a timeout, but mate-screensaver activates on its own schedule -- MATE's
  session idle-delay, five minutes by default -- and blanked and locked the
  screen regardless. No control in Power Preferences can reach that setting,
  so "Never" had never meant never in any Spaced release. Choosing Never now
  also suspends screensaver idle activation, and choosing a real timeout again
  puts the user's own screensaver choice back. A screensaver the user had
  already switched off is never switched back on.
- Kept window decorations for the whole session. The decorator is supervised
  by spaced-window-decorator, but only Compiz's stored decoration command
  started it, and Compiz reads that command once at startup. On the first
  login after an upgrade that sets it, Compiz had already launched a bare,
  unsupervised gtk-window-decorator; when that crashed, the session ran with
  no titlebars or borders until the next login. An autostart entry now starts
  the supervisor as well, and its existing lock keeps the two from racing.
- Collected crash dumps. An elogind poweroff helper segfaulted on 9.26.1 and
  left nothing behind but one kernel line, because the default core limit is
  zero. Cores are now written to /var/crash, capped at 512 MB so they cannot
  fill the disk, and pruned after a week.
- Corrected the Spaced Update release comparison across the turn of the year.
  Release lines are named month.year, so the line after 12.26 is 1.27, but the
  version numbers were compared as written -- which ranks 12.26 above every
  2027 release. From December the OS tab would have reported a year-old system
  as current and stopped offering the upgrade. Versions are now compared in
  calendar order.

## 9.26.1-4 - 2026-09-10
- Stopped installing a second copy of Spaced Update. Spaced Linux ships it
  natively and the menu entry runs that copy, but Welcome also offered the
  Flatpak as a suggested application and SpacedBazaar featured it, so choosing
  the suggested applications left two identically named launchers, one of
  which never followed OS updates. Welcome 0.1.13 no longer suggests it and
  the catalog no longer features it; the Flatpak stays published so anyone who
  already installed it keeps a working update source.

## 9.26.1-3 - 2026-09-10
- Corrected the Spaced Update version shown in the window and About dialog.
  9.26.1-2 shipped the corrected update-check logic but was built before the
  application version was raised, so it reported itself as 0.2.1 while running
  0.2.2 code. The repository tooling refused to republish different bytes under
  the same package version, which is what caught this.

## 9.26.1-2 - 2026-09-10
- Stopped Spaced Update reporting "Could not check for updates" on a system
  that is simply up to date. A single unreachable Flatpak remote — a stale
  local development remote, or one that is briefly offline — made the window
  claim the whole check had failed and show no results, even though APT and
  the other remotes had answered. The window now reports what the reachable
  sources found and names the ones it could not reach. A machine that can
  reach nothing at all is still reported as a failed check rather than being
  told it is up to date.

## 9.26.1 - 2026-09-10
- Restored **About Spaced Linux** as its own dialog (issues #160, #181). It now
  reports the installed release, shows the fancy medallion, and links straight
  to spacedlinux.com and the donation page. The offline Welcome help it had
  replaced keeps its own "Spaced Linux Help" launcher, so issue #161 stays
  fixed.
- Fixed desktop icons for Gigolo's network shares disappearing (issue #184).
  Caja stores an explicit position per icon; positions saved against a monitor
  layout that no longer exists placed those icons off screen, which is why the
  reporter saw them return only when a fifth display extended the desktop
  (issue #180). Unreachable positions are now cleared at login and whenever the
  monitor layout changes, and mounted volumes are explicitly shown on the
  desktop.
- Made "Never" actually keep the monitors on (issue #178). MATE writes 0 for
  Never and then stops programming a timeout, leaving the X server's own
  ten-minute DPMS and blanking defaults in force. The session now turns both
  off when Never is selected and hands DPMS back to mate-power-manager when a
  real timeout is chosen.
- Stopped Appearance Preferences pegging the CPU when several themes are
  selected in a row (issue #181). A burst of theme changes is now coalesced
  into a single switch, switches are serialised, the theme table is read once
  per session instead of once per change, and the Flatpak theme export is
  rebuilt only when the installed themes actually change rather than on every
  switch.
- Made Pluma stick as the editor for bash and Python scripts (issue #182). The
  Python and shell alias MIME types were never declared, so each launch fell
  back to whatever the shared MIME database guessed; double-clicking a script
  now opens it in the editor instead of asking whether to run it.
- Shipped uBlock Origin enabled by default under Brave's Manifest V2 support
  (issue #181), as a managed policy that the Brave Flatpak picks up from the
  host and that users can still disable.
- SpacedBazaar: Explore no longer appears empty for the length of a catalog
  sync (issue #181). The page switched to its content view as soon as the
  Flathub object existed, long before the catalog arrived; it now stays on the
  updating view, showing the current sync step, until there is something to
  browse.
- SpacedBazaar: search results show app names again instead of a bare ellipsis
  and a verified checkmark (issue #181). The results grid was too narrow for
  the rich tiles once desktop text scaling exceeded 100%.
- Reduced idle session work: PulseAudio event bursts are coalesced into one
  state save instead of three processes per event, and Flatpak remote
  registration backs off instead of polling every two seconds for three
  minutes on a machine that is simply offline.
## 9.26 - 2026-09-08

Spaced Linux 9.26 is a major production release focused on upgrade reliability, graphics-driver recovery, desktop startup resilience, signed package delivery, and substantially stronger automated release validation.

### System updates and upgrade reliability

* Reworked **Spaced Update** to handle complete operating-system upgrades more safely and predictably.
* Added a dedicated APT transaction guard so package changes are protected during the actual locked package-management operation rather than only during preliminary checks.
* Improved handling of package refreshes, native package upgrades, Flatpak updates, release-marker changes, and error reporting.
* Added explicit testing for upgrades from earlier Spaced Linux installations to reduce the chance of regressions affecting existing users.
* Added package-payload validation to confirm that the packages delivered by the production repository match the expected release.
* Added release-identity checks so the built ISO, installed release metadata, package repository, and release version cannot silently drift apart.
* Added a controlled testing-channel upgrade helper while keeping the normal production installation on the stable `spaced` APT suite.
* Improved `spaced-meta` post-install behavior and package triggers to make desktop and system migrations more dependable during upgrades.
* Added migration logic for older desktop configurations so existing installations can adopt 9.26 defaults without unnecessarily overwriting user choices.

### Signed production APT repository

* Moved Spaced Linux to the signed production APT suite at `https://crhy.github.io/spaced-apt`.
* Added the Spaced archive keyring directly to the system image.
* Added cryptographic verification of repository metadata before release publication.
* Repository generation now produces and validates `InRelease`, `Release`, and `Release.gpg`.
* Added automated APT trust testing so unsigned, incorrectly signed, or wrong-key repository metadata fails the release gate.
* Hardened repository publishing so already-published package versions cannot be silently replaced with different package contents.
* Added production package and source metadata generation for Spaced Linux packages and patched components.

### NVIDIA support and recovery

* Significantly reworked the Spaced NVIDIA installation and recovery stack.
* Added hardware compatibility detection based on the actual NVIDIA PCI device rather than relying only on broad marketing names.
* Added dedicated NVIDIA compatibility, configuration, and persistent-state modules.
* Improved selection of supported packaged NVIDIA drivers for both current and older hardware.
* Improved hybrid-GPU handling and validation.
* Strengthened pre-reboot verification after driver changes.
* Strengthened post-boot validation so a driver installation is not considered successful until the graphics stack and desktop have actually recovered.
* Improved automatic rollback and recovery when an NVIDIA installation fails.
* Added safer handling of Xorg configuration and existing system files during repair.
* Improved detection of Compiz and the active desktop session during post-install checks.
* Expanded NVIDIA installer diagnostics and recovery documentation.
* Added a dedicated `spaced-graphics-report` utility for collecting GPU, driver, display, and graphics-session information when troubleshooting.
* Added extensive automated NVIDIA compatibility and driver-recovery tests.

### AMD graphics and display behavior

* Added a Spaced AMDGPU Xorg configuration with TearFree support to address visible scrolling and presentation artifacts on affected AMD hardware.
* Improved AMD graphics diagnostics through the new graphics-report tooling.
* Expanded display and graphics validation for upgraded systems.
* Improved monitor-state migration and recovery behavior.

### MATE, Compiz, and desktop startup

* Hardened the installed MATE/Compiz startup path to reduce black-screen and incomplete-desktop failures after installation or upgrade.
* Improved the Spaced window-manager launcher and Compiz startup checks.
* Added a dedicated Spaced window-decorator launcher and recovery path.
* Improved first-login repair behavior for systems migrating from previous releases.
* Reworked display repair so stale or invalid display state is less likely to prevent a usable desktop from appearing.
* Added a desktop migration utility for applying release-specific configuration fixes while preserving user-owned settings where possible.
* Updated LightDM installed-system configuration for more reliable desktop startup.
* Updated default Compiz configuration and desktop shortcuts.
* Improved MIME defaults for fresh and upgraded users.
* Improved desktop application associations and system defaults.
* Added additional release checks specifically targeting MATE, Caja, Compiz, and desktop-session reliability.

### Marco window manager fixes

* Added Spaced-maintained patches for Marco 1.26.2.
* Corrected an XRes success-condition bug.
* Removed an incorrect mask check affecting Marco behavior.
* Added reproducible source checksums and dedicated build scripts for the patched Marco package.
* Published the patched Marco build through the signed Spaced Linux APT repository.

### Desktop polish and applications

* Updated **Spaced Welcome** integration and pinned the verified native release used by 9.26.
* Updated **SpacedBazaar** integration.
* Updated Spaced Update artwork and desktop integration.
* Added improved system-information output for release and graphics diagnostics.
* Added `btop` defaults appropriate for the Spaced desktop.
* Refined GTK3 theme behavior in the Spaced dark themes.
* Improved application and file-type defaults.
* Updated Brave's supplied bookmarks.
* Added Discord and Telegram community links to Welcome, the website, Help documentation, and GitHub project documentation.

### Wallpapers and visual presentation

* Added selected astronomical imagery from ESA's Euclid mission to the Spaced Linux wallpaper collection.
* Added attribution and source documentation for the Euclid imagery.
* Updated wallpaper registration so the new backgrounds appear in MATE's background chooser.
* Updated Calamares branding and release presentation for 9.26.
* Updated bootloader, installer, release, and system-identification branding to the 9.26 release.

### Boot and installation

* Updated live-build configuration and bootloader metadata for 9.26.
* Improved release boot configuration and ISO provenance checks.
* Added a pinned Devuan archive keyring to make bootstrap and build trust more deterministic.
* Added package-selection adjustments needed for the current Devuan Ceres base.
* Added explicit init-system package preferences to protect Spaced Linux's systemd-free design during package resolution.
* Improved local package staging during ISO construction.
* Added dedicated staging and build paths for patched Marco and AMD graphics tooling.

### Release testing and CI

9.26 substantially expands the automated release test matrix.

* Added a dedicated source-check GitHub Actions workflow.
* Expanded the monthly clean-ISO workflow.
* Added BIOS and UEFI boot validation.
* Added both KVM/QEMU and VirtualBox smoke testing.
* Added automated 4K virtual-desktop validation.
* Added a live-desktop probe that verifies the actual graphical session rather than treating a successful kernel boot as sufficient.
* Smoke tests now validate the MATE session, panel, Caja, Compiz, and usable graphical desktop state.
* Added screenshot-based validation to help reject blank or unusable virtual desktops.
* Added GTK desktop tests under Xvfb.
* Added automated desktop-reliability tests.
* Added automated driver-recovery tests.
* Added automated NVIDIA compatibility tests.
* Added QEMU smoke-test regression coverage.
* Added APT trust tests.
* Added release identity tests.
* Added release package-payload tests.
* Added production/testing upgrade tests.
* Expanded the release gate so source checks, package checks, desktop checks, and VM checks are exercised together.
* The final 9.26 source gate passed all source checks, 43 unit tests, and the GTK/Xvfb desktop test before release.

### Documentation and support

* Added a dedicated 9.26 desktop audit.
* Added a 9.26 issue-status and release-validation document.
* Added expanded release-testing documentation.
* Added a new Spaced Help document.
* Significantly expanded NVIDIA recovery and troubleshooting documentation.
* Updated boot troubleshooting documentation.
* Added guidance for collecting graphics diagnostics and reporting reproducible hardware issues.
* Added clearer instructions for desktop shortcuts, upgrades, applications, graphics, multi-monitor setups, and recovery.

### Website and community

* Updated `spacedlinux.com` for Spaced Linux 9.26.
* Added a full Help and Community page.
* Added direct Discord and Telegram community links throughout the website and GitHub README.
* Updated public download links to the 9.26 GitHub release.
* Updated release text so 9.26 is presented as the current production release rather than a testing build.
* Updated theme and support documentation links.

### Release artifacts

* Production ISO: `spaced-linux-9.26-amd64.iso`
* SHA-256: `7f9d5eeec990c68399d185dfb5aa090ffefd8f3ab451ad33d0c0d5104f9fa173`
* Signed APT suite: `spaced`
* Architecture: `amd64`
* Base: Devuan Ceres
* Desktop: MATE
* Window manager/compositor: Compiz
* Init system: sysvinit

Spaced Linux 9.26 continues the project's goal of providing a polished, familiar Linux desktop without systemd, while keeping the operating system inspectable, customizable, reproducible, and practical on real hardware.


## 8.26.9 - 2026-08-27
- Unified the Calamares installer surface with the charcoal field behind the
  silver Spaced emblem, eliminating the visible square around the logo.
- Restored the lean installation boundary: the ISO carries the small native
  Welcome bootstrap and signed remote descriptors, while SpacedBazaar and all
  optional Flatpak runtimes are installed only after Calamares.
- Updated to Spaced Welcome 0.1.9, which uses the real `stable` branch for all
  Flathub suggestions, installs the complete CRHY catalog after setup, aligns
  the Suggested Applications heading, and uses the canonical silver Spaced
  and SpacedBazaar icons.
- Published Voice2Text AI 0.4.3 with a futuristic brushed-silver microphone
  and waveform medallion, a supported GNOME 50 runtime, and a real AppStream
  screenshot.
- Published Spaced Update 0.1.6 through the signed catalog so its Flatpak reads
  the host release marker correctly, displays the installed OS version, and
  uses its dedicated tapered-arrow silver medallion everywhere while dropping
  unnecessary home-directory and system-policy access.
- Refreshed the signed SpacedBazaar catalog after the current Welcome, Update,
  Cards With Cats, and Brutal Chess releases so their exported names, icons,
  ratings, and screenshots replace stale installed-bundle metadata.
- Added a hard CI gate rejecting ISO files at or above GitHub's 2 GiB release
  asset limit.
- Removed the unused Plymouth runtime and installer integration; the default
  fast boot now stays quiet with a hidden cursor until LightDM appears, while
  the GRUB verbose option remains available for diagnosis.

## 8.26.8 - 2026-08-27
- Install the checksum-attested SpacedBazaar release from its pinned, signed
  `spaced-github` remote so the preinstalled app keeps a trusted update origin.
- Keep the preinstalled Bazaar runtime lean by omitting optional related
  extensions, and reject ISO artifacts that exceed GitHub's 2 GiB asset limit.
- Split Spaced Linux Welcome into the independently released `crhy/spacedwelcome` Debian package, made `spaced-meta` depend on it, and removed the duplicate embedded implementation from `spaced-mate-default-settings`.
- Made SpacedBazaar 0.1.5 a checksum-pinned, system-wide part of the live and installed desktop before first login, with build-time verification of its app ID and signed update origin.
- Added the signed `spaced-github` Flatpak remote for first-party CRHY applications at both system and user scope; artifact versions, architecture mappings, checksums, and signing-key fingerprint now live in one release-gated configuration instead of mutable or stale per-app GitHub URLs.
- Changed standalone Welcome 0.1.6 to install Voice2Text AI, Cards With Cats, Brutal Chess, and Spaced Update by exact application ID from the signed central repository, removing the failing sandbox-to-host OSTree inspection path.
- Added Spaced Welcome to the CRHY catalog and made repository publication reject any application bundle without matching AppStream metadata and a non-empty exported icon.
- Prepared importable Voice2Text AI 0.4.2 and searchable Spaced Update 0.1.2 bundles so every released CRHY desktop app can be indexed, displayed with its icon, installed, and updated through SpacedBazaar.
- Fixed SpacedBazaar's dependency-update workflow token permissions so GitHub Actions can push its update branch and open the generated pull request.
- Added Welcome version/homepage details and corrected its native desktop icon name.
- Added an initial task-oriented Help & Apps page to Welcome and matching Create, Work, and Play suggestions in SpacedBazaar; each Welcome choice opens the exact application page in Bazaar.
- Recolored Brutal Chess 0.2.2's dark board squares from green marble to neutral charcoal-gray marble for a cleaner match with the Spaced desktop.
- Renamed Scum with Cats to Cards With Cats 0.4.0, including its Flatpak application ID; moved the Scum play pile clear of the human hand, added smoother card motion and visual polish, and documented the game with current Flatpak screenshots.
- Added a branded Spaced System Info dialog, AppImage compatibility through Ceres's `libfuse2t64` package (which provides `libfuse2`), a guarded first-installed-boot Timeshift restore point named “Fresh install,” and a visible set of useful Brave bookmarks.
- Added the first Spaced Help website section and a Welcome Compiz quick start covering cube rotation, zoom, screenshots, fire writing, and clearing effects.
- Added a scheduled and manually runnable monthly clean ISO build with source validation, KVM-or-TCG MATE/Compiz boot testing, and retained ISO, checksum, and desktop-capture evidence as the first phase of the automated test matrix.
- Rebuilt the Plymouth presentation around the actual framebuffer dimensions, eliminating the top-left artwork fragment; the full-screen Spaced background now uses the fancy logo, a restrained highlight pulse, and visible encrypted-disk prompts.
- Bumped distribution, package, installer, boot, VM, website, and documentation release identifiers to 8.26.8.

## 8.26.7 - 2026-08-22
- Made live-session time synchronization strictly optional and bounded, so an offline NTP lookup can no longer time out Calamares or leave an incomplete installed system (issues #129 and #134).
- Disabled screen blanking and locking only in the disposable live session, and granted its active local user passwordless GParted authorization while retaining normal installed-system authentication (issues #128 and #131).
- Released stale Calamares target mounts before and after each installer run so a failed attempt does not hide the Erase Disk option on retry (issue #130).
- Replaced the Calamares simple mark with the transparent fancy icon and matched the logo widget surface to the sidebar (issue #132).
- Made the installed GRUB theme self-contained under `/boot/grub/themes/spaced`, restored its fancy logo, and used theme-relative image paths that work with separate or encrypted root filesystems (issue #133).
- Put the issue-provided black/silver Brisk mark directly into every selectable icon theme during package staging so the active icon cache cannot resolve an inherited stale icon (issue #107).
- Added explicit `Signed-By` scope to the intentionally trusted Spaced APT source, removing APT 3's update notice (issue #135).
- Bumped distribution, package, installer, boot, VM, website, and documentation release identifiers to 8.26.7.

## 8.26.6 - 2026-08-20
- Kept clean Ceres bootstraps systemd-free across the current `ifupdown` transition by excluding the obsolete ifupdown stack; NetworkManager remains the sole configured network manager, and the standalone sysusers/tmpfiles helpers remain explicitly included.
- Routed APT repository generation through the host toolchain so IDE/Flatpak release sessions can invoke `dpkg-deb` and `apt-ftparchive` reliably.
- Restored reliable desktop audio state across reboot and hotplug: a user-session fallback remembers the selected sink volume and mute state, corrects only the broken first-boot 0%/muted state, and leaves later intentional choices alone (issues #119, #121, and #125).
- Added an XRandR recovery helper that reasserts the active mode after login and screensaver unlock, disables driver-side underscan, clears underscan borders, and selects full-range RGB where supported (issues #116–#118).
- Made both Calamares and interactive terminals use an absolute or `/usr/local/bin`-reachable reboot command, preventing a completed live installation from falling back to the locked `user` session when `/sbin` is absent from `PATH` (issues #113 and #120).
- Re-applied Calamares's selected IANA timezone to `/etc/localtime`, refreshed `tzdata`, and retained the UTC hardware-clock policy so non-DST zones such as Hawaii cannot inherit a stale live-session offset (issue #104).
- Installed SpacedBazaar 0.1.2 as part of the suggested-app transaction, retained the working dynamic Voice2Text release URL, and kept the broken upstream Bazaar identity out of every install path (issues #108, #110, and #113).
- Seeded Audacious's documented skins-window keys once so its playlist starts attached below the player and subsequent user size and position changes remain application-owned (issue #122).
- Added `btop`, `nvtop`, `zstd`, `pulseaudio-utils`, and `tzdata` explicitly to the image package set (issue #111).
- Made Pluma the system, fresh-user, and upgraded-user default for plain text and shell scripts, and enabled Caja's persistent show-hidden-files preference (issues #124–#126).
- Strengthened GTK3 Caja rubber-band and text-selection styling so click-drag areas and copied text remain visibly highlighted across all ten themes (issue #109 and the selected-text report in #113).
- Refined the Brisk mark to silver on dark surfaces and black on light surfaces, and supplied compact matching power and privilege icons instead of oversized inherited artwork (issues #107 and #112).
- Enabled a coordinated installed-system GRUB theme using the Spaced background, higher-contrast menu typography, and a restrained timeout bar (issue #127).
- Updated every versioned website download to the exact 8.26.6 GitHub release asset path, with the release gate retaining cross-file URL and version checks (issue #115).
- Accepted the clean-built 8.26.6 ISO through its portable SHA-256 check, SquashFS/package audit, and graphical KVM plus VirtualBox BIOS/EFI boots; all three paths reached SSH and a running MATE/Compiz/Caja desktop and produced nonblank captures.

## 8.26.5 - 2026-08-15
- Bumped the release to 8.26.5 across package, ISO, bootloader, installer, website, documentation, and VM metadata.
- Released [SpacedBazaar 0.9.4-spaced1](https://github.com/crhy/spacedbazaar/releases/tag/0.9.4-spaced1), merging Bazaar 0.9.4's screenshot, navigation, focus, zoom, and performance improvements while retaining the sandbox-safe user-installation fix for issue #61. Removed an account-specific `/home/rhy` path, built and reinstalled the GNOME 50 bundle, launched it, and completed a real Flathub install from inside the sandbox.
- Fixed invisible or incomplete Dolphin check boxes by keeping the GTK-provided Qt palette while using Qt's complete Fusion widget controls (issue #78).
- Added GParted to the default desktop applications and release validation gate (issue #100).
- Replaced the thin Brisk menu “S” with a clearer round Spaced mark in light, dark, symbolic, and hicolor variants (issue #55).
- Made Caja's drag-selection rectangle visibly translucent instead of an opaque dark box, and locked the visual rule into the source gate (issue #101).
- Synced Spaced Update 8.26.4.0.2 into the native image: sandboxed Flatpak enumeration no longer returns an empty list after a successful host probe, update refs are scoped and normalized, and one broken remote cannot hide healthy updates.
- Released [Spaced Update 8.26.4.0.2](https://github.com/crhy/spacedupdate/releases/tag/8.26.4.0.2) on the supported GNOME 50 runtime, using its maintained Python/PyGObject stack; the installed Flatpak shrank from about 303 MB to 3.5 MB and gained six deterministic regression tests.
- Accepted the clean-built 8.26.5 ISO through its portable SHA-256 check, SquashFS/package inspection, and graphical KVM plus VirtualBox BIOS/EFI live boots; every VM reached SSH and a running MATE/Compiz/Caja desktop and produced a nonblank desktop capture.

## 8.26.4 - 2026-08-10
- Bumped the release to 8.26.4 across package, ISO, bootloader, installer, website, documentation, and VM metadata.
- Restored the MATE Power Management Control Center panel by adding `mate-power-manager` back to the default package set (issue #98).
- Fixed the update-repository publishing flow: `make apt-repo` and `make apt-repo-publish` now rebuild the GitHub Pages repository with only the current release's packages and push it, so Spaced Update on installed systems receives the new theme, desktop-integration, and release-marker packages instead of remaining stuck on the previous release's index.
- Made every derived theme's GTK3 CSS import its widgets through relocatable sibling-relative paths instead of absolute `/usr/share/themes` paths, so the themes keep working from any prefix (system package, unpacked archives, and sandboxes); `make check` rejects absolute imports.
- Exported the Spaced themes into sandboxed GTK apps: theme switches now mirror the system themes into `~/.local/share/themes`, grant Flatpaks read access to the theme export, and set the user-level `GTK_THEME` override, so Flatpak applications (Bazaar, VLC, and the rest) finally follow the desktop theme instead of falling back (issues #10, #45, #61).
- Published Spaced Update as a self-contained Flatpak (`org.spacedlinux.SpacedUpdate`): the manifest, build, and GitHub Pages publish flow live in the `crhy/spacedupdate` repository and bundle Python 3.13, PyGObject, and the Spaced themes; privileged APT and Flatpak work runs through the host via `flatpak-spawn`.
- Removed the visible nested-container boxes from every theme by keeping GtkBox, GtkGrid, GtkPaned, and other pure layout containers transparent instead of painting them, and flattened toolbars, breadcrumbs, and raised toolbar buttons so file managers and dialogs no longer show square tool shelves.
- Modernized the default buttons with clean 1px outlines, soft radius, calm hover/active states, and a quiet accent border on suggested actions, together with refreshed first-run application rows in the Welcome window (issue #87).
- Fixed the false “Compiz is not the active window manager” NVIDIA warning: the post-boot check now trusts the running Compiz process when `wmctrl` is missing or still catching up, waits longer for the session to settle, and the system ships `wmctrl` explicitly.
- Made standard-DPI displays explicitly set the 100% window-scaling factor instead of leaving an unset or stale factor behind, while high-density displays keep their automatic 2x scaling (issue #64).
- Made the large Voice2Text bundle download resume interrupted transfers with `curl --continue-at` and retry download plus install independently across three attempts, discarding a corrupt bundle before re-downloading.
- Cleaned Calamares branding: the transparent `spaced-logo.png` mark replaces the tiled icon in every installer image slot, the sidebar and widget surfaces use neutral grays instead of blue-tinted shades, and the Qt Quick slideshow scrollbar uses a light accent instead of the default blue (issue #86).
- Enlarged the real titlebar-button hitboxes in every Metacity theme with explicit 24 px (22 px utility) button geometry and taller titlebars, keeping glyphs centered (issue #65).
- Added `wmctrl`, the Qt Quick Controls grayscale accent file, and the transparent installer logo to the validation gate.
- Made release builds discard bootstrap caches whose core filesystem paths are not root-owned, preventing security-sensitive package installers from inheriting an unsafe build UID, and added the missing `qemu-utils` host dependency.
- Made release checksum files portable by recording the ISO basename instead of a repository-relative build path.
- Accepted the candidate through KVM and VirtualBox BIOS/EFI live boots plus a complete VirtualBox install, ISO-detached reboot, LightDM login, and installed-system audit.

## 8.26.3 - 2026-08-10
- Bumped the release to 8.26.3 across package, ISO, bootloader, installer, website, documentation, and VM metadata.
- Added unattended ISO smoke tests for KVM and VirtualBox BIOS/EFI boot paths, requiring both guest SSH and a running MATE session and retaining desktop screenshots.
- Made the live LightDM session reuse Plymouth's active VT so headless KVM does not leave Xorg blocked forever waiting for a tty1-to-tty7 switch; the setting is removed with the live-only configuration during installation.
- Made Calamares use Qt software rendering so the installer slideshow remains responsive with VirtualBox VMSVGA, and set its deterministic offline starting location to Los Angeles.
- Fixed the reproducible initramfs “Unable to find a medium containing a live file system” failure by removing `live-media-timeout=60`; with the shipped live-boot logic that value delayed scanning until the search loop had already ended.
- Removed the live account from the installed LightDM base configuration, exposed the user list for remembered-user login, and added AccountsService explicitly.
- Fixed drive, optical-media, ISO, and volume icon fallback across every theme by resolving scalable Papirus assets before low-resolution hicolor fallbacks.
- Made suggested Flatpak installs retry independently and continue past a failed application, and added the keyring and GTK portal-support packages explicitly.
- Added Caja's administrator extension, Gigolo Windows-share browsing, and Timeshift backup support.
- Made Spaced Update reread `/etc/os-release` after APT completes and distinguish a successful package update from a repository that has not yet delivered the newest `spaced-meta` release marker.

## 8.26.2 - 2026-08-07
- Fixed the real-hardware boot regression that broke 8.26: the live kernel command line carried `console=ttyS0`, leaving the display blank with a blinking cursor, and an unconditional `S0` serial getty in `/etc/inittab` caused sysvinit's `INIT: Id "S0" respawning too fast` loop on machines without a usable serial port. The serial console was removed from the live image; headless access remains available through SSH, and the QEMU headless script already used `-serial none`.
- Fixed the remaining real-hardware boot regressions in the live GRUB menu: the default entry still passed the QEMU-only `video=Virtual-1:1280x1024` display, which leaves real machines on a blank screen with a blinking cursor, and the default boot append line forced `nouveau.modeset=1`, which can hang NVIDIA hardware before the desktop loads. The live menu no longer passes any `video=` argument and the default boot no longer forces GPU modesetting; the safe graphics entry uses a clean `nomodeset` line, and a new verbose boot entry (`noplymouth console=tty0 noquiet loglevel=7`) captures the full boot log for diagnosis.
- Documented the complete live boot chain, stock-Devuan comparison, all historical boot failures, and troubleshooting in `docs/BOOTING.md`, and hardened `make check` to reject `video=`, `Virtual-1`, `console=ttyS0`, and forced early `nouveau.modeset=1` so these regressions cannot ship again.
- Fixed the test-VM black screen: the QEMU harness exposed two GPUs (an explicit virtio-gpu on top of the default VGA), which stalled the guest's X and left an autologin on a blinking cursor. `make iso-test` and `iso-test-safe` now use a single `-vga std`, and `make check` rejects a second virtio GPU.
- Bumped the release to 8.26.2 across package, ISO, bootloader, installer, website, documentation, and VM metadata.

## 8.26 - 2026-08-05
- Began the 8.26 release transition across package, ISO, bootloader, installer, website, documentation, and VM metadata; QEMU now derives its default ISO filename from `VERSION` to prevent drift.
- Changed the post-install app to resolve the newest `crhy/Voice2Text-AI` GitHub release at install time instead of shipping a stale versioned bundle URL.
- Added a non-destructive MATE panel migration that restores any missing canonical applets on upgraded profiles without resetting user-added panel content (issue #83).
- Enlarged GTK dialog controls and every Compiz/Metacity titlebar button target, with full-height titlebar painting across all ten selectable themes (issue #65).
- Added high-contrast modern GTK switch styling so on/off position is visible in MenuLibre and other GTK 3 interfaces.
- Added per-user web MIME defaults for fresh accounts, complementing the system Brave handlers so links cannot silently fall back to Pluma (issue #35).
- Expanded the source validation gate to enforce cross-file release consistency, current Voice2Text resolution, all shipped shell/Python syntax, panel migrations, titlebar metrics, switch visibility, and non-executable image assets (issue #46).
- Corrected the documentation to describe Ceres as Devuan's rolling unstable suite rather than assigning it a numbered Freia release.
- Rebuilt Spaced Update with a polished theme-aware interface, clear selectable update rows and staged progress, while moving raw command output into one collapsed Technical details panel (spacedupdate issue #3).
- Moved generated local packages out of the privileged live-build cache so ordinary developer rebuilds cannot be blocked by stale root-owned output, and removed duplicate package/repository scans from the validation pass.
- Routed GRUB font staging, package-list generation, and local Debian package builds through the Flatpak host bridge so IDE-driven ISO builds use the required host tools and Python modules.
- Added a checksum-verified temporary Ceres transition pin for `xkb-data 2.47-1`, resolving the repository window where `keyboard-configuration 1.248` rejects the newly published 2.48 package.
- Corrected the internal 8.26 release codename and aligned the desktop configuration reference with the actual default Spaced Linux Dark theme and JPEG wallpaper.
- Preserved GTK, icon, and wallpaper choices across reboot with an event-driven per-user fallback for first-installed-account dconf state, without polling or overriding custom backgrounds.
- Made the host and privilege runners overridable so automated or IDE builds can avoid a blocked graphical PolicyKit prompt.

## 7.26.5 - 2026-08-01
- Replaced the Voice2Text screenshot with the current 1920x1080 capture in the Calamares slideshow, on the website showcase, and in the README gallery.
- Fixed the double volume icon by disabling the mate-media tray applet autostart so only the panel's GvcApplet renders.
- Unified all 9 panel layouts: every theme now uses the identical applet set (Brisk Menu, Window List, Volume, Notification Area, Clock, Show Desktop) with locked panels, differing only by orientation. Android and Mac OS X place the panel on top with the cairo-dock at the bottom; all other themes keep the bottom panel.

## 7.26.4 - 2026-07-31
- Fixed the live-build debootstrap failure by excluding dhcpcd-base, which depends on systemd packages that Devuan does not provide.
- Guaranteed a systemd-free system: only the standalone systemd-standalone-sysusers and systemd-standalone-tmpfiles helpers are used, never systemd itself.
- Fixed the mate-session-manager dependency conflict: spaced-mate-default-settings now Provides an exact-version debian-mate-default-settings plus mint and ubuntu variants, with matching Conflicts and Replaces, so the MATE session can start.
- Fixed the panel "VolAppletFactory::VolumePagerApplet" loading error by switching all 9 panel layouts from the obsolete MATE 1.x volume applet IID to GvcAppletFactory::GvcApplet (MATE Panel 1.27).
- Fixed the Compiz default effects: Clone Output and Expo are now disabled by default, and Paint fire on the screen (firepaint) is enabled. Distracting wobbly/animation effects remain off.

## 7.26.3 - 2026-07-28
- Fixed the GRUB Unicode font warning and restored the Spaced boot background.
- Safe Graphics now keeps normal display modes available instead of forcing the old 800x600 framebuffer.
- Added 1024x768 and 1920x1080 QEMU test targets.
- Pinned live builds to a fixed Devuan mirror and added retry handling for the MATE session package download.

## 7.26.2 - 2026-07-27
- Restored out-of-box Wi-Fi support in the live and installed systems.
- Added wpasupplicant, wireless-regdb, iw, and rfkill explicitly.
- Expanded firmware coverage for Intel, Realtek, Atheros, Broadcom, and MediaTek wireless hardware.
- Verified wireless networking on physical laptop hardware.

## 7.26 - 2026-07-22
- Updated the release to Devuan Ceres with sysvinit.
- Made Compiz the MATE window manager.
- Added the complete Spaced Linux desktop, package, installer, and live-boot configuration.

## 6.26 - 2026-06-19
- Initial release of Spaced Linux 6.26
- Based on Devuan Ceres (rolling, sysvinit)
- MATE desktop with WinXP-style single bottom panel
- Spaced-Dark theme (monochrome, Blackbird-based)
- Wallpaper via MATE desktop management
- Brisk menu with Spaced icon
- Fancy Spaced Linux logo for login screen
- Calamares installer integration
- Built with live-build
