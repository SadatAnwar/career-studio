#!/usr/bin/env python3
"""Build resume PDFs from Markdown.

Dependency-free: needs only Python 3.9+ and Google Chrome (used to print the PDF).

    ./resume.py build                        # builds base/resume.md
    ./resume.py build applications/x/resume.md
    ./resume.py new 2027-01-acme-engineer    # starts a tailored copy of base/resume.md
    ./resume.py new <slug> --base manager    # ...of base/manager/resume.md instead
    ./resume.py lint [file]                  # flags phrases to avoid

See README.md for the Markdown conventions.
"""
import argparse
import html
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BASE = ROOT / "base" / "resume.md"
# Other bases: base/<name>/resume.md, picked with `new --base <name>`.
STYLE = ROOT / "template" / "style.css"
AVOID = ROOT / "template" / "phrases-to-avoid.txt"
BUILD_DIR = ROOT / ".build"
MAX_PAGES = 2

CHROME = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "google-chrome",
    "chromium",
    "chromium-browser",
]


# ---------------------------------------------------------------- parsing

def split_front_matter(text):
    """Return (meta dict, body) from a document starting with a --- block."""
    meta = {}
    m = re.match(r"\A---\n(.*?)\n---\n", text, re.S)
    if not m:
        return meta, text
    for line in m.group(1).splitlines():
        if ":" in line and not line.lstrip().startswith("#"):
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip()
    return meta, text[m.end():]


def inline(text):
    """Escape HTML, then apply **bold**, *italic*, [links](url) and -- to en dash."""
    t = html.escape(text, quote=False)
    t = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", r'<a href="\2">\1</a>', t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", t)
    t = t.replace("--", "\u2013")
    t = re.sub(r"(?<=\w)'(?=\w)", "\u2019", t)  # I've -> I’ve
    t = re.sub(r"(\$?\d[\d.,]*\u2013\$?\d[\d.,]*[%KkMm]?)", r'<span class="nw">\1</span>', t)  # keep 2–4% together
    return t


def split_pipe(text):
    """'Left | Right' -> ('Left', 'Right'); no pipe -> (text, '')."""
    if " | " in text:
        left, right = text.rsplit(" | ", 1)
        return left.strip(), right.strip()
    return text.strip(), ""


def body_to_html(body):
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)  # comments never print
    out, para, items = [], [], []

    def flush():
        if para:
            out.append(f"<p>{inline(' '.join(para))}</p>")
            para.clear()
        if items:
            lis = "".join(f"<li>{inline(i)}</li>" for i in items)
            out.append(f"<ul>{lis}</ul>")
            items.clear()

    for raw in body.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            flush()
        elif line.startswith("#### "):
            flush()
            title, date = split_pipe(line[5:])
            out.append(f'<h4><span>{inline(title)}</span>'
                       f'<span class="date">{inline(date)}</span></h4>')
        elif line.startswith("### "):
            flush()
            org, loc = split_pipe(line[4:])
            loc_html = f' <span class="loc">{inline(loc)}</span>' if loc else ""
            out.append(f"<h3>{inline(org)}{loc_html}</h3>")
        elif line.startswith("## "):
            flush()
            out.append(f"<h2>{inline(line[3:])}</h2>")
        elif stripped.startswith("- ") and " | " in stripped and not line[0].isspace():
            flush()
            left, right = split_pipe(stripped[2:])
            out.append(f'<div class="row"><span>{inline(left)}</span>'
                       f'<span class="date">{inline(right)}</span></div>')
        elif stripped.startswith("- ") and not line[0].isspace():
            if para:
                flush()
            items.append(stripped[2:])
        elif items and line[0].isspace():
            items[-1] += " " + stripped  # continuation of a wrapped bullet
        else:
            if items:
                flush()
            para.append(stripped)
    flush()
    return "\n".join(out)


def header_html(meta):
    parts = []
    for key in ("location", "phone", "email", "linkedin", "github", "website"):
        value = meta.get(key)
        if not value:
            continue
        label = html.escape(value)
        if key == "email":
            parts.append(f'<a href="mailto:{label}">{label}</a>')
        elif key in ("linkedin", "github", "website"):
            url = value if value.startswith("http") else "https://" + value
            parts.append(f'<a href="{html.escape(url)}">{label}</a>')
        else:
            parts.append(label)
    headline = meta.get("headline", "")
    return (
        f'<header><h1>{inline(meta.get("name", ""))}</h1>'
        + (f'<p class="headline">'
           f'{inline(headline).replace(" | ", "<span class=sep>|</span>")}</p>'
           if headline else "")
        + f'<p class="contact">{" <span class=sep>·</span> ".join(parts)}</p></header>'
    )


def to_html(text):
    meta, body = split_front_matter(text)
    css = STYLE.read_text(encoding="utf-8")
    title = html.escape(f'{meta.get("name", "Resume")} \u2013 Resume')
    return meta, f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{title}</title>
