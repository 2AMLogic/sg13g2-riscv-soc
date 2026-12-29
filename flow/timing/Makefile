# Pre-route timing study. Needs python3; measuring needs klt, openroad, yosys, sv2v and an
# IHP-Open-PDK install (see README.md).
PYTHON ?= python3

# `record` replaces an earlier record only when told: make record SUPERSEDES=<id> REASON='<why>'
export SUPERSEDES REASON

.PHONY: test measure record check

test:
	$(PYTHON) -m unittest test_timing

measure:
	$(PYTHON) timing.py measure

record:
	$(PYTHON) timing.py record $(if $(SUPERSEDES)$(REASON),--supersedes "$$SUPERSEDES" --reason "$$REASON")

check:
	$(PYTHON) timing.py check
