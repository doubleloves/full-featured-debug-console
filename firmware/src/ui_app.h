/*
 * ui_app.h - main-loop dashboard refresh for the local ST7789 panel.
 */
#ifndef UDB_UI_APP_H
#define UDB_UI_APP_H

#include "udb_core.h"
#include "udb_hal.h"

/* Initialize the panel and draw the first dashboard frame. `emit`/`ctx` are
 * used to publish events caused by local key actions (PWR/AUTO/RESET). */
void ui_app_init(udb_core_t *core, udb_hal_t *hal, udb_emit_fn emit, void *ctx);

/* Refresh changed rows at most every 250 ms. Call from the idle main loop;
 * UI refreshes pause while a blocking core command is running. */
void ui_app_task(udb_core_t *core, udb_hal_t *hal, udb_emit_fn emit, void *ctx);

#endif /* UDB_UI_APP_H */
