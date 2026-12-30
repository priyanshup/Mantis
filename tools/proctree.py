"""Processes the site server starts or stops: who a pid really is, and running a command whose whole process tree dies with it.

created(pid)          the process's creation time (an integer), or None when no such process runs. A pid plus its creation time names one
                      process for good: Windows reuses pids quickly, so a pid alone, read from a file written days ago, may be another program.
same_process(pid, t)  True when pid runs and was created at t.
image(pid)            the program file's name in lower case ("pythonw.exe"), or "".
listener_pid(port)    the pid listening on 127.0.0.1:port, or None.
run(cmd, timeout, heartbeat=None, **popen)
                      like subprocess.run(capture_output=True), but on Windows the process runs in a Job Object that kills every process in
                      it when the job's handle closes: on a timeout, and when this process dies (taskkill /F on the site server). With
                      subprocess.run only the direct child was killed, so anything it started went on writing (H8, S3, 2026-12-29).
                      heartbeat() is called about every `beat` seconds while it runs.
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import os, subprocess, time, types

def _replaced_run():
    """True when a test has replaced subprocess.run. Decided at call time from the function itself, not from a copy taken at import:
    jobs imports this module lazily, so an import made while a test mock was active would take the mock for the real one."""
    f = subprocess.run
    return not (isinstance(f, types.FunctionType) and f.__module__ == "subprocess" and f.__name__ == "run")

if os.name == "nt":
    import ctypes
    from ctypes import wintypes
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    _k32.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(ctypes.c_ulonglong),) * 4
    _k32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    _k32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
    _k32.CreateJobObjectW.restype = wintypes.HANDLE
    _k32.CreateJobObjectW.argtypes = (wintypes.LPVOID, wintypes.LPCWSTR)
    _k32.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
    _k32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    _k32.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
    _ntdll = ctypes.WinDLL("ntdll")
    _ntdll.NtResumeProcess.argtypes = (wintypes.HANDLE,)
    QUERY = 0x1000           # PROCESS_QUERY_LIMITED_INFORMATION
    STILL_ACTIVE = 259
    CREATE_SUSPENDED = 0x4
    KILL_ON_JOB_CLOSE = 0x2000

    class _IoCounters(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in ("r", "w", "o", "rb", "wb", "ob")]

    class _Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t), ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wintypes.DWORD), ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class _Extended(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", _Basic), ("IoInfo", _IoCounters), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


def created(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return None
    if pid <= 0:
        return None
    if os.name == "nt":
        h = _k32.OpenProcess(QUERY, False, pid)
        if not h:
            return None
        try:
            code = wintypes.DWORD()
            if not _k32.GetExitCodeProcess(h, ctypes.byref(code)) or code.value != STILL_ACTIVE:
                return None
            c, e, k, u = (ctypes.c_ulonglong() for _ in range(4))
            if not _k32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(k), ctypes.byref(u)):
                return None
            return int(c.value)
        finally:
            _k32.CloseHandle(h)
    try:   # elsewhere: the start time in clock ticks from /proc (Linux), or "exists" as 0
        return int(open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[19])
    except (OSError, IndexError, ValueError):
        try:
            os.kill(pid, 0)
            return 0
        except OSError:
            return None


def same_process(pid, when):
    now = created(pid)
    return now is not None and when is not None and int(when) == now


def image(pid):
    if os.name != "nt":
        try:
            return os.path.basename(os.readlink(f"/proc/{int(pid)}/exe")).lower()
        except (OSError, ValueError):
            return ""
    h = _k32.OpenProcess(QUERY, False, int(pid))
    if not h:
        return ""
    try:
        buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        return os.path.basename(buf.value).lower() if _k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ""
    finally:
        _k32.CloseHandle(h)


def listener_pid(port):
    """Who listens on 127.0.0.1:port (netstat; Windows only), or None."""
    if os.name != "nt":
        return None
    try:
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, timeout=15,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[3].upper() == "LISTENING" and parts[1] in (f"127.0.0.1:{port}", f"0.0.0.0:{port}"):
            try:
                return int(parts[4])
            except ValueError:
                pass
    return None


def kill(pid):
    """Stop one process at once (taskkill /F on Windows)."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(int(pid)), "/F"], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        try:
            os.kill(int(pid), 15)
        except OSError:
            pass


