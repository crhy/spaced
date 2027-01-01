#!/usr/bin/env python3
"""Draw the folder icons of the themes that recreate another system (#680).

Each system's own folder, compared with screenshots of the original: Windows 7
stands on its edge like an open book, XP at an angle, Windows 11 is flat yellow in its light and dark mode alike
(its own folders, such as Documents, have a colour each), macOS is
light blue with a pressed-in symbol, Ubuntu is Yaru orange, Android the Material shape,
Windows 3.11 and GeoWorks are pixels with a black outline. Run it after a change here;
the pictures it writes are committed.
"""
from pathlib import Path

ICONS = Path(__file__).resolve().parents[1] / "overlays/usr/share/icons"
MARKS = {"folder-documents": "documents", "folder-download": "download", "folder-music": "music",
         "folder-pictures": "pictures", "folder-videos": "videos", "folder-templates": "templates",
         "folder-publicshare": "public", "user-desktop": "desktop"}
ALIASES = {"folder-open": "folder", "folder-visiting": "folder", "folder-drag-accept": "folder",
           "inode-directory": "folder", "folder-downloads": "folder-download", "folder-picture": "folder-pictures",
           "folder-image": "folder-pictures", "folder-video": "folder-videos", "folder-public": "folder-publicshare"}

# One-colour symbols on a 24 x 24 grid; {c} is their colour.
SYMBOLS = {
    "documents": '<path fill="{c}" fill-rule="evenodd" d="M5 2h9l5 5v15H5zm3 8v2h8v-2zm0 4v2h8v-2zm0 4v2h5v-2z"/>',
    "download": '<path fill="{c}" d="M10 2h4v9h5l-7 7-7-7h5zM4 20h16v2.5H4z"/>',
    "music": '<path fill="{c}" d="M9 3l11-2v15a3.5 3 0 1 1-2.4-2.9V6.200L11.400 7.400V19A3.500 3 0 1 1 9 16.100z"/>',
    "pictures": '<path fill="{c}" fill-rule="evenodd" d="M2 4h20v16H2zm2.500 13.500h15l-5-7-3.500 4.500-2.500-3zM8 6.500a2 2 0 1 0 0 4 2 2 0 0 0 0-4z"/>',
    "videos": '<path fill="{c}" fill-rule="evenodd" d="M2 4h20v16H2zm7.500 4v8l7-4z"/>',
    "templates": '<path fill="{c}" fill-rule="evenodd" d="M3 21l4-1L21 6l-3-3L4 17zM12 19h9v2.500h-9z"/>',
    "public": '<path fill="{c}" d="M12 3a4.500 4.500 0 1 1 0 9 4.500 4.500 0 0 1 0-9zM3 21c0-5 4-7.500 9-7.500s9 2.500 9 7.500z"/>',
    "desktop": '<path fill="{c}" fill-rule="evenodd" d="M2 4h20v13h-8v2h3v2H7v-2h3v-2H2zm2 2v9h16V6z"/>',
}
# Windows puts a small coloured object in front of the folder.
COLOURS = {"documents": "#4a78b8", "download": "#1f9d55", "music": "#d9541e", "pictures": "#2b86d9",
           "videos": "#7a4fc0", "templates": "#5d6b7a", "public": "#2f8f9d", "desktop": "#1673c8"}


def gradient(name, top, bottom):
    return (f'<linearGradient id="{name}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{top}"/>'
            f'<stop offset="1" stop-color="{bottom}"/></linearGradient>')


def symbol(mark, colour, x, y, scale):
    return f'<g transform="translate({x} {y}) scale({scale})">{SYMBOLS[mark].format(c=colour)}</g>' if mark else ""


def badge(mark, x, y, size):
    """A white tile with the coloured symbol, in front of the folder."""
    if not mark:
        return ""
    return (f'<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="3" fill="#ffffff" stroke="#00000030"/>'
            + symbol(mark, COLOURS[mark], x + size * .14, y + size * .14, round(size * .72 / 24, 3)))


# Windows 11 gives its own folders a colour each: tab, then the front from top to bottom.
FLUENT = {"desktop": ("#0b63ad", "#35c5f0", "#0a6fd0"), "documents": ("#64788d", "#a8bbcc", "#788fa5"),
          "download": ("#0d7049", "#33c48d", "#11905c"), "music": ("#ad531d", "#f08c5b", "#d8566c"),
          "pictures": ("#0d56a3", "#45a8f2", "#1a6dd2"), "videos": ("#5529a0", "#a664ea", "#7833c6")}


