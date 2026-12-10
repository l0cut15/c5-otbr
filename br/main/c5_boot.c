/*
 * SPDX-FileCopyrightText: 2026 c5-otbr contributors
 *
 * SPDX-License-Identifier: Apache-2.0
 */
/*
 * c5-otbr boot sequence (spec: "Firmware boot logic", "Wi-Fi", "Wi-Fi provisioning").
 *
 *  - Thread: if a commissioned active dataset is stored, bring up IPv6 and start Thread at once, so the
 *    mesh keeps a router even while Wi-Fi is down. Otherwise stay detached and log "awaiting dataset"
 *    every 60 s. Never forms a network: no esp_openthread_auto_start(NULL), no otDatasetCreateNewNetwork().
 *  - Wi-Fi: credentials only from NVS (provisioned with the console `ot wifi connect`). Station only,
 *    5 GHz only, power save off. Retries with backoff (1 s doubling to 60 s), at boot and after any disconnect.
 *  - Border router services start once Wi-Fi is up (backbone netif = Wi-Fi station).
 *  - Never logs the Wi-Fi password or Thread keys.
 */
#include "c5_boot.h"

#include <string.h>

#include "esp_event.h"
#include "esp_log.h"
#include "esp_openthread.h"
#include "esp_openthread_border_router.h"
#include "esp_openthread_lock.h"
#include "esp_ot_wifi_cmd.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "openthread/dataset.h"
#include "openthread/ip6.h"
#include "openthread/thread.h"
#include "protocol_examples_common.h"

#define TAG "c5_boot"

#define BACKOFF_MIN_MS 1000
#define BACKOFF_MAX_MS 60000
#define AWAIT_LOG_PERIOD_MS 60000

static volatile bool s_br_initialized = false;
static volatile bool s_wifi_up = false;
static uint32_t s_backoff_ms = BACKOFF_MIN_MS;
static esp_timer_handle_t s_reconnect_timer;

/* Applied as soon as the station starts, before any scan or connect, so it never associates on 2.4 GHz.
 * The system event task outranks the boot task, so this runs before the first connect attempt. */
static void on_sta_start(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    esp_err_t err = esp_wifi_set_band_mode(WIFI_BAND_MODE_5G_ONLY);
    ESP_LOGI(TAG, "Wi-Fi band mode 5 GHz only: %s", esp_err_to_name(err));
}

static void reconnect_cb(void *arg)
{
    if (!s_wifi_up) {
        ESP_LOGI(TAG, "Wi-Fi reconnect attempt");
        esp_wifi_connect();
    }
}

static void on_sta_disconnected(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    if (!s_br_initialized) {
        return; /* the initial connect loop in boot_task owns retries until the first success */
    }
    s_wifi_up = false;
    ESP_LOGW(TAG, "Wi-Fi disconnected; retry in %lu ms (Thread keeps running)", (unsigned long)s_backoff_ms);
    esp_timer_stop(s_reconnect_timer);
    esp_timer_start_once(s_reconnect_timer, (uint64_t)s_backoff_ms * 1000);
    s_backoff_ms = s_backoff_ms * 2 > BACKOFF_MAX_MS ? BACKOFF_MAX_MS : s_backoff_ms * 2;
}

static void on_sta_connected(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    const wifi_event_sta_connected_t *ev = (const wifi_event_sta_connected_t *)data;
    s_wifi_up = true;
    s_backoff_ms = BACKOFF_MIN_MS;
    /* Modem sleep drops multicast between DTIM beacons; RA, mDNS and MeshCoP need it. */
    esp_wifi_set_ps(WIFI_PS_NONE);
    ESP_LOGI(TAG, "Wi-Fi connected on channel %u (%s)", ev->channel, ev->channel >= 36 ? "5 GHz" : "2.4 GHz!");
}

static void border_router_services_start(void)
{
    if (s_br_initialized) {
        return;
    }
    esp_openthread_lock_acquire(portMAX_DELAY);
    esp_openthread_set_backbone_netif(get_example_netif());
    ESP_ERROR_CHECK(esp_openthread_border_router_init());
    esp_ot_wifi_border_router_init_flag_set(true); /* stops the console `ot wifi connect` from re-initialising */
    esp_openthread_lock_release();
    s_br_initialized = true;
    ESP_LOGI(TAG, "border router services started on the Wi-Fi backbone");
}

