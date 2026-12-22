"""GParted live-session polkit authorization regressions."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
POLKIT_RULE = ROOT / "overlays/etc/polkit-1/rules.d/49-spaced-live-gparted.rules"

# Evaluate the shipped rule in a polkit stub harness: register the rule, then
# call it with concrete (action, subject) pairs and record what it returns.
HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const rules = [];
const polkit = {
    Result: { YES: 'yes', NO: 'no', AUTH_ADMIN_IDENTITY: 'authadmin', CHALLENGE: 'challenge' },
    addRule(fn) { rules.push(fn); },
};
vm.runInNewContext(src, { polkit, console });
const cases = JSON.parse(process.argv[3]);
const out = [];
for (const c of cases) {
    const action = {
        id: c.actionId,
        lookup(k) { return k === 'org.freedesktop.policykit.exec.path' ? c.execPath : undefined; },
    };
    const subject = { user: c.user, local: c.local, active: c.active };
    let result;
    for (const fn of rules) {
        result = fn(action, subject);
        if (result !== undefined) break;
    }
    out.push({ name: c.name, result: result === undefined ? null : result });
}
console.log(JSON.stringify(out));
"""


def evaluate(cases):
    with tempfile.TemporaryDirectory() as temp:
        harness = Path(temp) / "harness.js"
        harness.write_text(HARNESS, encoding="utf-8")
        run = subprocess.run(
            ["node", str(harness), str(POLKIT_RULE), json.dumps(cases)],
            capture_output=True, text=True, timeout=30)
    if run.returncode != 0:
        raise AssertionError(f"polkit harness failed: {run.stderr}")
    return {row["name"]: row["result"] for row in json.loads(run.stdout)}


@unittest.skipUnless(shutil.which("node"), "needs node to evaluate the polkit rule")
class GPartedPolkitTests(unittest.TestCase):
    def test_file_exists(self):
        self.assertTrue(POLKIT_RULE.is_file(), "polkit rule file is missing")

    def test_live_active_user_may_start_gparted(self):
        result = evaluate([{"name": "live", "user": "user", "local": True,
                            "active": True, "actionId": "org.gnome.gparted"}])
        self.assertEqual(result["live"], "yes")

    def test_live_active_user_may_exec_gparted(self):
        result = evaluate([{"name": "exec", "user": "user", "local": True, "active": True,
                            "actionId": "org.freedesktop.policykit.exec",
                            "execPath": "/usr/sbin/gparted"}])
        self.assertEqual(result["exec"], "yes")

    def test_non_live_user_is_denied(self):
        # The regression the old substring test never caught: an installed
        # system user must not get the live-session allowance.
        result = evaluate([
            {"name": "root", "user": "root", "local": True, "active": True,
             "actionId": "org.gnome.gparted"},
            {"name": "alice", "user": "alice", "local": True, "active": True,
             "actionId": "org.gnome.gparted"},
            {"name": "root-exec", "user": "root", "local": True, "active": True,
             "actionId": "org.freedesktop.policykit.exec", "execPath": "/usr/sbin/gparted"},
        ])
        self.assertEqual(result, {"root": None, "alice": None, "root-exec": None})

    def test_inactive_or_remote_session_is_denied(self):
        result = evaluate([
            {"name": "inactive", "user": "user", "local": True, "active": False,
             "actionId": "org.gnome.gparted"},
            {"name": "remote", "user": "user", "local": False, "active": True,
             "actionId": "org.gnome.gparted"},
        ])
        self.assertEqual(result, {"inactive": None, "remote": None})

    def test_exec_of_another_binary_is_denied(self):
        result = evaluate([{"name": "other", "user": "user", "local": True, "active": True,
                            "actionId": "org.freedesktop.policykit.exec",
                            "execPath": "/usr/sbin/sgdisk"}])
        self.assertIsNone(result["other"])

    def test_is_live_only_removed_by_calamares(self):
        cleanup = (ROOT / "overlays/etc/calamares/modules/shellprocess@spaced-cleanup.conf").read_text(
            encoding="utf-8")
        self.assertIn("49-spaced-live-gparted.rules", cleanup)


if __name__ == "__main__":
    unittest.main()