import noconsole; noconsole.install()   # no console windows from background work (tools/noconsole.py)
import atexit, os, shutil, tempfile
# Writes made by tests never reach the real knowledge history (tools/knowledge/knowledge_log.py reads this at import).
if not os.environ.get("MANTIS_KNOWLEDGE_LOG"):
    _khdir = tempfile.mkdtemp(prefix="mantis-khlog-")
    atexit.register(shutil.rmtree, _khdir, True)
    os.environ["MANTIS_KNOWLEDGE_LOG"] = os.path.join(_khdir, "knowledge-history.jsonl")
