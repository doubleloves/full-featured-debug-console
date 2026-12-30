/*
 * fake_i2c.c - deterministic fake I2C bus and register models for host tests.
 * See fake_i2c.h.
 */
#include "fake_i2c.h"

#include <string.h>

#define MCP_REG_IODIR_A 0x00u
#define MCP_REG_IODIR_B 0x01u
#define MCP_REG_IOCON_A 0x0Au
#define MCP_REG_GPPU_A 0x0Cu
#define MCP_REG_GPPU_B 0x0Du
#define MCP_REG_GPIO_A 0x12u
#define MCP_REG_GPIO_B 0x13u
#define MCP_REG_OLAT_A 0x14u
#define MCP_REG_OLAT_B 0x15u

/* INA228 register widths in bytes. VSHUNT/VBUS/CURRENT/POWER are 24-bit;
 * ENERGY/CHARGE are 40-bit; all configuration, status, ID and threshold
 * registers are 16-bit. */
static size_t ina228_width(uint8_t reg) {
    switch (reg) {
        case 0x04u: /* VSHUNT */
        case 0x05u: /* VBUS */
        case 0x07u: /* CURRENT */
        case 0x08u: /* POWER */
            return 3u;
        case 0x09u: /* ENERGY */
        case 0x0Au: /* CHARGE */
            return 5u;
        default:
            return 2u;
    }
}

static fake_i2c_device_t *find_device(fake_i2c_t *bus, uint8_t addr7) {
    for (size_t i = 0; i < FAKE_I2C_MAX_DEVICES; i++) {
        if (bus->devices[i].present && bus->devices[i].addr7 == addr7) {
            return &bus->devices[i];
        }
    }
    return NULL;
}

static void log_transaction(fake_i2c_t *bus, uint8_t addr7, bool is_read,
                            const uint8_t *data, size_t len) {
    if (bus->log_count >= FAKE_I2C_LOG_MAX) {
        return;
    }
    fake_i2c_txn_t *txn = &bus->log[bus->log_count++];
    txn->addr7 = addr7;
    txn->is_read = is_read;
    txn->len = len;
    size_t copied = (len < FAKE_I2C_LOG_BYTES) ? len : FAKE_I2C_LOG_BYTES;
    for (size_t i = 0; i < copied; i++) {
        txn->data[i] = data[i];
    }
}

static uint8_t mcp_gpio_pins(const fake_i2c_device_t *dev, unsigned port) {
    uint8_t iodir = dev->regs8[port == 0u ? MCP_REG_IODIR_A : MCP_REG_IODIR_B];
    uint8_t gppu = dev->regs8[port == 0u ? MCP_REG_GPPU_A : MCP_REG_GPPU_B];
    uint8_t olat = dev->regs8[port == 0u ? MCP_REG_OLAT_A : MCP_REG_OLAT_B];
    uint8_t driven = dev->mcp_input_driven[port];
    uint8_t value = dev->mcp_input_value[port];
    uint8_t result = 0;
    for (unsigned bit = 0; bit < 8u; bit++) {
        uint8_t mask = (uint8_t)(1u << bit);
        if ((iodir & mask) != 0) {
            /* input pin: externally driven level wins, else pull-up or float */
            if ((driven & mask) != 0) {
                if ((value & mask) != 0) {
                    result |= mask;
                }
            } else if ((gppu & mask) != 0) {
                result |= mask;
            }
        } else if ((olat & mask) != 0) {
            result |= mask;
        }
    }
    return result;
}

static void mcp_write_byte(fake_i2c_device_t *dev, uint8_t reg, uint8_t value) {
    dev->regs8[reg] = value;
    /* Writing the GPIO register writes the output latch on real hardware. */
    if (reg == MCP_REG_GPIO_A) {
        dev->regs8[MCP_REG_OLAT_A] = value;
    } else if (reg == MCP_REG_GPIO_B) {
        dev->regs8[MCP_REG_OLAT_B] = value;
    }
    /* IOCON BANK=1 is not modelled; tests and driver use BANK=0 only. */
}