class _Job:
    """A Windows Job Object that kills all its processes when closed. Held open by this process, so its death closes it too."""

    def __init__(self):
        self.h = _k32.CreateJobObjectW(None, None)
        if not self.h:
            raise OSError(ctypes.get_last_error(), "CreateJobObject failed")
        info = _Extended()
        info.BasicLimitInformation.LimitFlags = KILL_ON_JOB_CLOSE
        if not _k32.SetInformationJobObject(self.h, 9, ctypes.byref(info), ctypes.sizeof(info)):   # 9: extended limit information
            err = ctypes.get_last_error()
            _k32.CloseHandle(self.h)
            raise OSError(err, "SetInformationJobObject failed")

    def add(self, proc):
        if not _k32.AssignProcessToJobObject(self.h, int(proc._handle)):
            raise OSError(ctypes.get_last_error(), "AssignProcessToJobObject failed")

    def kill_all(self):
        _k32.TerminateJobObject(self.h, 1)

    def close(self):
        if self.h:
            _k32.CloseHandle(self.h)   # KILL_ON_JOB_CLOSE: anything still in the job dies now
            self.h = None


def run(cmd, timeout, heartbeat=None, beat=10, input=None, **popen):
    """subprocess.run(cmd, capture_output=True, timeout=timeout, **popen) with the whole tree in a Job Object (see the module notes).
    Raises subprocess.TimeoutExpired after killing every process of the tree."""
    if _replaced_run():   # a test replaced subprocess.run: honour it, never start a real program (an agent is a paid call)
        return subprocess.run(cmd, capture_output=True, timeout=timeout, input=input, **popen)
    popen.setdefault("stdout", subprocess.PIPE)
    popen.setdefault("stderr", subprocess.PIPE)
    if input is not None:
        popen["stdin"] = subprocess.PIPE
    job = None
    if os.name == "nt":
        job = _Job()
        popen["creationflags"] = popen.get("creationflags", 0) | CREATE_SUSPENDED   # nothing runs before it is in the job
    else:
        popen.setdefault("start_new_session", True)
    try:
        p = subprocess.Popen(cmd, **popen)
    except BaseException:
        if job:
            job.close()
        raise
    try:
        if job:
            try:
                job.add(p)
            finally:
                _ntdll.NtResumeProcess(int(p._handle))
        deadline, sent = time.time() + timeout, input
        while True:
            try:
                out, err = p.communicate(input=sent, timeout=max(0.1, min(beat, deadline - time.time())))
                break
            except subprocess.TimeoutExpired:
                sent = None   # communicate keeps what it read and what it sent; it must not be given the input again
                if time.time() >= deadline:
                    _kill_tree(p, job)
                    try:
                        p.communicate(timeout=5)
                    except (subprocess.TimeoutExpired, ValueError, OSError):
                        pass
                    raise subprocess.TimeoutExpired(cmd, timeout)
                if heartbeat:
                    try:
                        heartbeat()
                    except Exception:   # a heartbeat that fails must not stop the run; recovery then uses the last one written
                        pass
        return subprocess.CompletedProcess(cmd, p.returncode, out, err)
    except BaseException:
        if p.poll() is None:
            _kill_tree(p, job)
        raise
    finally:
        if job:
            job.close()


def _kill_tree(p, job):
    if job:
        job.kill_all()
    elif os.name != "nt":
        try:
            os.killpg(p.pid, 9)
        except OSError:
            p.kill()
    else:
        p.kill()
