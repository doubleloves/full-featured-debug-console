# UDB-1 firmware - host build/tests and Pico SDK build.
#
#   make -C firmware host       # build the host JSONL harness (build-host/udb_host)
#   make -C firmware test       # build host harness + run Python unittest suite
#   make -C firmware firmware   # cross-compile firmware.elf/.uf2 (needs Pico SDK)
#   make -C firmware clean      # remove build artifacts
#
# PICO_SDK_PATH defaults to $(HOME)/pico-sdk and PICO_BOARD to pico; override
# either via the environment or on the make command line.

CC ?= cc
CFLAGS ?= -std=c11 -O2 -g -Wall -Wextra -Werror -pedantic

HOST_CFLAGS := $(CFLAGS) -Isrc -Ihost
HOST_SOURCES := src/udb_core.c src/udb_json.c host/main.c host/hal_mock.c
HOST_HEADERS := src/udb_core.h src/udb_hal.h src/udb_json.h host/hal_mock.h
BUILD_HOST := build-host

PICO_SDK_PATH ?= $(HOME)/pico-sdk
PICO_BOARD ?= pico
# Optional: PICO_TOOLCHAIN_PATH=/path/to/arm-gnu-toolchain (must contain
# bin/arm-none-eabi-gcc with newlib, e.g. the official Arm GNU Toolchain).
PICO_TOOLCHAIN_PATH ?=
BUILD_FW := build

.PHONY: all host test firmware clean

all: host

host: $(BUILD_HOST)/udb_host

$(BUILD_HOST)/udb_host: $(HOST_SOURCES) $(HOST_HEADERS) | $(BUILD_HOST)
	$(CC) $(HOST_CFLAGS) -o $@ $(HOST_SOURCES)

$(BUILD_HOST):
	mkdir -p $@

test: host
	python3 -m unittest discover -s tests -v

firmware:
	cmake -S . -B $(BUILD_FW) -G Ninja \
		-DPICO_SDK_PATH="$(PICO_SDK_PATH)" -DPICO_BOARD="$(PICO_BOARD)" \
		$(if $(PICO_TOOLCHAIN_PATH),-DPICO_TOOLCHAIN_PATH="$(PICO_TOOLCHAIN_PATH)",)
	cmake --build $(BUILD_FW)

clean:
	rm -rf $(BUILD_FW) $(BUILD_HOST) tests/__pycache__