def windows11(mark):
    tab, top, bottom = FLUENT.get(mark, ("#f0b429", "#ffe08a", "#ffc83d"))
    return (gradient("b", tab, tab if mark in FLUENT else "#dd9a14") + gradient("f", top, bottom),
            '<path fill="url(#b)" d="M4 15a4 4 0 0 1 4-4h14c1.500 0 2.600.500 3.600 1.500L30 17h26a4 4 0 0 1 4 4v28H4z"/>'
            '<path fill="url(#f)" d="M4 26a4 4 0 0 1 4-4h17c1.500 0 2.700-.400 3.800-1.300L31 19h25a4 4 0 0 1 4 4v27a4 4 0 0 1-4 4H8a4 4 0 0 1-4-4z"/>'
            + (symbol(mark, "#ffffff", 20, 25.500, 1) if mark in FLUENT else badge(mark, 34, 30, 26)))


def windows7(mark):
    """An open folder standing on its edge like a book: the spine at the left, the cover
    towards you, the inside of the back with its tab at the right."""
    front = ("M12 4.500c0-1.200.900-1.700 1.800-1L24.300 12.600c.500.500.800 1 .800 1.700v25.500l-1 1.200v18.600"
             "c0 1.300-1.100 1.700-1.900.800L12.700 49.200c-.500-.600-.700-1-.700-1.700z")
    halo = (symbol(mark, COLOURS[mark], 31, 32, 1.1).replace(
        "<path ", '<path stroke="#ffffff" stroke-width="3.500" stroke-linejoin="round" paint-order="stroke" ', 1)
        if mark else "")
    return ('<linearGradient id="b" x1="0" y1="0" x2="1" y2=".35"><stop offset="0" stop-color="#b59a48"/>'
            '<stop offset=".45" stop-color="#e3c968"/><stop offset="1" stop-color="#f3e08f"/></linearGradient>'
            + gradient("f", "#fff5b4", "#f4d868")
            + '<radialGradient id="s"><stop offset="0" stop-color="#000000" stop-opacity=".35"/>'
            '<stop offset="1" stop-color="#000000" stop-opacity="0"/></radialGradient>',
            '<ellipse cx="44" cy="53" rx="18" ry="6" fill="url(#s)" transform="rotate(-14 44 53)"/>'
            '<path fill="#f6e596" stroke="#c9a53c" stroke-width=".8" stroke-linejoin="round" '
            'd="M13 3.200l33 5.300c.800.100 1.200.600 1.200 1.400V35l2 1.300c.500.400.800.800.800 1.500v13.400'
            'c0 .800-.300 1.300-1 1.600l-4.800 3c-.500.300-1 .300-1.600.200L24 52z"/>'
            '<path fill="url(#b)" d="M15 5.300l29.300 4.800v43.700L24 50.200z"/>'
            '<path fill="#ffffff" d="M45.800 38.500l2 .300v10.400l-2-.300z"/><path fill="#3f8fe0" d="M45.800 46.800l2 .300v2.100l-2-.300z"/>'
            f'<path fill="url(#f)" stroke="#d3ac3e" stroke-width=".8" stroke-linejoin="round" d="{front}"/>'
            '<path fill="none" stroke="#ffffff" stroke-width="1.300" opacity=".85" d="M14 5l9.700 8.700v25.600"/>'
            + halo)


def windowsxp(mark):
    return (gradient("b", "#f3d470", "#d6a83a") + gradient("f", "#fffbd6", "#f7d66b"),
            '<path fill="#00000030" d="M14 56l36-5 6-3-6 7-34 5z"/>'
            '<path fill="url(#b)" stroke="#a87d1c" stroke-linejoin="round" d="M8 14l12-4 5 3 23-5 4 3v38l-4 2L8 52z"/>'
            '<path fill="url(#f)" stroke="#b78a24" stroke-linejoin="round" d="M12 19l13-3.500 4 2.500 24-5.500c1.500-.300 2.500.500 2.500 2V49c0 1.200-.600 1.800-1.700 2L15 58.500c-1.800.400-3-.400-3-2.200z"/>'
            '<path fill="none" stroke="#ffffff" stroke-width="1.300" opacity=".8" d="M13.700 21l11.300-3 4 2.500 24-5.500"/>'
            + badge(mark, 33, 32, 25))


