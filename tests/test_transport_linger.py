"""Windows port: handled request folders stay in the inbox for LINGER_S before they are removed."""
import os
import shutil
import tempfile
import time
import unittest

from davinci_mcp import transport
from davinci_mcp.transport import BridgeClient


class LingerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.client = BridgeClient(state_dir=self.tmp, log=lambda line: None)
        self.client.ensure_dirs()

    def _folder(self, name, age):
        path = os.path.join(self.client.inbox, name)
        os.mkdir(path)
        os.mkdir(os.path.join(path, "0000-00"))
        t = time.time() - age
        os.utime(path, (t, t))
        return path

    def test_cleanup_keeps_the_request_and_recent_ones(self):
        current = self._folder("cur1", 0)
        recent = self._folder("recent1", transport.LINGER_S / 2)
        old = self._folder("old1", transport.LINGER_S + 5)
        with open(self.client.pending, "a"):
            pass
        os.mkdir(os.path.join(self.client.inbox, "cur1.tmp"))
        self.client._cleanup("cur1")
        self.assertTrue(os.path.isdir(current))
        self.assertTrue(os.path.isdir(recent))
        self.assertFalse(os.path.exists(old))
        self.assertFalse(os.path.exists(os.path.join(self.client.inbox, "cur1.tmp")))
        self.assertFalse(os.path.exists(self.client.pending))

    def test_prune_skips_tmp_and_files(self):
        old_tmp = self._folder("x.tmp", transport.LINGER_S + 5)
        with open(os.path.join(self.client.inbox, "note"), "w") as f:
            f.write("x")
        self.assertEqual(self.client._prune(), 0)
        self.assertTrue(os.path.isdir(old_tmp))


if __name__ == "__main__":
    unittest.main()
