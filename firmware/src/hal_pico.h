/*
 * hal_pico.h - RP2040 HAL for the first firmware milestone.
 *
 * See hal_pico.c for what is real today and what is a bring-up placeholder.
 */
#ifndef UDB_HAL_PICO_H
#define UDB_HAL_PICO_H

#include "udb_hal.h"

/* Initialise the RP2040 pins into the safe state and fill the HAL vtable.
 * `hal` must stay valid for the lifetime of the core (static storage). */
void hal_pico_init(udb_hal_t *hal);

#endif /* UDB_HAL_PICO_H */
