"""Integration check with a real subprocess and disposable hardware-free releases."""
import os
from pathlib import Path
import tempfile
import subprocess
import sys
import unittest
import json

ROOT = Path(__file__).resolve().parents[1]
APP = """
import os,time,json
from pathlib import Path
work = Path(os.environ["EPAPER_HOME"])/".updates"
ver = os.environ["EPAPER_VERSION"]
if ver=="1.0.0" and not (work/"tried").exists():
    (work/"tried").touch()
    (work/"switch.json").write_text(json.dumps({"target":"1.0.1"}))
    try:
        time.sleep(20)
    except KeyboardInterrupt:
        pass
elif ver=="1.0.1":
    if os.getenv("BROKEN"):
        raise SystemExit(1)
    (work/"healthy").touch()
    time.sleep(2)
else:
    (work/"restored").touch()
"""


class Launcher(unittest.TestCase):
    def test_trial(self):
        for broken in (True,False):
            with self.subTest(broken=broken), tempfile.TemporaryDirectory() as tmp:
                home = Path(tmp)
                work = home/".updates"
                for ver, path in (("1.0.0",home),("1.0.1",work/"versions"/"1.0.1")):
                    (path/"communication").mkdir(parents=True)
                    (path/"VERSION").write_text(ver)
                    (path/"communication/service_runner.py").write_text(APP)
                env = dict(os.environ,EPAPER_HOME=tmp, BROKEN="yes" if broken else "")
                subprocess.run([sys.executable,"-c",
                    "import updater.launcher as u; u.PROBATION=.1; u.RESTART_DELAY=.01; raise SystemExit(u.supervise())"],
                    cwd=ROOT,env=env,check=True,timeout=12)
                data=json.loads((work/"state.json").read_text())
                self.assertEqual(data["active"],"base" if broken else "1.0.1")
                self.assertFalse(data["trial"])
                self.assertEqual((work/"restored").exists(),broken)


if __name__=="__main__":
    unittest.main()
