"""Where the server lives: the port, the folders it watches and the site it serves."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import os
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent.parent


PORT = 8000


URL = f"http://localhost:{PORT}/"


PIDFILE = (Path(os.environ["LOCALAPPDATA"]) / "Mantis" if os.environ.get("LOCALAPPDATA") else ROOT) / "serve.pid"


SITE = Path(os.environ["LOCALAPPDATA"]) / "Mantis" / "site" if os.environ.get("LOCALAPPDATA") else ROOT / "site"


WATCH = [ROOT / "mantis" / "knowledge", ROOT / "mantis" / "outputs", ROOT / "mantis" / "02_digests", ROOT / "tools"]


FILES = [ROOT / "docs" / "project" / "IMPROVEMENT_BACKLOG.md", ROOT / "docs" / "project" / "IMPROVEMENT_DONE.md"]


INBOX = ROOT / "mantis" / "00_inbox"


OUTPUTS = (ROOT / "mantis" / "outputs").resolve()


FOCUS = ROOT / "mantis" / "knowledge" / "focus.json"


LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]"}


def host_allowed(host, port):
    """Is this Host header one the site answers to? Only the local names, on the server's own port. This stops a web page
    that points its own domain at 127.0.0.1 (DNS rebinding) from reading the site; the Origin check on POST stays as it is.
    It does not log anyone in or separate local users: any program on this computer can still send a matching Host."""
    h = str(host or "").strip().lower()
    name, given = (h, "") if h.endswith("]") or ":" not in h else h.rsplit(":", 1)
    return name in LOCAL_HOSTS and (not given or given == str(port))


def checkout_problem(root=None):
    """Why this folder must not act on the shared state in %LOCALAPPDATA%\\Mantis (the site, its pidfile, backups, the vault), or "".
    That state is the same for every copy of the repo, so a git worktree (its .git is a file) or a partial copy (no mantis/knowledge)
    that started the site, stopped it or made the day's backup acted on the live one (M27, 2026-12-29)."""
    root = Path(root or ROOT)
    if (root / ".git").is_file():
        return f"{root} is a git worktree"
    if not (root / "mantis" / "knowledge").is_dir():
        return f"{root} has no mantis/knowledge (a partial copy)"
    return ""


def main_checkout(root=None):
    """True for the folder that owns the shared state: not a git worktree, and holding the knowledge base."""
    return not checkout_problem(root)