<style>{css}</style></head>
<body>{header_html(meta)}
<main>{body_to_html(body)}</main></body></html>
"""


# ---------------------------------------------------------------- commands

def find_chrome():
    for c in CHROME:
        path = c if c.startswith("/") and Path(c).exists() else shutil.which(c)
        if path:
            return path
    sys.exit("error: Google Chrome not found (it prints the PDF).")


def count_pages(pdf):
    return len(re.findall(rb"/Type\s*/Page(?!s)", pdf.read_bytes()))


def need(path):
    """Stop with a hint when a resume is missing, e.g. in a fresh clone."""
    if not path.is_file():
        sys.exit(f"error: {path} not found. New here? Run: cp -Rn examples/. .")


def lint(path):
    """Print lines containing phrases from template/phrases-to-avoid.txt."""
    phrases = [p.strip() for p in AVOID.read_text(encoding="utf-8").splitlines()
               if p.strip() and not p.startswith("#")]
    text = re.sub(r"<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"),
                  path.read_text(encoding="utf-8"), flags=re.S)
    hits = 0
    for n, line in enumerate(text.splitlines(), 1):
        low = line.lower()
        for p in phrases:
            if p.lower() in low:
                print(f"  {path.relative_to(ROOT)}:{n}: \"{p}\"")
                hits += 1
    return hits


def build(path):
    path = path.resolve()
    need(path)
    meta, page = to_html(path.read_text(encoding="utf-8"))
    BUILD_DIR.mkdir(exist_ok=True)
    rel = path.relative_to(ROOT).with_suffix("")
    html_file = BUILD_DIR / ("__".join(rel.parts) + ".html")
    html_file.write_text(page, encoding="utf-8")

    default_name = re.sub(r"\W+", "_", meta.get("name", "Resume")).strip("_") + "_Resume"
    pdf = path.parent / (meta.get("pdf_name", default_name) + ".pdf")

    with tempfile.TemporaryDirectory() as profile:  # never touch the real Chrome profile
        result = subprocess.run(
            [find_chrome(), "--headless=new", "--disable-gpu", "--no-first-run",
             "--no-default-browser-check",
             "--user-agent=Career Studio",  # goes into the PDF's metadata instead of your OS and browser
             f"--user-data-dir={profile}",
             "--no-pdf-header-footer", f"--print-to-pdf={pdf}", html_file.as_uri()],
            capture_output=True, text=True, timeout=120)
    if result.returncode != 0 or not pdf.exists():
        sys.exit(f"error: Chrome failed\n{result.stderr}")

    pages = count_pages(pdf)
    print(f"built {pdf.relative_to(ROOT)} ({pages} page{'s' if pages != 1 else ''})")
    print(f"  html preview: {html_file.relative_to(ROOT)}")
    if pages > MAX_PAGES:
        print(f"  warning: over {MAX_PAGES} pages")
    if lint(path):
        print("  ^ phrases to avoid (see template/phrases-to-avoid.txt)")


def base_path(name=None):
    if not name:
        return BASE
    if not re.fullmatch(r"[a-z0-9-]+", name) or not (ROOT / "base" / name / "resume.md").is_file():
        others = sorted(p.parent.name for p in (ROOT / "base").glob("*/resume.md"))
        sys.exit(f"error: no base named {name!r} (have: {', '.join(others) or 'only base/resume.md'})")
    return ROOT / "base" / name / "resume.md"


def new(slug, app_id=None, base=None):
    src = base_path(base)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", slug):
        sys.exit("error: use a lowercase slug like 2027-01-acme-engineer")
    folder = ROOT / "applications" / slug
    if folder.exists():
        sys.exit(f"error: {folder.relative_to(ROOT)} already exists")
    need(src)
    folder.mkdir(parents=True)
    shutil.copy(src, folder / "resume.md")
    (folder / "job.md").write_text(
        f"# {slug}\n\n"
        "Status: drafting  <!-- drafting / sent YYYY-MM-DD / interviewing / closed -->\n"
        "Link:\n\n"
        "## Posting\n\n<!-- paste the full job description here -->\n\n"
        "## What to emphasize\n\n-\n\n"
        "## Notes\n\n",
        encoding="utf-8")
    print(f"created {folder.relative_to(ROOT)}/ (resume.md copied from {src.relative_to(ROOT)}, job.md)")

    # Link it in the job tracker (applications.csv): to an existing row, or as a new one.
    sys.path.insert(0, str(ROOT / "tracker"))
    import store
    if app_id:
        store.update(app_id, {"folder": slug, "status": "preparing"})
        print(f"linked to tracker row {app_id}")
    else:
        row = store.create({"folder": slug, "status": "preparing"})
        print(f"added tracker row {row['id']} (fill in company, role and link on the dashboard)")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="build a PDF (default: base/resume.md)")
    b.add_argument("file", nargs="?", type=Path, default=BASE)
    n = sub.add_parser("new", help="start a tailored copy in applications/<slug>/")
    n.add_argument("slug")
    n.add_argument("--app", help="tracker row id to link this folder to")
    n.add_argument("--base", help="copy base/<name>/resume.md instead of base/resume.md")
    l_ = sub.add_parser("lint", help="flag phrases to avoid")
    l_.add_argument("file", nargs="?", type=Path, default=BASE)
    args = ap.parse_args()

    if args.cmd == "build":
        build(args.file)
    elif args.cmd == "new":
        new(args.slug, args.app, args.base)
    elif args.cmd == "lint":
        need(args.file)
        if not lint(args.file.resolve()):
            print("no phrases to avoid found")


if __name__ == "__main__":
    main()
