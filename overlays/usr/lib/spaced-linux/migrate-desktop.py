#!/usr/bin/python3
"""Apply versioned, atomic desktop fixes to existing accounts on login."""

import configparser
import fcntl
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET


IMAGE_TYPES = (
    "image/bmp", "image/gif", "image/jpeg", "image/jpg", "image/pjpeg",
    "image/png", "image/tiff", "image/webp", "image/svg+xml",
    "image/svg+xml-compressed", "image/vnd.microsoft.icon", "image/x-icon",
    "image/x-bmp", "image/x-MS-bmp", "image/x-png", "image/x-portable-anymap",
    "image/x-portable-bitmap", "image/x-portable-graymap", "image/x-portable-pixmap",
    "image/x-xbitmap", "image/x-xpixmap", "image/x-tga", "image/jp2",
    "image/jpeg2000", "image/jpx", "image/x-icns", "image/vnd.wap.wbmp",
)
# Script files are plain text to a desktop user. Issue #182 reported that
# Pluma was not retained for bash and Python files; the Python and shell alias
# types were simply never declared, so each launch fell back to whatever the
# shared MIME database guessed.
TEXT_TYPES = (
    "text/plain",
    "text/x-shellscript", "application/x-shellscript",
    "text/x-sh", "application/x-sh",
    "text/x-python", "text/x-python3",
    "text/x-perl", "application/x-perl",
)
BROWSERS = {
    "com.brave.Browser.desktop", "brave-browser.desktop", "firefox.desktop",
    "org.mozilla.firefox.desktop", "chromium.desktop", "google-chrome.desktop",
    "epiphany.desktop", "org.gnome.Epiphany.desktop",
}
FALLBACKS = {mime: "eom.desktop" for mime in IMAGE_TYPES}
FALLBACKS.update({mime: "pluma.desktop" for mime in TEXT_TYPES})


def read_ini(path):
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    if path.exists():
        content = path.read_text(encoding="utf-8")
        try:
            parser.read_string(content)
        except configparser.MissingSectionHeaderError:
            if path.name not in ("mimeapps.list", "mate-mimeapps.list"):
                raise
            # A hand-written list without a heading means the defaults (#565).
            parser.read_string("[Default Applications]\n" + content)
    return parser


