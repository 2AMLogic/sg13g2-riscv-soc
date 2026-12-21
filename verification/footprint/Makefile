# Firmware footprint harness. Needs python3; building needs a RISC-V GCC on
# PATH (RISCV_PREFIX selects the tool prefix). See README.md.
PYTHON ?= python3

.PHONY: test measure record verify clean

test:
	$(PYTHON) -m unittest discover -s tests -t .

measure:
	$(PYTHON) -m harness measure

record:
	$(PYTHON) -m harness record

verify:
	$(PYTHON) -m harness verify

clean:
	rm -rf build
