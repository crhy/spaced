"""Restart advice must survive transient update results and collapsed logs."""
import ast
from pathlib import Path
import re
from types import SimpleNamespace
import unittest


SOURCE = (Path(__file__).resolve().parents[1]
          / "overlays/usr/lib/spaced-linux/spaced-update.py")
HELPER = (Path(__file__).resolve().parents[1]
          / "overlays/usr/lib/spaced-linux/spaced-update-helper")


def top_level(*names):
    """Exec the named top-level assignments and functions from the source."""
    tree = ast.parse(SOURCE.read_text())
    nodes, found = [], set()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            nodes.append(node)
            found.add(node.name)
        elif isinstance(node, ast.Assign):
            targets = [target.id for target in node.targets
                       if isinstance(target, ast.Name) and target.id in names]
            if targets:
                nodes.append(node)
                found.update(targets)
    if missing := set(names) - found:
        raise AssertionError(f"missing definitions in the source: {sorted(missing)}")
    namespace = {}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), "exec"),
         namespace)
    return namespace


def method_of(class_name, method_name):
    tree = ast.parse(SOURCE.read_text())
    cls = next(node for node in tree.body
               if isinstance(node, ast.ClassDef) and node.name == class_name)
    return next(node for node in cls.body
                if isinstance(node, ast.FunctionDef) and node.name == method_name)


class RebootNoticeTests(unittest.TestCase):
    def setUp(self):
        self.tree = ast.parse(SOURCE.read_text())

    def test_notice_is_wrapped_selectable_and_explains_recovery(self):
        nodes = [node for node in self.tree.body
                 if (isinstance(node, ast.FunctionDef)
                     and node.name == "make_reboot_notice")
                 or (isinstance(node, ast.Assign)
                     and any(isinstance(target, ast.Name)
                             and target.id == "ELOGIND_REBOOT_NOTICE"
                             for target in node.targets))]
        properties = {}
        label = SimpleNamespace(
            set_max_width_chars=lambda value: properties.update(width=value),
            set_selectable=lambda value: properties.update(selectable=value))

        def make_label(text, style, wrap=False):
            properties.update(text=text, style=style, wrap=wrap)
            return label

        namespace = {"make_label": make_label}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), "exec"),
             namespace)
        self.assertIs(namespace["make_reboot_notice"](), label)
        self.assertTrue(properties["wrap"])
        self.assertTrue(properties["selectable"])
        self.assertEqual(properties["width"], 80)
        for phrase in ("Restart required after elogind updates", "save your work",
                       "network or audio", "reboot from a terminal",
                       "wait until package installation has stopped"):
            self.assertIn(phrase, properties["text"])

    def test_both_tabs_pack_notice_directly_outside_status_and_logs(self):
        # Issue #494: both pages now scroll their content inside a `body` box,
        # so the notice is packed directly into that box — still a sibling of
        # the status card and the collapsed logs, never nested inside either.
        for class_name, method_name in (
                ("App", "_build_updates_page"),
                ("OsUpdateTab", "__init__")):
            with self.subTest(tab=class_name):
                cls = next(node for node in self.tree.body
                           if isinstance(node, ast.ClassDef) and node.name == class_name)
                method = next(node for node in cls.body
                              if isinstance(node, ast.FunctionDef)
                              and node.name == method_name)
                expected = "body.pack_start(make_reboot_notice(), False, False, 0)"
                self.assertIn(expected, [ast.unparse(node) for node in method.body])


class ElogindAnnouncementTests(unittest.TestCase):
    """An update that carries elogind must say so before it starts.

    The login service is replaced by such an update and the running desktop
    session does not survive it (11.26.1: Flatpak applications lost name
    resolution, PulseAudio failed to start), so the restart has to be
    announced while the user can still save their work.
    """

    def setUp(self):
        self.namespace = top_level("ELOGIND_PACKAGES", "elogind_in_update")

    def test_only_the_coordinated_elogind_set_counts(self):
        detect = self.namespace["elogind_in_update"]
        for name in ("elogind", "libelogind0", "libelogind-compat", "libpam-elogind"):
            with self.subTest(name=name):
                self.assertTrue(detect([{"name": name, "package": f"{name}:amd64"}]))
        self.assertFalse(detect([{"name": "firefox-esr", "package": "firefox-esr"}]))
        self.assertFalse(detect([]))

    def test_the_set_matches_the_one_the_root_helper_installs(self):
        # issue #419 publishes the four as one coordinated set; Spaced Update
        # must announce the same four or the two drift apart.
        helper = HELPER.read_text()
        match = re.search(r"(?m)^ *for PACKAGE in (elogind[^;\n]*); do$", helper)
        self.assertIsNotNone(match, "the helper no longer names the elogind set")
        self.assertEqual(tuple(match.group(1).split()),
                         tuple(self.namespace["ELOGIND_PACKAGES"]))

    def test_the_worker_announces_it_before_the_transaction_starts(self):
        source = ast.unparse(method_of("App", "_os_update_worker"))
        self.assertIn("elogind_in_update(enumerate_apt())", source)
        announce = source.index("elogind_in_update")
        self.assertLess(announce, source.index("plan_command()"),
                        "the restart is announced after the update has started")


if __name__ == "__main__":
    unittest.main()
