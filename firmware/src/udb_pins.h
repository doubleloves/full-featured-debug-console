/*
 * udb_pins.h - PLACEHOLDER RP2040 pin map for the first firmware milestone.
 *
 * IMPORTANT: the UDB-1 schematic is not frozen yet (only the UI page exists in
 * hardware/ at the time of writing). The assignments below are bring-up
 * defaults for the Pico SDK build and are NOT validated against the board.
 * Reconcile them with the final schematic / netlist before energising
 * anything, and keep them in this one file.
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
 *   TARGET_EN / EXT_EN      : placeholder high-side enable outputs, active high,
 *                             pulled/driven low at boot.
 *   EXT_RANGE_LOW           : placeholder range select, 1 = low range (1 ohm /
 *                             50 mA), 0 = high range (10 mohm / 5 A).
 *   GPIO_EXP[0..3]          : J14 expansion GPIO0-3 on the RP2040; all
 *                             high-Z inputs at boot, no internal pulls.
 *
 * The source/vtref inputs use internal pull-downs so a broken or unconnected
 * sense line reads as the safe state (SOURCE=OFF, no VTREF).
 */
#ifndef UDB_PINS_H
#define UDB_PINS_H

#define UDB_PIN_SOURCE_INT 2
#define UDB_PIN_SOURCE_EXT 3
#define UDB_PIN_VTREF_SENSE 4
#define UDB_PIN_TARGET_EN 5
#define UDB_PIN_EXT_EN 6
#define UDB_PIN_EXT_RANGE_LOW 7
#define UDB_PIN_GPIO_EXP_BASE 8
#define UDB_PIN_GPIO_EXP(channel) (UDB_PIN_GPIO_EXP_BASE + (channel))

#endif /* UDB_PINS_H */
