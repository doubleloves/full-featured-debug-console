SHELL := /bin/sh

.PHONY: help test test-firmware test-host sanitize spec check

help:
	@printf '%s\n' \
	  'UDB-1 repository checks:' \
	  '  make test-firmware  - firmware host tests (C core + Python unittest)' \
	  '  make test-host      - udbctl unit + firmware-interop tests' \
	  '  make spec           - validate the S0 spec (.easyeda/s0-UDB-1.json)' \
	  '  make test           - all of the above' \
	  '  make sanitize       - firmware host tests under ASan/UBSan (no Pico build)' \
	  '  make check          - test + git diff whitespace check' \
	  '  make firmware       - RP2040 build (requires PICO_SDK_PATH / PICO_TOOLCHAIN_PATH)'

test: test-firmware test-host spec

test-firmware:
	$(MAKE) -C firmware test

test-host:
	cd software/udbctl && python3 -m unittest discover -s tests

sanitize:
	$(MAKE) -C firmware sanitize

spec:
	easyeda spec validate .easyeda/s0-UDB-1.json

check: test
	git diff --check

firmware:
	$(MAKE) -C firmware firmware
