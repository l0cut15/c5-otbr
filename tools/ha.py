#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 c5-otbr contributors
# SPDX-License-Identifier: Apache-2.0
"""The only path from this project to Home Assistant (spec: Safety rules).

Read-only allow-list: thread/list_datasets, thread/get_dataset_tlv and reading entity states.
  Anything else raises PermissionError before a request is sent. The token comes from .env (HA_TOKEN) and is never printed.

CLI (read-only views; dataset TLVs are never printed, since they hold the network key):
  tools/ha.py datasets            # list Thread datasets: id, name, ext PAN, channel, preferred, source
  tools/ha.py state <entity_id>
"""
from __future__ import annotations

import argparse
import json
import ssl
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import envfile  # noqa: E402

WS_ALLOWED = {"thread/list_datasets", "thread/get_dataset_tlv"}


class HA:
    def __init__(self, env: dict[str, str] | None = None, url: str | None = None, token: str | None = None):
        self.env = env or envfile.load()
        self.url = (url or self.env.get("HA_URL", "")).rstrip("/")
        self._token = token or self.env.get("HA_TOKEN", "")
        if not self.url or not self._token:
            raise SystemExit("HA_URL and HA_TOKEN must be set in .env")

    # --- WebSocket (allow-listed commands only) ---
    def ws(self, msg_type: str, **fields):
        if msg_type not in WS_ALLOWED:
            raise PermissionError(f"HA WebSocket command not allow-listed: {msg_type}")
        from websockets.sync.client import connect

        ws_url = self.url.replace("https://", "wss://").replace("http://", "ws://") + "/api/websocket"
        kw = {}
        if ws_url.startswith("wss://") and self.env.get("HA_INSECURE_TLS") == "1":
            ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
            kw["ssl"] = ctx
        with connect(ws_url, open_timeout=10, **kw) as c:
            if json.loads(c.recv(10)).get("type") != "auth_required":
                raise RuntimeError("unexpected HA handshake")
            c.send(json.dumps({"type": "auth", "access_token": self._token}))
            if json.loads(c.recv(10)).get("type") != "auth_ok":
                raise RuntimeError("HA authentication failed (check HA_TOKEN)")
            c.send(json.dumps({"id": 1, "type": msg_type, **fields}))
            while True:
                r = json.loads(c.recv(20))
                if r.get("id") == 1 and r.get("type") == "result":
                    if not r.get("success"):
                        raise RuntimeError(f"HA {msg_type} failed: {r.get('error', {}).get('code')}")
                    return r.get("result")

    def list_datasets(self) -> list[dict]:
        return self.ws("thread/list_datasets")["datasets"]

    def get_dataset_tlv(self, dataset_id: str) -> str:
        return self.ws("thread/get_dataset_tlv", dataset_id=dataset_id)["tlv"]

    # --- REST ---
    def _rest(self, method: str, path: str, body: dict | None = None):
        req = urllib.request.Request(self.url + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": f"Bearer {self._token}",
                                              "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read() or b"null")

    def state(self, entity_id: str) -> dict:
        return self._rest("GET", f"/api/states/{entity_id}")



def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("datasets")
    st = sub.add_parser("state"); st.add_argument("entity_id")
    a = ap.parse_args()
    ha = HA()
    if a.cmd == "datasets":
        for d in ha.list_datasets():
            print(f"{d.get('dataset_id')}  {d.get('network_name')!s:20}  ext_panid={d.get('extended_pan_id')}  "
                  f"channel={d.get('channel')}  preferred={d.get('preferred')}  source={d.get('source')}")
    elif a.cmd == "state":
        s = ha.state(a.entity_id)
        print(f"{s.get('entity_id')}: {s.get('state')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
