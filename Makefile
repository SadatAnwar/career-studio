# Shortcuts for the commands in README.md. Run `make` to list them.

HOST ?= 127.0.0.1
PORT ?= 8790
FILE ?= base/resume.md

.PHONY: help setup resume lint start

help:
	@echo "make setup    copy the samples into place (first time only)"
	@echo "make resume   build the PDF from $(FILE) (another file: FILE=path/to/resume.md)"
	@echo "make lint     check $(FILE) for filler phrases"
	@echo "make start    start the dashboard on http://$(HOST):$(PORT) (another port: PORT=8800)"

# Skipped once you have a resume, so samples you deleted don't come back.
setup:
	@if [ -e base/resume.md ]; then \
		echo "Already set up: base/resume.md exists. Nothing copied."; \
	else \
		cp -Rn examples/. . && echo "Samples copied. Next: make resume, then make start"; \
	fi

resume:
	./resume.py build "$(FILE)"

lint:
	./resume.py lint "$(FILE)"

start:
	tracker/server.py --host "$(HOST)" --port "$(PORT)"
