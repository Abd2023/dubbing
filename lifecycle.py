"""Tie Windows descendants to the worker and handle local studio shutdown."""
import ctypes
import os
import threading
import time
from ctypes import wintypes
from urllib.error import URLError
from urllib.request import Request, urlopen

URL = "http://127.0.0.1:8765/"


def contain_worker(process):
    """Return a non-inheritable Windows job handle. Closing it kills the worker tree."""
    if os.name != "nt":
        return None
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    handle = kernel.CreateJobObjectW(None, None)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    job = wintypes.HANDLE(handle)
    # JOBOBJECT_EXTENDED_LIMIT_INFORMATION on 64-bit Windows. LimitFlags
    # follows PerProcessUserTimeLimit and PerJobUserTimeLimit.
    info = ctypes.create_string_buffer(144)
    ctypes.c_uint32.from_buffer(info, 16).value = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not (kernel.SetInformationJobObject(job, 9, info, ctypes.sizeof(info))
            and kernel.AssignProcessToJobObject(job, wintypes.HANDLE(int(process._handle)))):
        error = ctypes.get_last_error()
        kernel.CloseHandle(job)
        if process.poll() is None:
            process.kill()
            raise ctypes.WinError(error)
        return None
    return job


def close_worker(job):
    if job is not None:
        ctypes.WinDLL("kernel32").CloseHandle(job)


class StudioSessions:
    def __init__(self):
        self.tabs = {}
        self.lock = threading.Lock()
        self.empty_since = None

    def notify(self, tab, leaving=False):
        with self.lock:
            if leaving:
                self.tabs.pop(tab, None)
                if not self.tabs:
                    self.empty_since = time.monotonic()
            else:
                self.tabs[tab] = time.monotonic()
                self.empty_since = None

    def expired(self):
        with self.lock:
            now = time.monotonic()
            if self.tabs and all(now - last > 180 for last in self.tabs.values()):
                return True
            return self.empty_since is not None and now - self.empty_since >= 5


if __name__ == "__main__":
    import json
    try:
        with urlopen(URL + "api/health", timeout=3) as response:
            if json.load(response).get("studio") != "Turkish Dub Studio":
                raise SystemExit("A different server is using port 8765.")
        request = Request(URL + "api/shutdown", data=b"", headers={"X-Studio-Action": "stop"})
        with urlopen(request, timeout=5) as response:
            print("Stopping Turkish Dub Studio...")
    except URLError:
        print("Studio is not reachable on port 8765.")
    for _ in range(40):
        time.sleep(0.25)
        try:
            urlopen(URL + "api/health", timeout=1).close()
        except URLError:
            print("Studio is offline.")
            break
    else:
        raise SystemExit("Port 8765 is still open. Close the Studio terminal.")
