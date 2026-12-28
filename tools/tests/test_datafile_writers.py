"""datafile.write with two writers at once: each uses its own temporary file, so the result is always one writer's data whole, and no temporary file is left."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json, tempfile, threading, unittest
from pathlib import Path

from daily import datafile


class TwoWriters(unittest.TestCase):
    def test_the_file_is_always_one_writers_data_whole(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s.json"
            errors = []

            def run(tag):
                for i in range(40):
                    try:
                        datafile.write(p, {"who": tag, "pad": tag * 2000, "i": i})
                    except PermissionError:   # Windows may still refuse a replace past the retries; the file then keeps its old data
                        pass
                    except Exception as e:
                        errors.append(e)

            ts = [threading.Thread(target=run, args=(t,)) for t in ("a", "b")]
            [t.start() for t in ts]
            [t.join() for t in ts]
            self.assertEqual(errors, [])
            data = json.loads(p.read_text(encoding="utf-8"))
            self.assertEqual(data["pad"], data["who"] * 2000)
            self.assertEqual([x.name for x in Path(d).glob("*.tmp")], [])


if __name__ == "__main__":
    unittest.main()
