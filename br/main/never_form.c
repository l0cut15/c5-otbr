/*
 * SPDX-FileCopyrightText: 2026 c5-otbr contributors
 *
 * SPDX-License-Identifier: Apache-2.0
 */
/*
 * c5-otbr: link-time guard so nothing in the image can form a Thread network (spec: Dataset adoption).
 * main/CMakeLists.txt links with
 *   -Wl,--wrap=otDatasetCreateNewNetwork -Wl,--wrap=otThreadSetEnabled
 * so every caller (the OT CLI's `dataset init new`, esp_openthread_auto_start, the web server, REST)
 * reaches these functions instead of OpenThread's.
 */
#include "esp_log.h"
#include "openthread/dataset.h"
#include "openthread/thread.h"

static const char *TAG = "never_form";

otError __real_otThreadSetEnabled(otInstance *aInstance, bool aEnabled);

otError __wrap_otDatasetCreateNewNetwork(otInstance *aInstance, otOperationalDataset *aDataset)
{
    (void)aInstance;
    (void)aDataset;
    ESP_LOGE(TAG, "refused to create a new network: this border router only adopts an existing dataset");
    return OT_ERROR_NOT_IMPLEMENTED;
}

otError __wrap_otThreadSetEnabled(otInstance *aInstance, bool aEnabled)
{
    /* Starting Thread with no commissioned dataset would attach on default parameters and, finding no
     * parent, become leader of a new network. Only a commissioned (adopted) dataset may be started. */
    if (aEnabled && !otDatasetIsCommissioned(aInstance)) {
        ESP_LOGW(TAG, "refused to start Thread: no commissioned dataset (adopt one over REST)");
        return OT_ERROR_INVALID_STATE;
    }
    return __real_otThreadSetEnabled(aInstance, aEnabled);
}
