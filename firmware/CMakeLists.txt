# UDB-1 RP2040 firmware (first milestone) - Pico SDK project.
#
# Build (Pico SDK 2.3.1, arm-none-eabi-gcc, cmake + ninja):
#   cmake -S firmware -B firmware/build -G Ninja \
#         -DPICO_SDK_PATH=/path/to/pico-sdk -DPICO_BOARD=pico
#   cmake --build firmware/build
# Outputs: firmware/build/firmware.elf, firmware.uf2 (+ .bin/.hex).
#
# Or simply: make -C firmware firmware PICO_SDK_PATH=/path/to/pico-sdk
#
# The host-testable core is also built without the Pico SDK by
# firmware/Makefile (targets `host` and `test`); it does not use this file.
cmake_minimum_required(VERSION 3.20)

if(NOT DEFINED PICO_SDK_PATH)
    if(DEFINED ENV{PICO_SDK_PATH})
        set(PICO_SDK_PATH "$ENV{PICO_SDK_PATH}")
    endif()
endif()
if(NOT DEFINED PICO_SDK_PATH)
    message(FATAL_ERROR
        "PICO_SDK_PATH is not set. Pass -DPICO_SDK_PATH=/path/to/pico-sdk "
        "(tested with Pico SDK 2.3.1) or set the PICO_SDK_PATH environment variable.")
endif()
if(NOT DEFINED PICO_BOARD)
    set(PICO_BOARD "pico" CACHE STRING "Pico board name")
endif()

include(${PICO_SDK_PATH}/external/pico_sdk_import.cmake)

project(udb_firmware C CXX ASM)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)

include(${PICO_SDK_PATH}/pico_sdk_init.cmake)
pico_sdk_init()

add_executable(firmware
    src/main.c
    src/hal_pico.c
    src/udb_core.c
    src/udb_json.c
    # I2C device drivers: compiled into the RP2040 image. MCP23017 is wired
    # to U57 over I2C0 in hal_pico.c (J12 ctrl / keys / safe BOOT/PWR); the
    # INA226/INA228 measurement path and udb_board remain unwired.
    src/udb_i2c.c
    src/udb_ina226.c
    src/udb_ina228.c
    src/udb_mcp23017.c
    # Board composition layer: compiles into the RP2040 image, still unwired.
    src/udb_board.c
    # Local UI: hardware-independent model/font/line renderer plus the
    # RP2040 ST7789 SPI transport and main-loop dashboard task.
    src/ui.c
    src/ui_st7789.c
    src/ui_app.c
)

target_include_directories(firmware PRIVATE ${CMAKE_CURRENT_LIST_DIR}/src)

# The shared core is also compiled by the host build with -Werror -pedantic.
target_compile_options(firmware PRIVATE -Wall -Wextra -Werror)

# Core state is static (no large handler buffers on the stack), but the
# transport, nested command handlers and newlib snprintf still need headroom.
# Default Pico stack is 2 KiB of the 4 KiB SCRATCH_Y; request 3 KiB for core 0.
# pico_crt0 is compiled as part of this target, so the definition reaches
# crt0.S; verify __StackBottom in the .elf.map after changing it.
if(NOT DEFINED UDB_STACK_SIZE)
    set(UDB_STACK_SIZE 0xC00)
endif()
target_compile_definitions(firmware PRIVATE PICO_STACK_SIZE=${UDB_STACK_SIZE})

target_link_libraries(firmware PRIVATE
    pico_stdlib
    pico_unique_id
    hardware_gpio
    hardware_i2c
    hardware_pwm
    hardware_clocks
    hardware_spi
)

# UDB-CTL runs over USB CDC only; no UART stdio banner/noise on stdout.
pico_enable_stdio_usb(firmware 1)
pico_enable_stdio_uart(firmware 0)

# Creates firmware.elf plus firmware.uf2/.bin/.hex.
pico_add_extra_outputs(firmware)
