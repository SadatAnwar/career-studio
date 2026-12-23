# Career Studio

Run your job search from plain files on your own computer: write resumes in Markdown, turn them into
PDFs, and track every application in a small web dashboard.

There's no account, no database and nothing to install beyond Python 3.9+ and Google Chrome (or
Chromium), which prints the PDF. Your data is Markdown files and one CSV.

![The dashboard](docs/dashboard.png)

## What it does

- **Resume to PDF:** one script turns Markdown into a clean A4 PDF ([sample](docs/sample-resume.pdf)).
  It counts the pages, warns past two, and flags filler phrases from a list you control.
- **Tailored copies:** each application gets its own folder with a copy of your resume, the job
  posting, your cover letter and your interview notes.
- **Dashboard:** add jobs, change their status, edit and rebuild the tailored resume in the browser,
  and keep dated notes.
- **Interview page:** a checklist of things to bring up, your prepared answers, and notes for each
  round. It works on a phone.

## Quick start

Run these from the project folder. First, copy the samples into place:

```bash
make setup
```

The tools read your data from `base/`, `applications/` and `applications.csv`. A fresh download doesn't
have them, because git ignores them to keep your job search private. This step copies the made-up samples
from `examples/` to those places, so you have something to try and a starting point to edit. It never
overwrites your files, and does nothing once you have a `base/resume.md`.

Build the sample resume. The PDF lands next to it, in `base/`:

```bash
make resume
```

Start the dashboard, then open http://127.0.0.1:8790. Press Ctrl+C to stop it:

```bash
make start
```

If that port is taken, pick another one with `make start PORT=8800`.

When you're ready, replace `base/resume.md` with your own resume and delete the sample jobs from the
dashboard. That only takes them off the list; delete the sample folder in `applications/` yourself.

### Without make

`make` only wraps these commands, so you can also run them directly:

```bash
cp -Rn examples/. .
./resume.py build
tracker/server.py
```

## Your data stays out of git

`base/`, `applications/` and `applications.csv` are in `.gitignore`, and so are PDFs, so you can fork
this repo and push changes without publishing your job search. It also means git keeps no history of
them: back them up yourself.

## Layout

```
base/resume.md                 your master resume (ignored by git)
base/<name>/resume.md          optional extra versions, e.g. base/manager/resume.md
applications/<slug>/           one folder per job (ignored by git)
    resume.md                  tailored copy, and the PDF built from it
    job.md                     the posting, what to emphasize, notes
    cover-letter.md            optional
    interview.md               written by the interview page
applications.csv               the tracker's data (ignored by git)
examples/                      made-up samples of all of the above
template/style.css             the look: fonts, spacing, colors
template/phrases-to-avoid.txt  phrases the build flags
resume.py                      the build script
Makefile                       shortcuts: setup, resume, lint, start
tracker/                       the dashboard
```

## Resumes

```bash
./resume.py build applications/2027-01-acme-engineer/resume.md
```

Start a tailored copy. This also adds the job to the tracker; use `--app <id>` to link it to a job
that's already there, and `--base <name>` to copy `base/<name>/resume.md`:

```bash
./resume.py new 2027-01-acme-engineer
```

Check for filler phrases only:

```bash
./resume.py lint
```

### Markdown conventions

```markdown
---
name: Alex Example
headline: Senior Backend Engineer | Payments
location: Springfield
phone: ...
email: ...
linkedin: linkedin.com/in/...      (github: and website: also work)
pdf_name: Alex_Example_Resume      (optional; default is <Name>_Resume)
---

## Section heading

### Company | Location

#### Role title | Mon YYYY -- Mon YYYY

Optional one-line scope for the role.

- A bullet. Long bullets can wrap onto
  indented continuation lines.

- Left text | Right-aligned date        (a bullet with " | " becomes a two-column row)

<!-- Comments never print. -->
```

Inline: `**bold**`, `*italic*`, `[text](url)`. `--` becomes an en dash.

## Dashboard

The dashboard reads and writes `applications.csv`. It's a plain CSV, so you can also edit it by hand
or in a spreadsheet, and columns you add are kept.

By default only your own computer can open it. To use it from your phone on the same network:

```bash
tracker/server.py --host 0.0.0.0
```

**There is no login.** With `--host 0.0.0.0`, anyone on that network can read and edit your tracker, so
use it only on a network you trust, and never expose it to the internet. The server answers to IP
addresses and this computer's own name; allow another name (a VPN name, for example) with
`--allow-host <name>`.