def atomic_write(path, content, backup=True):
    path.parent.mkdir(parents=True, exist_ok=True)
    # Keep one pre-migration copy. Only the user's own files are touched.
    backup_path = path.with_name(path.name + ".pre-9.26.2")
    if backup and path.exists() and not backup_path.exists():
        shutil.copy2(path, backup_path)
    if path.parent.name == "compizconfig" and path.exists():
        # A running Compiz watches this very file. Replaced instead of written
        # into, it would ignore every later change until the next login (#685).
        with open(path, "r+b", buffering=0) as stream:
            stream.write(content.encode("utf-8"))
            stream.truncate()
            os.fsync(stream.fileno())
        return
    fd, name = tempfile.mkstemp(prefix="." + path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def save_ini(path, parser):
    stream = io.StringIO()
    parser.write(stream, space_around_delimiters=False)
    atomic_write(path, stream.getvalue())


def remove_v1_mime_overrides(path, parser, inherited):
    backup = path.with_name(path.name + ".pre-9.26.1")
    if not backup.exists() or not parser.has_section("Default Applications"):
        return False
    previous = read_ini(backup)
    previous_defaults = previous["Default Applications"] if previous.has_section("Default Applications") else {}
    defaults = parser["Default Applications"]
    changed = False
    for mime, fallback in FALLBACKS.items():
        inherited_choice = inherited.get(mime, "").split(";", 1)[0]
        if (defaults.get(mime, "").split(";", 1)[0] == fallback
                and not previous_defaults.get(mime)
                and inherited_choice
                and inherited_choice != fallback):
            defaults.pop(mime, None)
            changed = True
    return changed


def migrate_mime(path, inherited=None, repair_v1=False):
    inherited = inherited or {}
    parser = read_ini(path)
    if not parser.has_section("Default Applications"):
        parser.add_section("Default Applications")
    defaults = parser["Default Applications"]
    changed = remove_v1_mime_overrides(path, parser, inherited) if repair_v1 else False
    for mime in IMAGE_TYPES:
        current = defaults.get(mime, "").split(";", 1)[0]
        effective = current or inherited.get(mime, "").split(";", 1)[0]
        if not effective or effective in BROWSERS:
            defaults[mime] = "eom.desktop"
            changed = True
    for mime in TEXT_TYPES:
        if not defaults.get(mime) and not inherited.get(mime):
            defaults[mime] = "pluma.desktop"
            changed = True
    if changed:
        save_ini(path, parser)


def migrate_compiz(path):
    if not path.exists():
        return
    parser = read_ini(path)
    changed = False
    for section in ("decoration", "screenshot", "commands"):
        if not parser.has_section(section):
            parser.add_section(section)
    if parser["decoration"].get("as_command", "") in (
        "", "gtk-window-decorator", "gtk-window-decorator --replace",
        "/usr/bin/gtk-window-decorator --replace",
    ):
        parser["decoration"]["as_command"] = "spaced-window-decorator"
        changed = True
    if parser["screenshot"].get("as_initiate_button", "") in ("", "<Super>Button1"):
        parser["screenshot"]["as_initiate_button"] = "<Control><Shift>Button1"
        changed = True
    # Use a vacant command slot and leave any user-assigned Shift+Print alone.
    bound = any(value in ("<Shift>Print", "<Shift>PrintScreen")
                for section in parser.sections() for value in parser[section].values())
    if not bound:
        for slot in range(12):
            command, key = f"as_command{slot}", f"as_run_command{slot}_key"
            if parser["commands"].get(command, "") or parser["commands"].get(key, ""):
                continue
            parser["commands"][command] = "mate-screenshot --area"
            parser["commands"][key] = "<Shift>Print"
            changed = True
            break
    if changed:
        save_ini(path, parser)


def migrate_laptop_print_key(path):
    """Newer laptops send Windows' Super+Shift+S for their PrtSc key."""
    if not path.exists():
        return
    parser = read_ini(path)
    if not parser.has_section("commands"):
        parser.add_section("commands")
    bound = any({"<shift>", "<super>"} == set(re.findall(r"<\w+>", value.lower()))
                and value.lower().endswith(">s")
                for section in parser.sections() for value in parser[section].values())
    if bound:
        return
    commands = parser["commands"]
    for slot in range(12):
        command, key = f"as_command{slot}", f"as_run_command{slot}_key"
        if not commands.get(command, "") and not commands.get(key, ""):
            commands[command] = "mate-screenshot"
            commands[key] = "<Shift><Super>s"
            save_ini(path, parser)
            return


def migrate_window_depth(path):
    """Compiz draws a window's edges beside it on the far side of the cube, as
    loose dark lines. Spaced's old depth goes; one the user chose stays."""
    if not path.exists():
        return
    parser = read_ini(path)
    if parser.get("3d", "s0_width", fallback="") == "0.100000":
        parser["3d"]["s0_width"] = "0.000000"
        save_ini(path, parser)


def migrate_compiz_focus(path):
    # 9.26.4 enabled a "focus" plug-in that Compiz 0.8 does not have. The real
    # control is core's focus-stealing prevention, which kept nm-applet's
    # Wi-Fi password dialog from receiving keyboard focus (issue #234).
    if not path.exists():
        return
    parser = read_ini(path)
    if not parser.has_section("core"):
        parser.add_section("core")
    changed = parser.remove_section("focus")
    plugins = parser["core"].get("as_active_plugins", "")
    if "focus" in plugins.split(";"):
        parser["core"]["as_active_plugins"] = ";".join(
            plugin for plugin in plugins.split(";") if plugin != "focus")
        changed = True
    # Keep a match the user chose; "any" is Compiz's default.
    if parser["core"].get("s0_focus_prevention_match", "any") == "any":
        parser["core"]["s0_focus_prevention_match"] = "!(class=Nm-applet)"
        changed = True
    if changed:
        save_ini(path, parser)


FIREPAINT_INITIATE = "<Shift><Super>Button1"
FIREPAINT_WORKAROUND_INITIATE = "<Control><Alt><Shift>Button1"


def migrate_firepaint(path):
    """Enable fire writing and apply the Spaced firepaint defaults (#353, #419)."""
    if not path.exists():
        return
    parser = read_ini(path)
    if not parser.has_section("core"):
        parser.add_section("core")
    if not parser.has_section("firepaint"):
        parser.add_section("firepaint")
    defaults = {
        "s0_fire_size": "3.000000",
        "s0_fire_color": "#ffffffff",
        "s0_fire_life": "0.800000",
        "s0_bg_brightness": "80",
        "s0_num_particles": "4000",
        "as_initiate_button": FIREPAINT_INITIATE,
        "as_clear_button": "<Shift><Super>Button3",
    }
    changed = False
    serialized = parser["core"].get("as_active_plugins", "")
    plugins = serialized.split(";")
    if serialized and "firepaint" not in plugins:
        # Match the new-account profile without disturbing the user's other
        # plug-ins. Firepaint has no dependency on later effects.
        try:
            plugins.insert(plugins.index("workarounds"), "firepaint")
        except ValueError:
            insert_at = len(plugins) - 1 if plugins[-1] == "" else len(plugins)
            plugins.insert(insert_at, "firepaint")
        parser["core"]["as_active_plugins"] = ";".join(plugins)
        changed = True
    for key, value in defaults.items():
        if key not in parser["firepaint"]:
            parser["firepaint"][key] = value
            changed = True
    # A desktop session recorded Ctrl+Alt+Shift+Button1 as a temporary workaround
    # while the ezoom wheel grab hid this shortcut (see the 11.26.2 changelog
    # entry). Now that the grab yields, only that exact workaround is restored;
    # any other binding is the user's own choice and is left alone.
    if parser["firepaint"].get("as_initiate_button", "") == FIREPAINT_WORKAROUND_INITIATE:
        parser["firepaint"]["as_initiate_button"] = FIREPAINT_INITIATE
        changed = True
    if changed:
        save_ini(path, parser)


def migrate_window_previews(path):
    """Enable the stable taskbar previews supplied by Compiz Extras (#350)."""
    if not path.exists():
        return
    parser = read_ini(path)
    if not parser.has_section("core"):
        return
    serialized = parser["core"].get("as_active_plugins", "")
    plugins = serialized.split(";")
    if not serialized or "thumbnail" in plugins:
        return
    # Keep the plug-in order otherwise intact.  Window Previews has no
    # dependency on later effects, but loading it before workarounds matches
    # the new-account profile and the order CCSM itself writes.
    try:
        plugins.insert(plugins.index("workarounds"), "thumbnail")
    except ValueError:
        insert_at = len(plugins) - 1 if plugins[-1] == "" else len(plugins)
        plugins.insert(insert_at, "thumbnail")
    parser["core"]["as_active_plugins"] = ";".join(plugins)
    save_ini(path, parser)


def migrate_compiz_grid(path):
    """Enable the Compiz Grid plug-in on existing accounts (#446)."""
    if not path.exists():
        return
    parser = read_ini(path)
    if not parser.has_section("core"):
        return
    serialized = parser["core"].get("as_active_plugins", "")
    plugins = serialized.split(";")
    if not serialized or "grid" in plugins:
        return
    # Grid's upstream compiz-plugins-extra defaults already carry the
    # Ctrl+Alt+Numpad bindings, so this only activates the plug-in; it must
    # never write a [grid] section. Match the new-account profile: grid goes
    # immediately before workarounds, the position CCSM itself writes.
    try:
        plugins.insert(plugins.index("workarounds"), "grid")
    except ValueError:
        insert_at = len(plugins) - 1 if plugins[-1] == "" else len(plugins)
        plugins.insert(insert_at, "grid")
    parser["core"]["as_active_plugins"] = ";".join(plugins)
    save_ini(path, parser)


def migrate_compiz_imgjpeg(path):
    """Activate the imgjpeg plug-in so the cube decodes the .jpg skyboxes (#466).

    Every shipped skybox picture is a JPEG and Compiz cannot load a skydome
    image whose plug-in is not active, so without imgjpeg the cube shows no
    skybox at all. The list is edited textually - imgjpeg is inserted right
    after png and nothing else changes - because the skel compizconfig config
    turns on plugin_list_autosort, and enabling the plug-in through the
    compizconfig API re-sorts the whole list and can drop ccp (measured
    2026-12-12: the cursor disappeared until `compiz ccp --replace`). A
    profile without png has no insertion anchor and is left alone; the
    user's other plug-ins and their order are never touched."""
    if not path.exists():
        return
    parser = read_ini(path)
    if not parser.has_section("core"):
        return
    serialized = parser["core"].get("as_active_plugins", "")
    plugins = serialized.split(";")
    if not serialized or "imgjpeg" in plugins or "png" not in plugins:
        return
    plugins.insert(plugins.index("png") + 1, "imgjpeg")
    parser["core"]["as_active_plugins"] = ";".join(plugins)
    save_ini(path, parser)


def migrate_decoration_once(config):
    """Repair a dropped decoration plugin before Compiz loads the profile."""
    marker = config / "spaced/desktop-migration-decoration-v1"
    path = config / "compiz/compizconfig/Default.ini"
    if marker.exists() or not path.is_file():
        return
    parser = read_ini(path)
    command = parser.get("decoration", "as_command", fallback="")
    plugins = parser.get("core", "as_active_plugins", fallback="").split(";")
    # A running decorator cannot attach frames without the Compiz plugin.
    # Restrict the one-time repair to profiles using our own supervisor.
    if (command in ("spaced-window-decorator", "/usr/local/bin/spaced-window-decorator")
            and "ccp" in plugins and "decoration" not in plugins):
        anchor = "commands" if "commands" in plugins else "ccp"
        plugins.insert(plugins.index(anchor) + 1, "decoration")
        parser["core"]["as_active_plugins"] = ";".join(plugins)
        save_ini(path, parser)
    atomic_write(marker, "1\n")


def migrate_imgjpeg_once(config):
    """The #466 repair on its own, behind its own marker.

    The Xsession fragment runs this before Compiz starts at login; migrate()
    below runs it too as a backstop for accounts that never reached the
    fragment. The marker makes both paths run it exactly once."""
    state = config / "spaced"
    state.mkdir(parents=True, exist_ok=True)
    marker = state / "desktop-migration-12.26.2-imgjpeg-v1"
    if not marker.exists():
        migrate_compiz_imgjpeg(config / "compiz/compizconfig/Default.ini")
        atomic_write(marker, "12.26.2\n")


def migrate_hot_corner(path, hot_corner):
    """Give an existing account the top-left hot corner its theme asks for (#464).

    Spaced's corner is the scale Window Picker's edge; older profiles also
    carry the expo edge that corner used to live on. Only the values Spaced
    itself writes are ever rewritten - an empty or TopLeft corner follows the
    theme's hot_corner value - so a corner the user chose in ccsm is kept.
    The plug-in is never disabled, the option stays editable in ccsm, and the
    keyboard shortcuts and active plug-in list are never touched."""
    if not path.exists():
        return
    parser = read_ini(path)
    changed = False
    if parser.has_section("expo") and parser["expo"].get("as_expo_edge", "") == "TopLeft":
        # The old default corner; the scale edge below carries it forward.
        parser["expo"]["as_expo_edge"] = ""
        changed = True
    if parser.has_section("scale"):
        current = parser["scale"].get("as_initiate_edge", "")
        if current in ("", "TopLeft"):
            value = "TopLeft" if hot_corner else ""
            if current != value:
                parser["scale"]["as_initiate_edge"] = value
                changed = True
    if changed:
        save_ini(path, parser)


DEFAULT_HOTKEYS = (
    ("spaced-hotkey-action voxa", "<Control><Alt>v"),
    ("spaced-hotkey-action close-window", "<Control><Alt>x"),
    ("spaced-hotkey-action mute", "<Control><Alt>m"),
    ("spaced-hotkey-action lock", "<Control><Alt>l"),
    ("spaced-hotkey-action mute-calc", "<Control><Alt>c"),
    ("spaced-hotkey-action shortcuts", "<Control><Alt>k"),
    ("spaced-hotkey-action sound", "<Control><Alt>s"),
)


def migrate_default_hotkeys(path):
    """Fill vacant command slots without taking over a user's binding (#351)."""
    if not path.exists():
        return
    parser = read_ini(path)
    if not parser.has_section("commands"):
        parser.add_section("commands")
    commands = parser["commands"]
    changed = False
    for wanted_command, wanted_key in DEFAULT_HOTKEYS:
        values = {value.lower() for section in parser.sections()
                  for value in parser[section].values()}
        # An existing key binding belongs to the user. An existing command may
        # have been moved to a different key and must not be duplicated.
        if wanted_key.lower() in values or wanted_command.lower() in values:
            continue
        for slot in range(12):
            command, key = f"as_command{slot}", f"as_run_command{slot}_key"
            if commands.get(command, "") or commands.get(key, ""):
                continue
            commands[command] = wanted_command
            commands[key] = wanted_key
            changed = True
            break
    if changed:
        save_ini(path, parser)


def migrate_spelling(config):
    """Teach Enchant-aware desktop applications the project names (#333)."""
    dictionary = config / "enchant/en_US.dic"
    try:
        existing = dictionary.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        existing = []
    words = {line.strip() for line in existing if line.strip()}
    missing = [word for word in ("Compiz", "Spaced") if word not in words]
    if missing:
        content = "\n".join(existing + missing) + "\n"
        atomic_write(dictionary, content, backup=False)


def migrate_menu_editor(path):
    """Replace superseded menu editors with Mozo, the MATE-native editor."""
    try:
        content = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return
    # Preserve the DOCTYPE, comments and user formatting. Only Layout
    # siblings describe positions. Include and Exclude are separate rules.
    in_layout = seen = False

    def replace(match):
        nonlocal in_layout, seen
        token = match.group()
        if token.startswith("<!--"):
            return token
        if token.startswith(("<Layout", "</Layout")):
            in_layout = token.startswith("<Layout") and not token.endswith("/>")
            seen = False
            return token
        if in_layout and seen:
            return ""
        seen = True
        return "<Filename>mozo.desktop</Filename>"

    updated = re.sub(
        r"<!--.*?-->|</?Layout\b[^>]*>|"
        r"<Filename>\s*(?:menulibre|alacarte|mozo)\.desktop\s*</Filename>",
        replace, content, flags=re.DOTALL,
    )
    if updated != content:
        atomic_write(path, updated)


# Up to 11.26.3 the MATE picker could save a wallpaper under its .png alias,
# while the system catalog lists the .jpg the alias points at (#443). The
# picker then shows the same wallpaper twice. Only these three shipped alias
# paths may be rewritten; every other path is the user's own. The euclid
# aliases are gone with the imagery itself (12.26.2); accounts that still had
# one selected are handled by migrate_removed_backgrounds below.
BACKGROUND_ALIAS_JPGS = {
    "/usr/share/backgrounds/spaced/SpacedBack.png":
        "/usr/share/backgrounds/spaced/SpacedBack.jpg",
    "/usr/share/backgrounds/spaced/SpacedBackLight.png":
        "/usr/share/backgrounds/spaced/SpacedBackLight.jpg",
    "/usr/share/backgrounds/spaced/spaced-orbit-4k.png":
        "/usr/share/backgrounds/spaced/spaced-orbit-4k.jpg",
}


# 12.26.2 removed the ESA Euclid wallpapers (rhY replaced them with his own
# imagery). An account that still had one selected points at a missing file,
# so move it to the active theme's default wallpaper instead.
REMOVED_BACKGROUNDS = {
    "/usr/share/backgrounds/spaced/euclid-galaxy-garland.jpg",
    "/usr/share/backgrounds/spaced/euclid-galaxy-garland.png",
    "/usr/share/backgrounds/spaced/euclid-ic-342.jpg",
    "/usr/share/backgrounds/spaced/euclidgalacticcore.jpg",
}
THEMES_JSON = Path("/usr/share/spaced-themes/themes.json")
DEFAULT_BACKGROUND = "/usr/share/backgrounds/spaced/SpacedBack.jpg"


def get_gtk_theme():
    try:
        result = subprocess.run(
            ["gsettings", "get", "org.mate.interface", "gtk-theme"],
            capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode:
        return None
    return result.stdout.strip().strip("'\"")


def theme_default_background():
    """The wallpaper the active Spaced theme suggests, per themes.json."""
    gtk_theme = get_gtk_theme()
    if not gtk_theme:
        return DEFAULT_BACKGROUND
    try:
        themes = json.loads(THEMES_JSON.read_text(encoding="utf-8"))["themes"]
    except (OSError, ValueError, KeyError, TypeError):
        return DEFAULT_BACKGROUND
    for theme in themes:
        if theme.get("gtk_theme") == gtk_theme:
            wallpaper = (theme.get("wallpaper") or "").strip()
            if wallpaper:
                return wallpaper
    return DEFAULT_BACKGROUND


def current_theme_hot_corner():
    """The hot_corner value of the active Spaced theme, per themes.json.

    None when the active theme is not a known Spaced theme or the theme table
    predates the hot_corner field: the corner migration then waits for a login
    where the table can answer instead of guessing."""
    gtk_theme = get_gtk_theme()
    if not gtk_theme:
        return None
    try:
        themes = json.loads(THEMES_JSON.read_text(encoding="utf-8"))["themes"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    for theme in themes:
        if theme.get("gtk_theme") == gtk_theme:
            if "hot_corner" not in theme:
                return None
            return bool(theme["hot_corner"])
    return None


def migrate_removed_backgrounds(config):
    """Point accounts whose removed Euclid wallpaper got the theme default."""
    picture = get_picture_filename()
    if picture not in REMOVED_BACKGROUNDS:
        return
    set_picture_filename(theme_default_background())


def migrate_lock_screen(config):
    """Give the lock screen a picture that exists (issue #590).

    MATE's own default is not on the image, and a Spaced picture may still be
    saved under the .png name that 11.26.4 removed."""
    schema = "org.mate.screensaver"
    picture = get_picture_filename(schema)
    if not picture or Path(picture).exists():
        return
    if picture in BACKGROUND_ALIAS_JPGS:
        set_picture_filename(BACKGROUND_ALIAS_JPGS[picture], schema)
    else:
        set_picture_filename(theme_default_background(), schema)


def get_picture_filename(schema="org.mate.background"):
    try:
        result = subprocess.run(
            ["gsettings", "get", schema, "picture-filename"],
            capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode:
        return None
    return result.stdout.strip().strip("'\"")


def set_picture_filename(value, schema="org.mate.background"):
    try:
        subprocess.run(
            ["gsettings", "set", schema, "picture-filename",
             value],
            capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass


SYSTEM_BACKGROUND_CATALOGS = Path("/usr/share/mate-background-properties")


def system_catalog_lists(filename, catalogs=None):
    """True when a shipped MATE background catalog already offers ``filename``.

    The picker merges these with the user's backgrounds.xml, so a user entry for
    the .png alias duplicates the catalog's .jpg even when the user file has no
    .jpg entry of its own (rhY's PC, #443)."""
    directory = Path(catalogs) if catalogs else SYSTEM_BACKGROUND_CATALOGS
    try:
        files = sorted(directory.glob("*.xml"))
    except OSError:
        return False
    for catalog in files:
        try:
            root = ET.parse(catalog).getroot()
        except (ET.ParseError, OSError):
            continue
        for wallpaper in root.findall("wallpaper"):
            if (wallpaper.findtext("filename") or "").strip() == filename:
                return True
    return False


def migrate_wallpaper_aliases(config):
    """Point the desktop at the .jpg and drop duplicate .png picker entries."""
    picture = get_picture_filename()
    if picture in BACKGROUND_ALIAS_JPGS:
        set_picture_filename(BACKGROUND_ALIAS_JPGS[picture])
    path = config / "mate/backgrounds.xml"
    if not path.exists():
        return
    content = path.read_text(encoding="utf-8")
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        return
    filenames = [(wallpaper.findtext("filename") or "").strip()
                 for wallpaper in root.findall("wallpaper")]
    changed = False
    for alias, jpg in BACKGROUND_ALIAS_JPGS.items():
        if alias not in filenames:
            continue
        if jpg not in filenames and not system_catalog_lists(jpg):
            # Nothing else offers this wallpaper; deleting the only entry
            # would remove it instead of a duplicate.
            continue
        updated, count = re.subn(
            r"[ \t]*<wallpaper\b(?:(?!</wallpaper>).)*?<filename>"
            + re.escape(alias) + r"</filename>.*?</wallpaper>[ \t]*\n?",
            "", content, count=1, flags=re.DOTALL)
        if count:
            content = updated
            changed = True
    if changed:
        atomic_write(path, content, backup=False)


def migrate(config):
    """Run every migration that this account still needs.

    Each one stands alone: a damaged file stops its own migration, which is
    named in the log and tried again at the next login, never the others (#565).
    """
    state = config / "spaced"
    state.mkdir(parents=True, exist_ok=True)
    compiz = config / "compiz/compizconfig/Default.ini"
    failed = []

    def step(name, work, marker=None, version=""):
        marker = marker and state / marker
        if marker and marker.exists():
            return
        try:
            done = work()
            if marker and not (work is hot_corner and done is False):
                atomic_write(marker, version + "\n")
        except (OSError, configparser.Error, UnicodeError) as error:
            failed.append(name)
            print(f"Spaced desktop migration '{name}' will retry at next login: {error}",
                  file=sys.stderr)

    def hot_corner():
        # #464: the top-left hot corner belongs only to themes whose panel sits
        # along the top edge. Accounts still carry Spaced's old TopLeft corner;
        # it follows the active theme's hot_corner value. The marker is written
        # only once the theme table can answer, so an account whose theme is
        # unknown yet keeps its corner and retries at the next login.
        wanted = current_theme_hot_corner()
        if wanted is None:
            return False
        migrate_hot_corner(compiz, wanted)
        return True

    def desktop_9_26_2():
        generic_mime = config / "mimeapps.list"
        migrate_mime(generic_mime)
        generic = read_ini(generic_mime)
        inherited = generic["Default Applications"] if generic.has_section("Default Applications") else {}
        # Desktop-specific files take precedence over mimeapps.list in MATE.
        mate_mime = config / "mate-mimeapps.list"
        if mate_mime.exists():
            migrate_mime(mate_mime, inherited, repair_v1=True)
        migrate_compiz(compiz)
        btop = config / "btop/btop.conf"
        if not btop.exists():
            atomic_write(btop, 'graph_symbol = "block"\n')

    with (state / "desktop-migration.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        step("window focus", lambda: migrate_compiz_focus(compiz),
             "desktop-migration-10.26-v1", "10.26")
        # The 10.26 migration wrote the settings but forgot to activate the
        # plug-in. Use a new marker so already-upgraded accounts are repaired.
        step("Fire Writing", lambda: migrate_firepaint(compiz),
             "desktop-migration-11.26.2-firepaint-v2", "11.26.2")
        # The wheel-grab conflict is fixed: accounts that carry the recorded
        # workaround get their documented Shift+Super initiate back.
        step("Fire Writing shortcut", lambda: migrate_firepaint(compiz),
             "desktop-migration-11.26.2-firepaint-v3", "11.26.2")
        step("window previews", lambda: migrate_window_previews(compiz),
             "desktop-migration-10.26-window-previews-v1", "10.26.7")
        # The Grid plug-in ships in compiz-plugins-extra but was never activated.
        # Its upstream defaults already carry the Ctrl+Alt+Numpad bindings, so we
        # only turn the plug-in on; #446 asks for it by default.
        step("window grid", lambda: migrate_compiz_grid(compiz),
             "desktop-migration-11.26.5-compiz-grid-v1", "11.26.5")
        # Every skybox picture is a .jpg; Compiz cannot decode one unless the
        # imgjpeg plug-in is active (#466). The Xsession fragment normally
        # runs this before Compiz starts; this is the backstop.
        step("skybox pictures", lambda: migrate_imgjpeg_once(config))
        step("window frames", lambda: migrate_decoration_once(config))
        step("hot corner", hot_corner, "desktop-migration-12.26.2-hot-corner-v1", "12.26.2")
        step("spelling", lambda: migrate_spelling(config))
        step("menu editor", lambda: migrate_menu_editor(config / "menus/mate-applications.menu"))
        step("default applications", desktop_9_26_2, "desktop-migration-9.26.2-v1", "9.26.2")
        # Run this after the old screenshot migration, so existing accounts
        # retain its slot and the new defaults fill only what remains vacant.
        step("default shortcuts", lambda: migrate_default_hotkeys(compiz),
             "desktop-migration-10.26-default-hotkeys-v1", "10.26.7")
        step("laptop PrtSc key", lambda: migrate_laptop_print_key(compiz),
             "desktop-migration-1.27-laptop-print-key-v1", "1.27")
        step("cube window edges", lambda: migrate_window_depth(compiz),
             "desktop-migration-1.27-window-depth-v1", "1.27")
        # #443: picker entries saved under the old .png alias paths make every
        # Spaced wallpaper show twice in Appearance > Background.
        step("wallpaper names", lambda: migrate_wallpaper_aliases(config),
             "desktop-migration-11.26.4-wallpaper-aliases-v1", "11.26.4")
        # 12.26.2 removed the Euclid wallpapers; accounts that still had one
        # selected must not point at a missing file.
        step("removed wallpapers", lambda: migrate_removed_backgrounds(config),
             "desktop-migration-12.26.2-removed-wallpapers-v1", "12.26.2")
        step("lock screen picture", lambda: migrate_lock_screen(config),
             "desktop-migration-12.26.4-lock-screen-v1", "12.26.4")
    return not failed


if __name__ == "__main__":
    try:
        config = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        if sys.argv[1:] == ["--imgjpeg"]:
            # The Xsession fragment (etc/X11/Xsession.d/12spaced-compiz-imgjpeg)
            # runs both profile repairs before the session and Compiz start.
            migrate_imgjpeg_once(config)
            migrate_decoration_once(config)
        elif not migrate(config):
            sys.exit(1)
    except (OSError, configparser.Error, UnicodeError) as error:
        print(f"Spaced desktop migration will retry at next login: {error}", file=sys.stderr)
        sys.exit(1)
