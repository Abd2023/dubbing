import os
import subprocess
import sys
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import app
from lifecycle import StudioSessions, contain_worker, close_worker


class ShutdownTests(unittest.TestCase):
    def test_last_tab_grace_period_and_reload(self):
        session = StudioSessions()
        with patch("lifecycle.time.monotonic", return_value=100) as clock:
            self.assertFalse(session.expired())
            session.notify("first")
            session.notify("second")
            session.notify("first", leaving=True)
            clock.return_value = 110
            self.assertFalse(session.expired())
            session.notify("second", leaving=True)
            clock.return_value = 112
            self.assertFalse(session.expired())
            session.notify("reloaded")
            clock.return_value = 119
            self.assertFalse(session.expired())
            session.notify("reloaded", leaving=True)
            clock.return_value = 125
            self.assertTrue(session.expired())

    def test_shutdown_rejects_unmarked_requests(self):
        client = TestClient(app.app)
        with patch.object(app, "stop_studio") as stop:
            self.assertEqual(client.post("/api/shutdown").status_code, 403)
            self.assertEqual(client.post("/api/shutdown", headers={"origin": "https://example.com",
                             "X-Studio-Action": "stop"}).status_code, 403)
            stop.assert_not_called()
            self.assertEqual(client.post("/api/shutdown", headers={"X-Studio-Action": "stop"}).status_code, 200)
            stop.assert_called_once()

    @unittest.skipUnless(os.name == "nt", "Windows process tree")
    def test_closing_handle_stops_worker_and_child(self):
        import ctypes
        from ctypes import wintypes
        api = ctypes.WinDLL("kernel32")
        api.OpenProcess.restype = wintypes.HANDLE
        script = ("import subprocess,sys,time; input(); "
                  "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(15)']); "
                  "print(child.pid,flush=True);time.sleep(15)")
        with subprocess.Popen([sys.executable, "-c", script], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            job = contain_worker(proc)
            proc.stdin.write(b"go\n")
            proc.stdin.flush()
            pid = int(proc.stdout.readline())
            child = wintypes.HANDLE(api.OpenProcess(0x100000, False, pid))
            close_worker(job)
            try:
                proc.wait(timeout=3)
                self.assertTrue(child.value)
                self.assertEqual(api.WaitForSingleObject(child, 3000), 0)
            finally:
                api.CloseHandle(child)
