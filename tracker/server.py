#!/usr/bin/env python3
"""Job application dashboard, backed by ../applications.csv. Dependency-free.

    tracker/server.py                                    # this computer only: http://127.0.0.1:8790
    tracker/server.py --host 0.0.0.0                     # also reachable from your network
    tracker/server.py --host 0.0.0.0 --allow-host NAME   # ...under an extra host name

There is no login. With --host 0.0.0.0, anyone who can reach this computer can read and edit
the tracker, so only do that on a network you trust. The Host check below still stops random
websites from reaching it through your browser (DNS rebinding), and the X-Tracker header
check stops them from posting to it.
"""
import ipaddress
import argparse
import json
import re
import socket
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import store  # noqa: E402

HERE = Path(__file__).resolve().parent
APPS_DIR = store.ROOT / "applications"
RESUME_PY = store.ROOT / "resume.py"
SLUG = r"[a-z0-9][a-z0-9-]*"
BUILD_LOCK = threading.Lock()


def run_resume(*args):
    """Run ./resume.py with fixed arguments (no shell). Returns (ok, output)."""
    with BUILD_LOCK:
        r = subprocess.run([sys.executable, str(RESUME_PY), *args], cwd=store.ROOT,
                           capture_output=True, text=True, timeout=180)
    return r.returncode == 0, (r.stdout + r.stderr).strip()


def slugify(*parts):
    text = "-".join(p for p in parts if p).lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text[:60].rstrip("-") or "job"


def tailor(app_id):
    """Create applications/<slug>/ from the base resume and link it to the row."""
    _, rows = store.read()
    row = next((r for r in rows if r["id"] == str(app_id)), None)
    if row is None:
        raise KeyError(app_id)
    if row["folder"] and (APPS_DIR / row["folder"]).is_dir():
        return {"slug": row["folder"], "output": "folder already exists"}
    base = slugify((row["seen"] or store.today())[:7], row["company"], row["role"])
    slug, n = base, 2
    while (APPS_DIR / slug).exists():
        slug, n = f"{base}-{n}", n + 1
    ok, out = run_resume("new", slug, "--app", str(app_id))
    if not ok:
        raise ValueError(out)
    return {"slug": slug, "output": out}


def resume_file(slug):
    path = APPS_DIR / slug / "resume.md"
    if not path.is_file():
        raise KeyError(slug)
    return path


NOTE_FILES = ("job.md", "cover-letter.md", "interview.md")  # the only folder files the detail page reads or writes


def find_row(app_id):
    _, rows = store.read()
    row = next((r for r in rows if r["id"] == str(app_id)), None)
    if row is None:
        raise KeyError(app_id)
    return row


def detail(app_id):
    row = find_row(app_id)
    folder = APPS_DIR / row["folder"] if row["folder"] else None
    has_folder = bool(folder and folder.is_dir())
    files = {}
    for name in NOTE_FILES:
        f = folder / name if has_folder else None
        files[name] = f.read_text(encoding="utf-8") if f and f.is_file() else None
    pdf = folders().get(row["folder"], "") if has_folder else ""
    return {"row": row, "has_folder": has_folder, "files": files, "pdf": pdf,
            "statuses": store.STATUSES, "channels": store.CHANNELS}


def add_note(app_id, text):
    """Append a dated note: to job.md's "## Notes" section if the job has a folder, else to the CSV."""
    text = (text or "").strip().replace("\r\n", "\n")
    if not text:
        raise ValueError("empty note")
    row = find_row(app_id)
    job = APPS_DIR / row["folder"] / "job.md" if row["folder"] else None
    if job and job.is_file():
        body = job.read_text(encoding="utf-8").rstrip("\n")
        lines = text.split("\n")
        entry = f"- **{store.today()}:** {lines[0]}" + "".join(f"\n  {l}" for l in lines[1:])
        # Dated notes live in a "### Log" list at the top of "## Notes", newest first.
        m = re.search(r"^## Notes[ \t]*$", body, re.M)
        if not m:
            body += "\n\n## Notes\n"
            m = re.search(r"^## Notes[ \t]*$", body, re.M)
        nxt = re.search(r"^## ", body[m.end():], re.M)
        sec_end = m.end() + nxt.start() if nxt else len(body)
        log = re.search(r"^### Log[ \t]*$", body[m.end():sec_end], re.M)
        if log:
            at = m.end() + log.end()
            rest = body[at:].lstrip("\n")
            gap = "\n" if rest.startswith("- **") else "\n\n"  # stay in the same list as older entries
            body = body[:at] + "\n\n" + entry + gap + rest
        else:
            at = m.end()
            rest = body[at:].lstrip("\n")
            body = body[:at] + "\n\n### Log\n\n" + entry + ("\n\n" + rest if rest else "")
        job.write_text(body.rstrip("\n") + "\n", encoding="utf-8")
        store.update(app_id, {})  # bump "updated"
    else:
        old = row["notes"].strip()
        store.update(app_id, {"notes": (old + "\n" if old else "") + f"{store.today()}: {text}"})
    return detail(app_id)


# Host names the server answers to, besides IP addresses. Add more with --allow-host.
_NAME = socket.gethostname().lower().split(".")[0]
ALLOWED_HOSTS = {"localhost", _NAME, f"{_NAME}.local"}


def folders():
    """Application folders and their built PDF, for linking rows to resumes."""
    out = {}
    if APPS_DIR.is_dir():
        for d in sorted(APPS_DIR.iterdir()):
            if d.is_dir() and re.fullmatch(r"[a-z0-9][a-z0-9-]*", d.name):
                pdfs = sorted(p.name for p in d.glob("*.pdf"))
                out[d.name] = pdfs[0] if pdfs else ""
    return out


