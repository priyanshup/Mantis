"""The request handler: the static files, the GET routes, and POST through webserver/routes.py (one plain function per route)."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
from daily import extra
import growth
import http.server
import jobs
import json
import pull
from daily import tasks_store
from webserver import routes
from webserver.cardlinks import card_redirect
from webserver.config import PORT, host_allowed
from webserver.inbox import pending_answers, pending_edits


HISTORY_MAX = 200


def knowledge_history(path):
    """GET /api/knowledge-history?limit=N (1 to HISTORY_MAX, default 50): knowledge_log.read, which never raises and holds no file contents."""
    from knowledge import knowledge_log
    from urllib.parse import parse_qs, urlsplit
    try:
        n = int((parse_qs(urlsplit(path).query).get("limit") or ["50"])[0])
    except ValueError:
        n = 50
    return knowledge_log.read(max(1, min(HISTORY_MAX, n)))


def duplicates(path):
    """GET /api/dupcheck?kind=task|followup|card&q=TEXT[&group=&contact=&due=&person=&tags=a,b]: possible duplicates before creating
    (tools/dupcheck.py). Read only. A check that cannot run answers checked: false with the reason, never an empty list."""
    import dupcheck
    from urllib.parse import parse_qs, urlsplit
    q = {k: v[0][:300] for k, v in parse_qs(urlsplit(path).query).items()}
    kind, text = q.get("kind", "task"), q.get("q", "").strip()
    try:
        if not text:
            return dupcheck.unchecked(kind, "there is nothing to compare yet")
        if kind == "task":
            return dupcheck.tasks(text, q.get("group", ""), q.get("contact", ""), q.get("due", ""))
        if kind == "followup":
            return dupcheck.followups(q.get("person", ""), text)
        if kind == "card":
            return dupcheck.cards(text, [t for t in q.get("tags", "").split(",") if t])
        return dupcheck.unchecked(kind, f"no duplicate check for {kind!r} here")
    except Exception as e:   # the check is advice: a failure is said, never shown as "no duplicates"
        return dupcheck.unchecked(kind, str(e)[:200])


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def end_headers(self):
        # Pages, data and the API are never stored. The fixed assets (styles, scripts, fonts, images) may be kept but must be revalidated every time: the server answers 304
        # from the file's modification time, so a rebuilt asset is fetched again at once and an unchanged one costs a tiny reply.
        path = self.path.split("?")[0]
        asset = path.startswith("/assets/") and path != "/assets/app/static.json"
        self.send_header("Cache-Control", "no-cache" if asset else "no-store")
        super().end_headers()

    def reply(self, code, obj):
        data = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def host_refused(self):
        """A request whose Host is not this computer's own name is refused before anything is read or sent (DNS-rebinding guard)."""
        if host_allowed(self.headers.get("Host", ""), self.server.server_address[1]):
            return False
        self.drain()
        self.reply(403, {"error": "unexpected Host header"})
        return True

    def do_HEAD(self):
        if not self.host_refused():
            super().do_HEAD()

    def do_GET(self):
        if self.host_refused():
            return
        fixed =card_redirect(self.path, self.directory)   # a card link in the wrong folder goes to the right one
        if fixed:
            self.send_response(302)
            self.send_header("Location", fixed)
            self.send_header("Content-Length", "0")
            return self.end_headers()
        if self.path.split("?")[0] == "/api/answers/pending":
            return self.reply(200, {"pending": pending_answers()})
        if self.path.split("?")[0] == "/api/tasks/archive":   # done tasks from earlier days, kept 7 days (read only)
            try:
                return self.reply(200, {"archived": [{k: t.get(k, "") for k in ("id", "title", "done_at", "archived", "group")} for t in tasks_store.archived()]})
            except OSError as e:
                return self.reply(503, {"error": str(e)})
        if self.path.split("?")[0] == "/api/tasks":
            try:
                st = tasks_store.load()
                return self.reply(200, {"today": tasks_store.today(), "rev": st["rev"], "tasks": st["tasks"], "groups": st.get("groups", []),
                                        "dismissed": st.get("dismissed", []), "suggestions": tasks_store.suggestions(st["tasks"])})
            except OSError as e:
                return self.reply(503, {"error": str(e)})
        if self.path.split("?")[0] == "/api/edits/pending":
            return self.reply(200, {"pending": pending_edits()})
        if self.path.split("?")[0] == "/api/jobs":
            return self.reply(200, jobs.status())
        if self.path.split("?")[0] == "/api/extra":
            try:
                return self.reply(200, extra.payload())
            except Exception as e:
                return self.reply(500, {"error": str(e)})
        if self.path.split("?")[0] == "/api/filters":   # what Mantis pulls (MANTIS-IMP-094); edited on the Sources page
            try:
                return self.reply(200, {"filters": pull.list_filters()})
            except (OSError, ValueError) as e:
                return self.reply(500, {"error": str(e)})
        if self.path.split("?")[0] == "/api/unmapped":   # tickets no card owns, for the owner to map or skip
            try:
                return self.reply(200, {"items": pull.unmapped(hints=True), "cards": [{"slug": k, "title": v["title"]} for k, v in pull.cards().items()]})
            except (OSError, ValueError) as e:
                return self.reply(500, {"error": str(e)})
        if self.path.split("?")[0] == "/api/growth":   # the Growth tab (tools/growth.py)
            try:
                return self.reply(200, growth.payload())
            except (OSError, ValueError) as e:
                return self.reply(500, {"error": str(e)})
        if self.path.split("?")[0] == "/api/pull-preview":   # the saved proposal without its bytes, and each card's state (read only)
            try:
                from pullkit import appview
                return self.reply(200, appview.view())
            except (OSError, ValueError, KeyError) as e:
                return self.reply(500, {"error": str(e)})
        if self.path.split("?")[0] == "/api/pull-status":   # one status for Today and Sources (read only)
            try:
                return self.reply(200, pull.pull_status())
            except (OSError, ValueError, KeyError) as e:
                return self.reply(500, {"error": str(e)})
        if self.path.split("?")[0] == "/api/knowledge-history":   # Sources > History: the newest logged knowledge changes, paths and short lines only (read only)
            return self.reply(200, knowledge_history(self.path))
        if self.path.split("?")[0] == "/api/dupcheck":   # possible duplicates before a task, follow-up or card is created (read only)
            return self.reply(200, duplicates(self.path))
        if self.path.split("?")[0] == "/api/pull-brief":
            return self.reply(200, {**pull.load_brief(), "pending": pull.pending_counts()})
        if self.path.startswith("/api/brief?id="):
            try:
                return self.reply(200, extra.brief(self.path.split("=", 1)[1]))
            except (ValueError, OSError) as e:
                return self.reply(404, {"error": str(e)})
        return super().do_GET()

    def drain(self, cap=65536):
        """Read and drop a small request body before refusing, so the client that is still sending it gets the answer instead of a reset connection."""
        try:
            self.rfile.read(min(int(self.headers.get("Content-Length", "0")), cap))
        except (ValueError, OSError):
            pass

    def do_POST(self):
        # Only the site itself may post (blocks other web pages from writing to the inbox).
        if self.host_refused():
            return
        origin = self.headers.get("Origin", "")
        if self.path not in routes.ROUTES or origin not in (f"http://localhost:{PORT}", f"http://127.0.0.1:{PORT}"):
            self.drain()
            return self.reply(403, {"error": "not allowed"})
        route = routes.ROUTES[self.path]
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self.reply(400, {"error": "bad Content-Length"})
        if route.too_large and size > route.too_large[0]:
            return self.reply(route.too_large[1], {"error": route.too_large[2]})
        raw = self.rfile.read(size if route.too_large else min(size, route.limit))
        try:
            status, answer = routes.post(self.path, raw)
        except Exception as e:   # a route's listed errors are answered by routes.post; anything else is a bug, and the site is told so instead of the connection dropping
            return self.reply(500, {"error": str(e)[:300]})
        return self.reply(status, answer)
