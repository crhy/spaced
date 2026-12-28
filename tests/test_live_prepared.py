"""Run the image generator and source its live-config fragment in isolation."""
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/iso/configure.d/30-live-user.sh'


class PreparedLiveConfig(unittest.TestCase):
    def markers(self, locales, command):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'cmdline').write_text(command + '\n')
            generator = SCRIPT.read_text().split('prepared=/etc/live/config.conf.d/', 1)[1]
            generator = generator.replace('/proc/cmdline', 'cmdline')
            generator = generator.replace('/var/lib/live/config', 'markers')
            subprocess.run(['bash', '-euc', 'locale() { echo "$available"; }\n'
                            'available=$1\nprepared=' + generator, 'build', locales],
                           cwd=root, check=True)
            subprocess.run(['sh', '-ec', '. ./spaced-prepared.conf'], cwd=root, check=True)
            return {p.name for p in (root / 'markers').glob('*')}

    def test_missing_locale_falls_back_to_live_config(self):
        self.assertEqual(self.markers('C', ''), {'tzdata'})

    def test_prepared_defaults_and_unrelated_options(self):
        self.assertEqual(self.markers('C\nen_US.utf8', 'otherlocales=x mytimezone=y'),
                         {'locales', 'tzdata'})

    def test_each_boot_override_is_independent(self):
        for prefix in ('', 'live-config.'):
            self.assertEqual(self.markers('en_US.utf8', prefix + 'timezone=Europe/Rome'),
                             {'locales'})
            self.assertEqual(self.markers('en_US.utf8', 'quiet ' + prefix + 'locales=it_IT.UTF-8'),
                             {'tzdata'})