class Handler(BaseHTTPRequestHandler):
    server_version = "JobTracker/1"

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.log_date_time_string(), fmt % args))

    # ---- helpers
    def _host_ok(self):
        raw = (self.headers.get("Host") or "").strip()
        host = raw[1:].split("]")[0] if raw.startswith("[") else raw.rsplit(":", 1)[0]
        host = host.lower().rstrip(".")
        if host in ALLOWED_HOSTS:
            return True
        try:  # any IP address is fine; rebinding attacks need a domain name
            ipaddress.ip_address(host)
            return True
        except ValueError:
            return False

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def _json_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > 300_000:
            raise ValueError("request too large")
        return json.loads(self.rfile.read(length) or b"{}")

    def _write_ok(self):
        # A custom header forces a CORS preflight, which this server never answers,
        # so other websites open in the same browser can't post to it.
        return self._host_ok() and self.headers.get("X-Tracker") == "1"

    def _app_id(self):
        m = re.fullmatch(r"/api/apps/(\d+)", urlparse(self.path).path)
        return m.group(1) if m else None

    # ---- routes
    def do_GET(self):
        if not self._host_ok():
            return self._send(403, {"error": "forbidden host"})
        path = urlparse(self.path).path
        if path == "/":
            return self._send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
        if re.fullmatch(r"/job/\d+/?", path):
            return self._send(200, (HERE / "job.html").read_bytes(), "text/html; charset=utf-8")
        if re.fullmatch(r"/job/\d+/interview/?", path):
            return self._send(200, (HERE / "interview.html").read_bytes(), "text/html; charset=utf-8")
        if path == "/static/common.js":
            return self._send(200, (HERE / "common.js").read_bytes(), "text/javascript; charset=utf-8")
        if path == "/api/apps":
            _, rows = store.read()
            return self._send(200, {"rows": rows, "statuses": store.STATUSES,
                                    "channels": store.CHANNELS, "folders": folders()})
        m = re.fullmatch(r"/api/apps/(\d+)/detail", path)
        if m:
            try:
                return self._send(200, detail(m.group(1)))
            except KeyError:
                return self._send(404, {"error": "no such application"})
        m = re.fullmatch(rf"/api/resume/({SLUG})", path)
        if m:
            try:
                text = resume_file(m.group(1)).read_text(encoding="utf-8")
            except KeyError:
                return self._send(404, {"error": "no resume.md in that folder"})
            return self._send(200, {"text": text, "pdf": folders().get(m.group(1), "")})
        m = re.fullmatch(r"/files/([a-z0-9][a-z0-9-]*)/([A-Za-z0-9_.-]+\.pdf)", path)
        if m:
            pdf = APPS_DIR / m.group(1) / m.group(2)
            if pdf.is_file():
                return self._send(200, pdf.read_bytes(), "application/pdf")
        return self._send(404, {"error": "not found"})

    def _mutate(self, fn):
        if not self._write_ok():
            return self._send(403, {"error": "forbidden"})
        try:
            return self._send(200, fn())
        except KeyError:
            return self._send(404, {"error": "no such application"})
        except (ValueError, json.JSONDecodeError) as e:
            return self._send(400, {"error": str(e)})

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/apps":
            return self._mutate(lambda: store.create(self._json_body()))
        m = re.fullmatch(r"/api/apps/(\d+)/tailor", path)
        if m:
            return self._mutate(lambda: tailor(m.group(1)))
        m = re.fullmatch(r"/api/apps/(\d+)/note", path)
        if m:
            return self._mutate(lambda: add_note(m.group(1), self._json_body().get("text")))
        m = re.fullmatch(rf"/api/resume/({SLUG})/build", path)
        if m:
            def build():
                ok, out = run_resume("build", str(resume_file(m.group(1))))
                return {"ok": ok, "output": out, "pdf": folders().get(m.group(1), "")}
            return self._mutate(build)
        return self._send(404, {"error": "not found"})

    def do_PUT(self):
        m = re.fullmatch(rf"/api/files/({SLUG})/(job\.md|cover-letter\.md|interview\.md)", urlparse(self.path).path)
        if m:
            def save_file():
                text = self._json_body().get("text")
                if not isinstance(text, str):
                    raise ValueError("text missing")
                folder = APPS_DIR / m.group(1)
                if not folder.is_dir():
                    raise KeyError(m.group(1))
                (folder / m.group(2)).write_text(text.replace("\r\n", "\n"), encoding="utf-8")
                return {"ok": True}
            return self._mutate(save_file)
        m = re.fullmatch(rf"/api/resume/({SLUG})", urlparse(self.path).path)
        if m:
            def save():
                text = self._json_body().get("text")
                if not isinstance(text, str) or not text.strip():
                    raise ValueError("empty resume")
                resume_file(m.group(1)).write_text(text.replace("\r\n", "\n"), encoding="utf-8")
                return {"ok": True}
            return self._mutate(save)
        app_id = self._app_id()
        if not app_id:
            return self._send(404, {"error": "not found"})
        return self._mutate(lambda: store.update(app_id, self._json_body()))

    def do_DELETE(self):
        app_id = self._app_id()
        if not app_id:
            return self._send(404, {"error": "not found"})
        return self._mutate(lambda: (store.delete(app_id), {"ok": True})[1])


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--allow-host", action="append", default=[], metavar="NAME",
                    help="extra host name to answer to, e.g. a VPN name (repeatable)")
    args = ap.parse_args()
    ALLOWED_HOSTS.update(h.lower() for h in args.allow_host)
    print(f"job tracker on http://{args.host}:{args.port}  (data: {store.CSV_PATH})", flush=True)
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