static int fake_write(void *ctx, uint8_t addr7, const uint8_t *data, size_t len) {
    fake_i2c_t *bus = (fake_i2c_t *)ctx;
    bus->write_calls++;
    fake_i2c_device_t *dev = find_device(bus, addr7);
    if (dev == NULL) {
        return UDB_I2C_ERR_NACK;
    }
    dev->write_attempts++;
    if (dev->forced_error != 0) {
        return dev->forced_error;
    }
    if (dev->nack_write) {
        return UDB_I2C_ERR_NACK;
    }
    if (dev->fail_write_number != 0 && dev->write_attempts == dev->fail_write_number) {
        return UDB_I2C_ERR_NACK;
    }
    if (data == NULL || len == 0) {
        return UDB_I2C_ERR_ARG;
    }

    if (dev->kind == FAKE_I2C_DEV_MCP23017) {
        dev->ptr = data[0];
        for (size_t i = 1; i < len; i++) {
            mcp_write_byte(dev, dev->ptr, data[i]);
            dev->ptr++;
        }
    } else if (dev->kind == FAKE_I2C_DEV_INA228) {
        /* Register pointer + register-width chunks, MSB first. */
        dev->ptr = data[0];
        size_t pos = 1;
        while (pos < len) {
            size_t width = ina228_width(dev->ptr);
            for (size_t i = 0; i < width; i++) {
                dev->ina228[dev->ptr][i] =
                    (pos + i < len) ? data[pos + i] : (uint8_t)0u;
            }
            size_t take = len - pos;
            pos += (take < width) ? take : width;
            dev->ptr++;
        }
    } else {
        if (((len - 1u) % 2u) != 0) {
            return UDB_I2C_ERR_ARG; /* raw model only takes whole 16-bit words */
        }
        dev->ptr = data[0];
        for (size_t i = 1; i + 1 < len; i += 2) {
            dev->regs16[dev->ptr] =
                (uint16_t)(((uint16_t)data[i] << 8) | (uint16_t)data[i + 1]);
            dev->ptr++;
        }
    }
    log_transaction(bus, addr7, false, data, len);
    return UDB_I2C_OK;
}

static int fake_read(void *ctx, uint8_t addr7, uint8_t *data, size_t len) {
    fake_i2c_t *bus = (fake_i2c_t *)ctx;
    bus->read_calls++;
    fake_i2c_device_t *dev = find_device(bus, addr7);
    if (dev == NULL) {
        return UDB_I2C_ERR_NACK;
    }
    dev->read_attempts++;
    if (dev->forced_error != 0) {
        return dev->forced_error;
    }
    if (dev->nack_read) {
        return UDB_I2C_ERR_NACK;
    }
    if (dev->fail_read_number != 0 && dev->read_attempts == dev->fail_read_number) {
        return UDB_I2C_ERR_NACK;
    }
    if (data == NULL || len == 0) {
        return UDB_I2C_ERR_ARG;
    }

    if (dev->kind == FAKE_I2C_DEV_MCP23017) {
        for (size_t i = 0; i < len; i++) {
            uint8_t reg = dev->ptr;
            if (reg == MCP_REG_GPIO_A) {
                data[i] = mcp_gpio_pins(dev, 0);
            } else if (reg == MCP_REG_GPIO_B) {
                data[i] = mcp_gpio_pins(dev, 1);
            } else {
                data[i] = dev->regs8[reg];
            }
            dev->ptr++;
        }
    } else if (dev->kind == FAKE_I2C_DEV_INA228) {
        uint8_t reg = dev->ptr;
        size_t pos = 0;
        while (pos < len) {
            size_t width = ina228_width(reg);
            for (size_t i = 0; i < width && pos < len; i++) {
                data[pos++] = dev->ina228[reg][i];
            }
            reg++;
        }
        dev->ptr = reg;
    } else {
        uint8_t start = dev->ptr;
        for (size_t i = 0; i < len; i++) {
            uint16_t word = dev->regs16[(uint8_t)(start + i / 2u)];
            data[i] = ((i % 2u) == 0) ? (uint8_t)(word >> 8) : (uint8_t)(word & 0xFFu);
        }
        dev->ptr = (uint8_t)(start + (len + 1u) / 2u);
    }
    log_transaction(bus, addr7, true, data, len);
    return UDB_I2C_OK;
}

void fake_i2c_init(fake_i2c_t *bus) {
    memset(bus, 0, sizeof(*bus));
    bus->iface.ctx = bus;
    bus->iface.write = fake_write;
    bus->iface.read = fake_read;
}

const udb_i2c_bus_t *fake_i2c_interface(fake_i2c_t *bus) {
    return &bus->iface;
}

