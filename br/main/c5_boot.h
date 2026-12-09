/*
 * SPDX-FileCopyrightText: 2026 c5-otbr contributors
 *
 * SPDX-License-Identifier: Apache-2.0
 */
#pragma once

/* c5-otbr boot sequence. Call once, after launch_openthread_border_router(). */
void c5_boot_start(void);
void c5_coex_init(void);
