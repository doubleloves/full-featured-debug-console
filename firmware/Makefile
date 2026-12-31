# UDB-1 firmware - host build/tests and Pico SDK build.
#
#   make -C firmware host        # build the host JSONL harness (build-host/udb_host)
#   make -C firmware driver-build # build the C driver unit tests (build-host/udb_driver_tests)
#   make -C firmware driver-test # build + run the C driver/board unit tests (udb_i2c, INA226, INA228, MCP23017, board)
#   make -C firmware ui-build    # build the C UI model/text/app tests (build-host/udb_ui_tests)
#   make -C firmware ui-test     # build + run the C UI tests
#   make -C firmware test        # build harness + driver/UI tests, run C tests and Python unittest suite
#   make -C firmware sanitize    # same host tests under ASan/UBSan in build-host-sanitize/
#   make -C firmware firmware    # cross-compile firmware.elf/.uf2 (needs Pico SDK)
#   make -C firmware clean       # remove build artifacts
#
# PICO_SDK_PATH defaults to $(HOME)/pico-sdk and PICO_BOARD to pico; override
# either via the environment or on the make command line.

CC ?= cc
CFLAGS ?= -std=c11 -O2 -g -Wall -Wextra -Werror -pedantic

HOST_CFLAGS := $(CFLAGS) -Isrc -Ihost
HOST_SOURCES := src/udb_core.c src/udb_json.c host/main.c host/hal_mock.c
HOST_HEADERS := src/udb_core.h src/udb_hal.h src/udb_json.h host/hal_mock.h
BUILD_HOST := build-host

# C driver unit tests: real drivers + deterministic fake I2C bus.
DRIVER_TEST_CFLAGS := $(CFLAGS) -Isrc -Itests
DRIVER_TEST_SOURCES := tests/driver_tests.c tests/fake_i2c.c \
	src/udb_i2c.c src/udb_ina226.c src/udb_ina228.c src/udb_mcp23017.c \
	src/udb_board.c
DRIVER_TEST_HEADERS := src/udb_i2c.h src/udb_ina226.h src/udb_ina228.h \
	src/udb_mcp23017.h src/udb_board.h src/udb_hal.h tests/fake_i2c.h

# C UI model/font/app tests: formatting, text rendering and the key/confirmation
# flow driven through ui_app.c with the mock HAL and a fake display transport.
UI_TEST_CFLAGS := $(CFLAGS) -Isrc -Ihost -Itests
UI_TEST_SOURCES := tests/ui_tests.c src/ui.c src/ui_app.c src/udb_core.c \
	src/udb_json.c host/hal_mock.c
UI_TEST_HEADERS := src/ui.h src/ui_font.h src/ui_app.h src/udb_core.h \
	src/udb_hal.h src/udb_json.h host/hal_mock.h

PICO_SDK_PATH ?= $(HOME)/pico-sdk
PICO_BOARD ?= pico
# Optional: PICO_TOOLCHAIN_PATH=/path/to/arm-gnu-toolchain (must contain
# bin/arm-none-eabi-gcc with newlib, e.g. the official Arm GNU Toolchain).
PICO_TOOLCHAIN_PATH ?=
BUILD_FW := build
SAN_BUILD := build-host-sanitize
SAN_ENV := ASAN_OPTIONS=detect_leaks=0:abort_on_error=1 UBSAN_OPTIONS=print_stacktrace=1:halt_on_error=1

.PHONY: all host driver-build driver-test ui-build ui-test test sanitize firmware clean

all: host driver-build ui-build

host: $(BUILD_HOST)/udb_host

$(BUILD_HOST)/udb_host: $(HOST_SOURCES) $(HOST_HEADERS) | $(BUILD_HOST)
	$(CC) $(HOST_CFLAGS) -o $@ $(HOST_SOURCES)

driver-build: $(BUILD_HOST)/udb_driver_tests

$(BUILD_HOST)/udb_driver_tests: $(DRIVER_TEST_SOURCES) $(DRIVER_TEST_HEADERS) | $(BUILD_HOST)
	$(CC) $(DRIVER_TEST_CFLAGS) -o $@ $(DRIVER_TEST_SOURCES)

driver-test: $(BUILD_HOST)/udb_driver_tests
	./$(BUILD_HOST)/udb_driver_tests

ui-build: $(BUILD_HOST)/udb_ui_tests

$(BUILD_HOST)/udb_ui_tests: $(UI_TEST_SOURCES) $(UI_TEST_HEADERS) | $(BUILD_HOST)
	$(CC) $(UI_TEST_CFLAGS) -o $@ $(UI_TEST_SOURCES)

ui-test: $(BUILD_HOST)/udb_ui_tests
	./$(BUILD_HOST)/udb_ui_tests

$(BUILD_HOST):
	mkdir -p $@

# C driver tests run first (standalone TAP output), then the Python unittest
# suite runs the JSONL protocol tests plus each C driver case via
# tests/test_drivers.py.
test: host driver-test ui-test
	python3 -m unittest discover -s tests -v

# Rebuild the host binaries with ASan/UBSan in a separate directory and run the
# same 188-test suite. detect_leaks=0 is required on macOS (unsupported there);
# the timeouts are generous because sanitizer builds are slower.
sanitize:
	$(MAKE) host driver-build ui-build BUILD_HOST=$(SAN_BUILD) \
		CFLAGS="$(CFLAGS) -fsanitize=address,undefined -fno-omit-frame-pointer"
	$(SAN_ENV) UDB_HOST_BIN="$(CURDIR)/$(SAN_BUILD)/udb_host" \
		UDB_DRIVER_TEST_BIN="$(CURDIR)/$(SAN_BUILD)/udb_driver_tests" \
		UDB_UI_TEST_BIN="$(CURDIR)/$(SAN_BUILD)/udb_ui_tests" \
		python3 -m unittest discover -s tests

firmware:
	cmake -S . -B $(BUILD_FW) -G Ninja \
		-DPICO_SDK_PATH="$(PICO_SDK_PATH)" -DPICO_BOARD="$(PICO_BOARD)" \
		$(if $(PICO_TOOLCHAIN_PATH),-DPICO_TOOLCHAIN_PATH="$(PICO_TOOLCHAIN_PATH)",)
	cmake --build $(BUILD_FW)

clean:
	rm -rf $(BUILD_FW) $(BUILD_HOST) $(SAN_BUILD) tests/__pycache__
