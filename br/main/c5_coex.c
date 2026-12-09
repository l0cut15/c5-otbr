/*
 * SPDX-FileCopyrightText: 2026 c5-otbr contributors
 *
 * SPDX-License-Identifier: Apache-2.0
 */
/*
 * c5-otbr: Wi-Fi / 802.15.4 coexistence priority for the single-chip border router (spec: Known limitations).
 *
 * The C5 shares one RF front end between Wi-Fi and 802.15.4, arbitrated by the coexistence module. IDF sets
 * 802.15.4 tx/rx to LOW for rx-on-when-idle devices (routers, BRs) and reapplies it on every role change,
 * so Thread loses every contested slot to Wi-Fi: on the bench, saturating Wi-Fi TX cost 28-52 % Thread loss.
 * Measured on the bench (9 Mbit/s Wi-Fi TX load): txrx=HIGH or MIDDLE takes Wi-Fi off the air entirely
 * (a router's radio is always in rx, so it never yields); LOW keeps both up. Boot defaults therefore
 * match IDF (txrx LOW, txrx_at MIDDLE). This module reapplies the chosen priorities after each role
 * change. Console: `coex` shows them, `coex <txrx> [txrx_at] [idle]` with high|middle|low|idle sets them
 * (runtime only; the boot default is C5_COEX_TXRX / C5_COEX_TXRX_AT below).
 */
#include <string.h>

#include "esp_console.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_openthread.h"
#include "esp_openthread_lock.h"
#include "esp_openthread_types.h"
#include "esp_ieee802154.h"

#ifndef C5_COEX_TXRX
#define C5_COEX_TXRX IEEE802154_LOW  /* HIGH or MIDDLE starve Wi-Fi: an rx-on-when-idle radio then never yields */
#endif
#ifndef C5_COEX_TXRX_AT
#define C5_COEX_TXRX_AT IEEE802154_MIDDLE
#endif

static const char *TAG = "c5_coex";
static esp_ieee802154_coex_config_t s_want = {
    .idle = IEEE802154_IDLE, .txrx = C5_COEX_TXRX, .txrx_at = C5_COEX_TXRX_AT};

static const char *name(ieee802154_coex_event_t e)
{
    switch (e) {
    case IEEE802154_HIGH: return "high";
    case IEEE802154_MIDDLE: return "middle";
    case IEEE802154_LOW: return "low";
    case IEEE802154_IDLE: return "idle";
    default: return "?";
    }
}

static int parse(const char *s)
{
    if (!strcmp(s, "high")) return IEEE802154_HIGH;
    if (!strcmp(s, "middle")) return IEEE802154_MIDDLE;
    if (!strcmp(s, "low")) return IEEE802154_LOW;
    if (!strcmp(s, "idle")) return IEEE802154_IDLE;
    return -1;
}

static void apply(void)
{
    esp_openthread_lock_acquire(portMAX_DELAY);
    esp_ieee802154_set_coex_config(s_want);
    esp_ieee802154_coex_config_t now = esp_ieee802154_get_coex_config();
    esp_openthread_lock_release();
    ESP_LOGI(TAG, "802.15.4 coex priority: txrx=%s txrx_at=%s idle=%s", name(now.txrx), name(now.txrx_at),
             name(now.idle));
}

static void on_role_changed(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    /* IDF's own role handler has just set txrx back to its default; put ours back. */
    apply();
}

static int coex_cmd(int argc, char **argv)
{
    if (argc > 1) {
        int v[3] = {s_want.txrx, s_want.txrx_at, s_want.idle};
        for (int i = 1; i < argc && i <= 3; i++) {
            v[i - 1] = parse(argv[i]);
            if (v[i - 1] < 0) {
                printf("usage: coex [<txrx> [<txrx_at> [<idle>]]], levels: high middle low idle\n");
                return 1;
            }
        }
        s_want.txrx = v[0];
        s_want.txrx_at = v[1];
        s_want.idle = v[2];
    }
    apply();
    printf("txrx=%s txrx_at=%s idle=%s\n", name(s_want.txrx), name(s_want.txrx_at), name(s_want.idle));
    return 0;
}

void c5_coex_init(void)
{
    ESP_ERROR_CHECK(esp_event_handler_register(OPENTHREAD_EVENT, OPENTHREAD_EVENT_ROLE_CHANGED, on_role_changed, NULL));
    const esp_console_cmd_t cmd = {
        .command = "coex",
        .help = "show or set 802.15.4 coex priority: coex [<txrx> [<txrx_at> [<idle>]]] (high|middle|low|idle)",
        .func = coex_cmd,
    };
    ESP_ERROR_CHECK(esp_console_cmd_register(&cmd));
    apply();
}
