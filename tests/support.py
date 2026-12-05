import os
import tempfile
import unittest
from pathlib import Path


class RootCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self._saved = {
            key: os.environ.get(key)
            for key in ("RADAR_ROOT", "RADAR_FAKE_GROK", "RADAR_FAKE_SCRIPT")
        }
        os.environ["RADAR_ROOT"] = str(self.root)
        os.environ.pop("RADAR_FAKE_GROK", None)
        os.environ.pop("RADAR_FAKE_SCRIPT", None)

    def tearDown(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._tmp.cleanup()
