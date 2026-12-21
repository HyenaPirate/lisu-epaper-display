"""Offline release & recovery checks. Generates only disposable signing keys."""
import os
from pathlib import Path
import tempfile
import subprocess
import unittest
from unittest.mock import patch
from tools.package_pi import build
from updater import core


class Releases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = self.home = Path(tmp.name)
        env = patch.multiple(core, HOME=home, WORK=home/".updates")
        env.start()
        self.addCleanup(env.stop)
        private = subprocess.check_output(["openssl","genpkey","-algorithm","ED25519"])
        pub = subprocess.check_output(["openssl","pkey","-pubout"],input=private)
        (home/"release.pub").write_bytes(pub)
        (home/"VERSION").write_text("1.0.1")
        for file in ("main.py","communication/service_runner.py","settings.py","config.py","updater/core.py"):
            (home/file).parent.mkdir(exist_ok=True)
            (home/file).write_text("ok = True")
        self.data = home/"storage/data/settings.json"
        self.data.parent.mkdir(parents=True)
        self.data.write_text('{"keep":true}')
        build(home, home/"dist","1.0.1",private)
        (home/"VERSION").write_text("1.0.0")

    def stage(self):
        def fake(url, limit):
            return (self.home/"dist"/url.split("/")[-1]).read_bytes()
        with patch.object(core,"fetch",fake):
            core.stage("1.0.1",lambda x:None)

    def test_signed_switch_and_recovery(self):
        self.stage()
        self.assertFalse((core.location("1.0.1")/"storage/data/settings.json").exists())
        core.activate(core.state(),"1.0.1")
        self.assertTrue(core.state()["trial"])
        core.rollback(core.state(),"failed")
        self.assertEqual(core.state()["active"],"base")
        self.assertEqual(self.data.read_text(),'{"keep":true}')
        with self.assertRaises(ValueError):
            core.activate(core.state(),"1.0.1")

    def test_tamper(self):
        (self.home/"dist/pi.zip").write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError,"hash"):
            self.stage()
        (self.home/"dist/release.sig").write_bytes(b"x"*64)
        with self.assertRaises(subprocess.CalledProcessError):
            self.stage()
        self.assertEqual(core.state()["active"],"base")

    def test_versions(self):
        self.assertGreater(core.version("1.10.0"),core.version("1.9.9"))
        for bad in ["../other","1.0.2-beta","-1.0.0","1.0.2/"]:
            with self.assertRaises(ValueError):
                core.version(bad)


if __name__=="__main__":
    unittest.main()