fake_i2c_device_t *fake_i2c_attach(fake_i2c_t *bus, uint8_t addr7,
                                   fake_i2c_kind_t kind) {
    fake_i2c_device_t *dev = find_device(bus, addr7);
    if (dev == NULL) {
        for (size_t i = 0; i < FAKE_I2C_MAX_DEVICES; i++) {
            if (!bus->devices[i].present) {
                dev = &bus->devices[i];
                break;
            }
        }
    }
    if (dev == NULL) {
        return NULL;
    }
    memset(dev, 0, sizeof(*dev));
    dev->present = true;
    dev->kind = kind;
    dev->addr7 = addr7;
    if (kind == FAKE_I2C_DEV_MCP23017) {
        /* Power-on defaults: all inputs, pull-ups off, latches low. */
        dev->regs8[MCP_REG_IODIR_A] = 0xFFu;
        dev->regs8[MCP_REG_IODIR_B] = 0xFFu;
        dev->regs8[MCP_REG_IOCON_A] = 0x00u;
        dev->regs8[MCP_REG_GPPU_A] = 0x00u;
        dev->regs8[MCP_REG_GPPU_B] = 0x00u;
        dev->regs8[MCP_REG_OLAT_A] = 0x00u;
        dev->regs8[MCP_REG_OLAT_B] = 0x00u;
        dev->regs8[MCP_REG_GPIO_A] = 0x00u;
        dev->regs8[MCP_REG_GPIO_B] = 0x00u;
    } else if (kind == FAKE_I2C_DEV_INA228) {
        /* INA228 power-on defaults (SLYS021A): CONFIG=0, ADC_CONFIG=0xFB68,
         * SHUNT_CAL=0x1000, DIAG_ALRT=0x0001, manufacturer=0x5449, die ID
         * 0x2281 (DIEID 0x228, revision 1). */
        fake_i2c_set_ina228_reg(dev, 0x00u, 0x0000u);
        fake_i2c_set_ina228_reg(dev, 0x01u, 0xFB68u);
        fake_i2c_set_ina228_reg(dev, 0x02u, 0x1000u);
        fake_i2c_set_ina228_reg(dev, 0x03u, 0x0000u);
        fake_i2c_set_ina228_reg(dev, 0x0Bu, 0x0001u);
        fake_i2c_set_ina228_reg(dev, 0x3Eu, 0x5449u);
        fake_i2c_set_ina228_reg(dev, 0x3Fu, 0x2281u);
    } else {
        /* INA226 power-on defaults for the registers tests care about. */
        dev->regs16[0x00] = 0x4127u; /* CONFIG */
        dev->regs16[0x05] = 0x0000u; /* CALIBRATION */
        dev->regs16[0xFE] = 0x5449u; /* manufacturer ID */
        dev->regs16[0xFF] = 0x2260u; /* die ID (revision 0) */
    }
    return dev;
}

fake_i2c_device_t *fake_i2c_find(fake_i2c_t *bus, uint8_t addr7) {
    return find_device(bus, addr7);
}

void fake_i2c_reset_log(fake_i2c_t *bus) {
    bus->log_count = 0;
    bus->write_calls = 0;
    bus->read_calls = 0;
}

void fake_i2c_set_reg16(fake_i2c_device_t *dev, uint8_t reg, uint16_t value) {
    dev->regs16[reg] = value;
}

uint16_t fake_i2c_get_reg16(const fake_i2c_device_t *dev, uint8_t reg) {
    return dev->regs16[reg];
}

void fake_i2c_set_ina228_reg(fake_i2c_device_t *dev, uint8_t reg, uint64_t value) {
    size_t width = ina228_width(reg);
    for (size_t i = 0; i < width; i++) {
        dev->ina228[reg][i] = (uint8_t)(value >> (8u * (width - 1u - i)));
    }
}

uint64_t fake_i2c_get_ina228_reg(const fake_i2c_device_t *dev, uint8_t reg) {
    size_t width = ina228_width(reg);
    uint64_t value = 0;
    for (size_t i = 0; i < width; i++) {
        value = (value << 8) | (uint64_t)dev->ina228[reg][i];
    }
    return value;
}

void fake_i2c_set_input(fake_i2c_device_t *dev, int port, uint8_t driven_mask,
                        uint8_t value) {
    if (dev == NULL || (port != 0 && port != 1)) {
        return;
    }
    dev->mcp_input_driven[port] = driven_mask;
    dev->mcp_input_value[port] = value;
}