def macos(mark):
    return (gradient("b", "#3fa3e8", "#2f8fd6") + gradient("f", "#85d1fb", "#4fb2f2"),
            '<path fill="url(#b)" d="M4 15a5 5 0 0 1 5-5h13c1.600 0 2.800.500 3.900 1.500l2.200 2c1 .900 2.100 1.300 3.600 1.300H55a5 5 0 0 1 5 5V40H4z"/>'
            '<path fill="url(#f)" d="M4 25a4.500 4.500 0 0 1 4.500-4.500h47A4.500 4.500 0 0 1 60 25v24a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5z"/>'
            '<path fill="#ffffff" opacity=".45" d="M8.500 20.500h47A4.500 4.500 0 0 1 60 25v.800a4.500 4.500 0 0 0-4.500-4.300h-47A4.500 4.500 0 0 0 4 25.800V25a4.500 4.500 0 0 1 4.500-4.500z"/>'
            + symbol(mark, "#ffffff", 21.500, 28.100, .9).replace("<g ", '<g opacity=".45" ', 1) + symbol(mark, "#2b86cf", 21.500, 27.200, .9))


def ubuntu(mark):
    return (gradient("b", "#a93a14", "#8f2f10") + gradient("f", "#f07746", "#e2581f"),
            '<path fill="url(#b)" d="M5 14a4 4 0 0 1 4-4h15c1.300 0 2.300.400 3.200 1.300L31 15h24a4 4 0 0 1 4 4v22H5z"/>'
            '<path fill="url(#f)" d="M5 24a3.500 3.500 0 0 1 3.500-3.500h47A3.500 3.500 0 0 1 59 24v26a4 4 0 0 1-4 4H9a4 4 0 0 1-4-4z"/>'
            '<path fill="#ffffff" opacity=".22" d="M8.500 20.500h47A3.500 3.500 0 0 1 59 24v1a3.500 3.500 0 0 0-3.500-3.500h-47A3.500 3.500 0 0 0 5 25v-1a3.500 3.500 0 0 1 3.500-3.500z"/>'
            + (symbol(mark, "#7c2a0d", 21.500, 27, .87) or '<rect x="26" y="26" width="12" height="2.500" rx="1.250" fill="#7c2a0d"/>'))


def android(mark):
    return ("", '<path fill="#8ab4f8" d="M10 12h15a4 4 0 0 1 2.800 1.200L32 17.500h22a5 5 0 0 1 5 5V49a5 5 0 0 1-5 5H10a5 5 0 0 1-5-5V17a5 5 0 0 1 5-5z"/>'
            + symbol(mark, "#174ea6", 21.500, 25, .87))


def pixels(fill, shade, mark):
    """A 32 x 32 pixel folder, drawn twice as large."""
    small = symbol(mark, "#000080", 9.500, 12.500, .56)
    return ("", '<g transform="scale(2)" shape-rendering="crispEdges"><path fill="#808080" d="M5 27h25V11h-1v15H5z"/>'
            '<path fill="#000000" d="M4 6h9v1h1v1h1v1h14v17H3V7h1z"/>'
            f'<path fill="{fill}" d="M5 7h7v1h1v1h1v1h14v15H4V8h1z"/>'
            f'<path fill="#ffffff" d="M4 11h23v1H5v12H4z"/><path fill="{shade}" d="M27 11h1v14H5v-1h22z"/></g>'
            + (f'<g transform="scale(2)">{small}</g>' if small else ""))


THEMES = {
    "Win11-Light": windows11, "Win11-Dark": windows11, "Win7": windows7, "Win7Aero-Dark": windows7,
    "WinXP": windowsxp, "MacOS": macos, "Ubuntu": ubuntu, "Android": android,
    "Win311": lambda mark: pixels("#ffff00", "#808000", mark),
    "Geoworks": lambda mark: pixels("#ffffc0", "#c0c080", mark),
}


def main():
    for theme, draw in THEMES.items():
        places = ICONS / f"Spaced-Icons-{theme}/scalable/places"
        apps = places.parent / "spaced-apps"
        for name, mark in {"folder": None, **MARKS}.items():
            defs, body = draw(mark)
            target = places / f"{name}.svg"
            target.unlink(missing_ok=True)
            target.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">'
                              + (f"<defs>{defs}</defs>" if defs else "") + body + "</svg>\n", encoding="utf-8")
        for alias, name in ALIASES.items():
            link = places / f"{alias}.svg"
            link.unlink(missing_ok=True)
            link.symlink_to(f"{name}.svg")
        # The icon packs link these names to the picture of the file manager.
        for name in ("folder", "folder-open", "folder-visiting", "inode-directory"):
            link = apps / f"{name}.svg"
            link.unlink(missing_ok=True)
            link.symlink_to("../places/folder.svg")


if __name__ == "__main__":
    main()
