# SPDX-FileCopyrightText: 2026 c5-otbr contributors
# SPDX-License-Identifier: Apache-2.0
"""Load the repo's .env without exporting it to child processes or printing it.

SECRET keys (spec: never printed, logged or committed) are listed so callers can mask them.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECRET_KEYS = {"HA_TOKEN", "UNIFI_API_KEY", "UNIFI_PASSWORD", "WIFI_PSK"}


def load(path: Path | None = None) -> dict[str, str]:
    """Parse KEY=VALUE lines. The real environment overrides the file (so ALLOW_LIVE_DATASET=1 or ALLOW_NEW_NETWORK=1 can be set per run)."""
    env: dict[str, str] = {}
    p = path or ROOT / ".env"
    if p.exists():
        for line in p.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                v = v[1:-1]
            env[k.strip()] = v
    for k in list(env):
        if k in os.environ:
            env[k] = os.environ[k]
    for k in ("ALLOW_LIVE_DATASET", "ALLOW_NEW_NETWORK"):
        if k in os.environ:
            env[k] = os.environ[k]
    return env


def mask_secrets(text: str, env: dict[str, str]) -> str:
    for k in SECRET_KEYS:
        v = env.get(k)
        if v and len(v) >= 4:
            text = text.replace(v, "********")
    return text
