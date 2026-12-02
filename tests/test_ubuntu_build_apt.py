import os
from pathlib import Path
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / 'distros/ubuntu-gnome/build-apt.sh'


class UbuntuBuildAptTests(unittest.TestCase):
    def run_update(self, reachable_mirror):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sources = root / 'etc/apt/sources.list.d/ubuntu.sources'
            sources.parent.mkdir(parents=True)
            suites_and_key = (
                'Suites: resolute resolute-updates resolute-security\n'
                'Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg\n'
            )
            sources.write_text('URIs: http://archive.ubuntu.com/ubuntu\n' + suites_and_key)
            result = subprocess.run(
                ['bash', '-eu', '-c', '''
                guest() {
                    [[ "$*" == 'apt-get -o Acquire::Retries=2 -o Acquire::https::Timeout=20 -o Acquire::Languages=none -o APT::Update::Error-Mode=any update' ]] || return 2
                    grep -Fxq "URIs: $reachable_mirror" "$root/etc/apt/sources.list.d/ubuntu.sources"
                }
                source "$1"
                update_build_apt
                ''', 'test-ubuntu-apt', str(SCRIPT)],
                env=dict(os.environ, root=str(root), reachable_mirror=reachable_mirror),
                capture_output=True, text=True, check=False,
            )
            self.assertTrue(sources.read_text().endswith(suites_and_key))
            return result

    def test_uses_next_mirror_when_primary_fails(self):
        result = self.run_update('https://mirrors.kernel.org/ubuntu')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('https://archive.ubuntu.com/ubuntu', result.stdout)
        self.assertIn('https://mirrors.kernel.org/ubuntu', result.stdout)
        self.assertNotIn('https://mirrors.ustc.edu.cn/ubuntu', result.stdout)

    def test_fails_after_all_mirrors_fail(self):
        result = self.run_update('')
        self.assertEqual(result.returncode, 1)
        self.assertIn('https://mirrors.ustc.edu.cn/ubuntu', result.stdout)
        self.assertIn('Failed to refresh signed Ubuntu build indexes', result.stderr)
