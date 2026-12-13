"""Issue #424: the measured idle-wakeup lever ships to upgraded systems.

A 7.2+ kernel arms far more short one-shot timers per CPU while idle than a
7.1.x kernel (~2.4x LOC, ~2.8x context switches), and no userland config
reproduces or removes it. The one measured lever is proactive compaction:
vm.compaction_proactiveness=0 trimmed idle cost from 83.2 to 77.3 ctxt/s and
87.1 to 80.2 LOC/s (two boots each, 60 s quiet window at uptime 300 s). An
~7% trim of the excess, not a fix; the kernel stays unpatched and the
upstream report is drafted in docs/upstream/. procps applies the file at boot,
so no maintainer-script application is needed.
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONF = ROOT / 'overlays/etc/sysctl.d/60-spaced-idle-compaction.conf'
BUILDER = ROOT / 'scripts/iso/build-local-packages.sh'


class IdleCompactionSysctlTests(unittest.TestCase):
    def test_the_setting_is_present_and_commented(self):
        text = CONF.read_text(encoding='utf-8')
        self.assertIn('vm.compaction_proactiveness = 0', text)
        self.assertIn('#424', text,
                      'the setting must carry its issue reference')
        keys = [line for line in text.splitlines()
                if line.strip() and not line.lstrip().startswith('#')]
        self.assertEqual(len(keys), 1, 'only the measured lever may be set')

    def test_upgraded_systems_receive_the_file(self):
        builder = BUILDER.read_text(encoding='utf-8')
        self.assertIn('etc/sysctl.d/60-spaced-idle-compaction.conf', builder,
                      'the file must be in a package path list or test_overlay_packaging fails')


if __name__ == '__main__':
    unittest.main()