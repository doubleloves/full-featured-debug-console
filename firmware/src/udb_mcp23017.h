/*
 * udb_mcp23017.h - Microchip MCP23017 16-bit I2C GPIO expander driver.
 *
 * Register-level driver over udb_i2c.h. The MCP23017 has two 8-bit ports
 * (A and B) and 22 registers. This driver uses the power-on default register
 * banking (BANK=0, interleaved port pairs, 8-bit register addresses) and
 * enables sequential addressing (SEQOP=0), so a single transaction can write
 * or read the A/B register pair in order. No board address or pin wiring is
 * assumed here; the caller supplies the 7-bit address (0x20..0x27).
 *
 * Register map used (BANK=0):
 *   IODIRA 0x00  IODIRB 0x01   (1 = input/high-Z, 0 = output)
 *   IOCON  0x0A/0x0B            (write 0x00: BANK=0, SEQOP=0 sequential on)
 *   GPPUA  0x0C  GPPUB  0x0D   (1 = 100k pull-up enabled)
 *   GPIOA  0x12  GPIOB  0x13   (pin levels: inputs read pins, outputs read latch)
 *   OLATA  0x14  OLATB  0x15   (output latches)
 *
 * Latch preservation: direction changes write ONLY IODIR; they never touch
 * OLAT. A latch value therefore survives an output->input->output round trip,
 * and writing the GPIO register is implemented by the device as a write to
 * OLAT. This driver never uses the GPIO register for writes, only OLAT.
 *
 * There is no separate "input register" on the MCP23017: the GPIO register
 * returns the pin levels (input pins: external level or pull-up; output pins:
 * the driven latch value). udb_mcp23017_read_input() is therefore an alias of
 * udb_mcp23017_read_gpio() provided for call-site clarity.
 *
 * init() assumes the device is in its power-on BANK=0 state and writes
 * IOCON=0x00. If the device was previously switched to BANK=1, a power cycle
 * (or a bank-aware re-init) is required before using this driver.
 */
#ifndef UDB_MCP23017_H
#define UDB_MCP23017_H

#include <stdbool.h>
#include <stdint.h>

#include "udb_i2c.h"

#define UDB_MCP23017_I2C_ADDR_MIN 0x20u
#define UDB_MCP23017_I2C_ADDR_MAX 0x27u

#define UDB_MCP23017_REG_IODIR_A 0x00u
#define UDB_MCP23017_REG_IODIR_B 0x01u
#define UDB_MCP23017_REG_IOCON_A 0x0Au
#define UDB_MCP23017_REG_GPPU_A 0x0Cu
#define UDB_MCP23017_REG_GPPU_B 0x0Du
#define UDB_MCP23017_REG_GPIO_A 0x12u
#define UDB_MCP23017_REG_GPIO_B 0x13u
#define UDB_MCP23017_REG_OLAT_A 0x14u
#define UDB_MCP23017_REG_OLAT_B 0x15u

/* IOCON bits. The driver always writes 0x00 (BANK=0, SEQOP=0 = sequential). */
#define UDB_MCP23017_IOCON_BANK 0x80u
#define UDB_MCP23017_IOCON_SEQOP 0x20u

/* IODIR/GPPU/OLAT bit semantics. */
#define UDB_MCP23017_DIR_INPUT 0xFFu
#define UDB_MCP23017_DIR_OUTPUT 0x00u

typedef enum {
    UDB_MCP23017_OK = 0,
    UDB_MCP23017_ERR_ARG = -1,  /* NULL/bad argument, bad address, bad port */
    UDB_MCP23017_ERR_NACK = -2, /* device did not acknowledge */
    UDB_MCP23017_ERR_I2C = -3   /* other I2C bus error (timeout/bus) */
} udb_mcp23017_status_t;

typedef enum {
    UDB_MCP23017_PORT_A = 0,
    UDB_MCP23017_PORT_B = 1
} udb_mcp23017_port_t;

typedef struct {
    const udb_i2c_bus_t *bus;
    uint8_t addr7;
    bool initialized;
} udb_mcp23017_t;

/*
 * Safe bring-up sequence:
 *   1. IOCON      = 0x00  (BANK=0, sequential enabled)
 *   2. IODIR A/B  = 0xFF  (all inputs / high-Z first)
 *   3. GPPU A/B   = 0x00  (all pull-ups off)
 *   4. OLAT A/B   = 0x00  (latches low)
 * All writes are single transactions; paired registers use SEQOP sequential
 * writes. Returns OK, ERR_ARG, ERR_NACK or ERR_I2C. On failure initialized=false.
 */
udb_mcp23017_status_t udb_mcp23017_init(udb_mcp23017_t *dev,
                                       const udb_i2c_bus_t *bus, uint8_t addr7);

/*
 * Set the IODIR mask for one port: bit=1 means input/high-Z, bit=0 output.
 * Writes IODIR only, so the OLAT latch is preserved across direction changes.
 */
udb_mcp23017_status_t udb_mcp23017_set_direction(udb_mcp23017_t *dev,
                                                 udb_mcp23017_port_t port,
                                                 uint8_t input_mask);

/* Enable/disable the internal 100k pull-ups: bit=1 enables the pull-up. */
udb_mcp23017_status_t udb_mcp23017_set_pullups(udb_mcp23017_t *dev,
                                               udb_mcp23017_port_t port,
                                               uint8_t pullup_mask);

/* Write the output latch (OLAT) for one port. Does not alter IODIR/GPPU. */
udb_mcp23017_status_t udb_mcp23017_write_latch(udb_mcp23017_t *dev,
                                               udb_mcp23017_port_t port,
                                               uint8_t value);

/* Read the output latch (OLAT) back for one port. */
udb_mcp23017_status_t udb_mcp23017_read_latch(const udb_mcp23017_t *dev,
                                              udb_mcp23017_port_t port,
                                              uint8_t *value);

/*
 * Read GPIOA/GPIOB: logic levels on the pins. Input pins return the external
 * level (or 1 if floating and the pull-up is enabled); output pins return the
 * driven latch value.
 */
udb_mcp23017_status_t udb_mcp23017_read_gpio(const udb_mcp23017_t *dev,
                                             udb_mcp23017_port_t port,
                                             uint8_t *value);

/* Alias of udb_mcp23017_read_gpio() for input-reading call sites. */
udb_mcp23017_status_t udb_mcp23017_read_input(const udb_mcp23017_t *dev,
                                              udb_mcp23017_port_t port,
                                              uint8_t *value);

#endif /* UDB_MCP23017_H */