static bool thread_resume_if_commissioned(void)
{
    bool commissioned;
    esp_openthread_lock_acquire(portMAX_DELAY);
    otInstance *instance = esp_openthread_get_instance();
    commissioned = otDatasetIsCommissioned(instance);
    if (commissioned && otThreadGetDeviceRole(instance) == OT_DEVICE_ROLE_DISABLED) {
        otIp6SetEnabled(instance, true);
        otThreadSetEnabled(instance, true);
        ESP_LOGI(TAG, "stored dataset found: Thread started");
    }
    esp_openthread_lock_release();
    return commissioned;
}

static void boot_task(void *arg)
{
    ESP_ERROR_CHECK(esp_ot_wifi_config_init());
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, WIFI_EVENT_STA_START, on_sta_start, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, WIFI_EVENT_STA_CONNECTED, on_sta_connected, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, WIFI_EVENT_STA_DISCONNECTED, on_sta_disconnected, NULL));
    const esp_timer_create_args_t targs = {.callback = reconnect_cb, .name = "wifi_reconnect"};
    ESP_ERROR_CHECK(esp_timer_create(&targs, &s_reconnect_timer));

    bool commissioned = thread_resume_if_commissioned();

    char ssid[33] = {0};
    char psk[65] = {0};
    int64_t last_log = -AWAIT_LOG_PERIOD_MS * 1000LL;
    uint32_t backoff = BACKOFF_MIN_MS;
    bool first_pass = true;

    while (true) {
        int64_t now = esp_timer_get_time();
        bool log_now = (now - last_log) >= AWAIT_LOG_PERIOD_MS * 1000LL;

        if (!s_br_initialized) {
            if (esp_ot_wifi_state_get() == OT_WIFI_CONNECTED) {
                /* provisioned interactively with `ot wifi connect`; the console path inits the BR itself */
                esp_wifi_set_ps(WIFI_PS_NONE);
                s_br_initialized = true;
                s_wifi_up = true;
            } else if ((first_pass || log_now) && esp_ot_wifi_config_get_ssid(ssid) == ESP_OK && ssid[0]) {
                /* NVS is read at boot and then once a minute (it logs on every miss); the console
                 * `ot wifi connect` path is detected above through the Wi-Fi state instead. */
                psk[0] = '\0';
                esp_ot_wifi_config_get_password(psk);
                ESP_LOGI(TAG, "connecting to Wi-Fi \"%s\" (5 GHz only)", ssid);
                if (esp_ot_wifi_connect(ssid, psk) == ESP_OK) {
                    esp_wifi_set_ps(WIFI_PS_NONE);
                    s_wifi_up = true;
                    border_router_services_start();
                } else {
                    ESP_LOGW(TAG, "Wi-Fi connect failed; retry in %lu ms", (unsigned long)backoff);
                    vTaskDelay(pdMS_TO_TICKS(backoff));
                    backoff = backoff * 2 > BACKOFF_MAX_MS ? BACKOFF_MAX_MS : backoff * 2;
                    first_pass = true; /* retry with the stored credentials straight away */
                    continue;
                }
                memset(psk, 0, sizeof(psk));
            } else if (log_now) {
                ESP_LOGW(TAG, "awaiting Wi-Fi: provision with `ot wifi connect -s <ssid> -p <psk>`");
            }
        }

        if (!commissioned) {
            commissioned = thread_resume_if_commissioned();
            if (!commissioned && log_now) {
                ESP_LOGW(TAG, "awaiting dataset (adopt over REST: PUT /node/dataset/active)");
            }
        }

        if (log_now) {
            last_log = now;
        }
        first_pass = false;
        if (s_br_initialized && commissioned) {
            break; /* steady state: reconnects are event-driven, dataset changes arrive over the mesh */
        }
        vTaskDelay(pdMS_TO_TICKS(1000));
    }
    ESP_LOGI(TAG, "boot sequence complete");
    vTaskDelete(NULL);
}

void c5_boot_start(void)
{
    c5_coex_init();
    xTaskCreate(boot_task, "c5_boot", 6144, NULL, 4, NULL);
}
