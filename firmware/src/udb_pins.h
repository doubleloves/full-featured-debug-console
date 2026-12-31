/*
 * udb_pins.h - UDB-1 RP2040 pin map (matches the MCU schematic page).
 *
 * Source of truth: hardware/UDB-1/sch/Schematic1/MCU.esch2 (U55 RP2040 QFN-56,
 * U56 W25Q16JV, U57 MCP23017 at 0x20). See also hardware/MCU_PLAN.md for the
 * rationale and the signals still to be routed through TARGET_IO.
 *
 * The values below are GPIO numbers on the RP2040, not QFN-56 package pin
 * numbers. They have been reconciled with the schematic, but the firmware has
 * not been run on hardware yet. Keep all assignments in this one file.
 *
 * Polarity/meaning assumed by hal_pico.c:
 *   SOURCE_INT / SOURCE_EXT : two mechanical-switch sense lines, active high.
 *                             INT high + EXT low => SOURCE=INT, EXT high + INT
 *                             low => SOURCE=EXT, anything else => OFF
 *                             (fail-safe: both high or both low means OFF).
 *   VTREF_SENSE             : high when an external target VTREF is detected.
 *                             Must sense EXTERNAL VTREF only (e.g. a comparator
 *                             output), not the raw VTREF rail, otherwise our own
 *                             target supply would trip the back-power guard.
 *   TARGET_EN / EXT_EN      : high-side enable outputs, active high, driven low
 *                             at boot. The power stage adds 10k pulldowns.
 *   EXT_RANGE_LOW           : range select, 1 = low range (1 ohm / 50 mA),
 *                             0 = high range (10 mohm / 5 A).
 *   GPIO_EXP[0..3]          : J14 expansion GPIO0-3 on RP2040 GPIO23-26; all
 *                             high-Z inputs at boot, no internal pulls.
 *
 * MCU page allocation (RP2040 side):
 *   GPIO0/1  RP_UART0_TX/RX        GPIO2/3  target SWCLK/SWDIO
 *   GPIO4/5  ISO_I2C_SDA/SCL       GPIO6    SWDIO_OE_FWD
 *   GPIO7    RP_nRESET             GPIO8/9  RP_UART1_TX/RX
 *   GPIO10-15 LCD_SCK/MOSI/BL/CS/DC/RST    GPIO16 BUZZER_CTRL
 *   GPIO17   TARGET_EN             GPIO18   EXT_EN
 *   GPIO19   EXT_RANGE_LOW         GPIO20   VTREF_SENSE
 *   GPIO21   SOURCE_INT            GPIO22   SOURCE_EXT
 *   GPIO23-26 EXP_GPIO0-3          GPIO27/28 MCP_INT_A/B
 *   GPIO29   SWDIO_OE_REV
 *
 * MCP23017 U57 (0x20): keys GPA0-4, IN_C1 GPA5, IN_C2-4 GPB4-6, J12 ctrl
 * GPIO0-3 GPB0-3, J12 BOOT0/BOOT1/PWR_EN outputs on GPA6/GPA7/GPB7. The
 * firmware board config must use ctrl_port = PORT_B.
 * Own SWD uses package pins SWCLK/SWDIO (U55 pins 24/25) and J17; it is not a
 * GPIO function. USB D+/D- (U55 pins 47/46) go through 27R to GL852G P2.
 *
 * The source/vtref inputs use internal pull-downs so a broken or unconnected
 * sense line reads as the safe state (SOURCE=OFF, no VTREF).
 */
#ifndef UDB_PINS_H
#define UDB_PINS_H

#define UDB_PIN_SOURCE_INT 21
#define UDB_PIN_SOURCE_EXT 22
#define UDB_PIN_VTREF_SENSE 20
#define UDB_PIN_TARGET_EN 17
#define UDB_PIN_EXT_EN 18
#define UDB_PIN_EXT_RANGE_LOW 19
#define UDB_PIN_GPIO_EXP_BASE 23
#define UDB_PIN_GPIO_EXP(channel) (UDB_PIN_GPIO_EXP_BASE + (channel))

/* Target-side interfaces (RP2040 side of TARGET_IO; not the level-shifted side) */
#define UDB_PIN_UART0_TX 0
#define UDB_PIN_UART0_RX 1
#define UDB_PIN_TGT_SWCLK 2
#define UDB_PIN_TGT_SWDIO 3
#define UDB_PIN_SWDIO_OE_FWD 6
#define UDB_PIN_TGT_NRESET 7
#define UDB_PIN_UART1_TX 8
#define UDB_PIN_UART1_RX 9

/* Shared target-side I2C bus (MCP23017 + isolated INA226) */
#define UDB_PIN_I2C0_SDA 4
#define UDB_PIN_I2C0_SCL 5

/* UI (2.0" TFT + buzzer; keys are on MCP23017 GPA0-4) */
#define UDB_PIN_LCD_SCK 10
#define UDB_PIN_LCD_MOSI 11
#define UDB_PIN_LCD_BL 12
#define UDB_PIN_LCD_CS 13
#define UDB_PIN_LCD_DC 14
#define UDB_PIN_LCD_RST 15
#define UDB_PIN_BUZZER_CTRL 16

/* MCP23017 interrupt inputs (INTA/INTB, 10k pull-ups on the MCU page) */
#define UDB_PIN_MCP_INT_A 27
#define UDB_PIN_MCP_INT_B 28
#define UDB_PIN_SWDIO_OE_REV 29

/* Board-level I2C identities (MCU page: U57 MCP23017 on isolated I2C0). */
#define UDB_BOARD_MCP23017_ADDR7 0x20u
#define UDB_BOARD_I2C_BAUD_HZ 100000u

/* INPUT_TELEMETRY U33 INA226: total input / PD monitor, 10 mOhm shunt. */
#define UDB_BOARD_INA_INPUT_ADDR7 0x41u
#define UDB_BOARD_INA_INPUT_SHUNT_UOHM 10000u
#define UDB_BOARD_INA_INPUT_MAX_MA 5000u

/*
 * TARGET_POWER / EXT_POWER monitors. Those schematic pages are not placed yet,
 * so these identities are PROVISIONAL and follow the frozen baseline: target
 * INA226 U11 (10 mOhm, 3 A), external high-range INA228 U12 (10 mOhm, 5 A)
 * and low-range INA228 U13 (1 Ohm, 50 mA). Keep them in sync when the pages
 * are captured; unpowered/missing devices are retried lazily and report E_HW.
 */
#define UDB_BOARD_INA_TARGET_ADDR7 0x40u
#define UDB_BOARD_INA_TARGET_SHUNT_UOHM 10000u
#define UDB_BOARD_INA_TARGET_MAX_MA 3000u

#define UDB_BOARD_INA_EXT_HIGH_ADDR7 0x44u
#define UDB_BOARD_INA_EXT_HIGH_SHUNT_UOHM 10000u
#define UDB_BOARD_INA_EXT_HIGH_MAX_MA 5000u

#define UDB_BOARD_INA_EXT_LOW_ADDR7 0x45u
#define UDB_BOARD_INA_EXT_LOW_SHUNT_UOHM 1000000u
#define UDB_BOARD_INA_EXT_LOW_MAX_MA 50u

#endif /* UDB_PINS_H */
