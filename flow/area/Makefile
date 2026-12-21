# Area-budget study. Needs python3; measuring needs klt, yosys, sv2v and an
# IHP-Open-PDK install (see README.md).
PYTHON ?= python3

.PHONY: test fetch measure record verify check clean

test:
	$(PYTHON) -m unittest discover -s tests -t .

fetch:
	$(PYTHON) -m harness fetch

measure:
	$(PYTHON) -m harness measure

record:
	$(PYTHON) -m harness record

verify:
	$(PYTHON) -m harness verify

check:
	$(PYTHON) -m harness check

clean:
	rm -rf build
