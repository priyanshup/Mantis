"""Record the running site and stop it: only the process that recorded itself, and only from the folder that started it."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json
import os
import socket
import time
from pathlib import Path
import proctree
from webserver.config import PIDFILE, PORT, ROOT


def record(pid=None, root=None):
    """Write the pidfile: the pid, its creation time (a pid alone may belong to another program by the time it is read) and the
    folder the server serves (M20, M27)."""
    pid = int(pid or os.getpid())
    PIDFILE.parent.mkdir(parents=True, exist_ok=True)
    PIDFILE.write_text(json.dumps({"pid": pid, "created": proctree.created(pid), "root": str(Path(root or ROOT).resolve())}), encoding="utf-8")


def recorded():
    """The pidfile as {"pid", "created", "root"}; a file from before 2026-12-29 holds only the pid. None when there is none."""
    try:
        text = PIDFILE.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    try:
        rec = json.loads(text)
    except ValueError:
        return None
    if isinstance(rec, int):
        return {"pid": rec, "created": None, "root": None}
    return rec if isinstance(rec, dict) and isinstance(rec.get("pid"), int) else None


def clear_if_mine():
    """At a clean exit: remove the pidfile if it still names this process."""
    rec = recorded()
    if rec and rec["pid"] == os.getpid():
        PIDFILE.unlink(missing_ok=True)


def _same_folder(a, b):
    return os.path.normcase(str(Path(a).resolve())) == os.path.normcase(str(Path(b).resolve()))


def stop(force=False):
    """Stop the site this folder started. Returns (stopped, message).
    Refuses (kills nothing) when the recorded pid is now another process, and when the site was started from another folder unless
    force is given: `serve.py --stop` in a worktree stopped the live site (M27), and a stale pid was once killed blindly (M20)."""
    rec = recorded()
    if not rec:
        return False, "No running Mantis site was recorded."
    pid = rec["pid"]
    if rec.get("root") and not force and not _same_folder(rec["root"], ROOT):
        return False, (f"The running site was started from {rec['root']}, not from {ROOT}. Stop it there, or add --force.")
    if rec.get("created") is not None:
        ours = proctree.same_process(pid, rec["created"])
    else:   # an old pidfile with no creation time: only a Python process that listens on the site's port is taken for the site
        ours = proctree.image(pid) in ("python.exe", "pythonw.exe", "python", "python3") and proctree.listener_pid(PORT) == pid
    if not ours:
        PIDFILE.unlink(missing_ok=True)
        return False, f"The recorded process {pid} is not a running Mantis site (it ended; its number may now be another program's). Nothing was stopped."
    proctree.kill(pid)
    PIDFILE.unlink(missing_ok=True)
    for _ in range(20):   # wait until the port is free
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", PORT)) != 0:
                break
        time.sleep(0.25)
    return True, "Mantis site stopped."
