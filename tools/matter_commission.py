#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 c5-otbr contributors
# SPDX-License-Identifier: Apache-2.0
"""Commission a Matter device that is already on the Thread network, straight through HA's Matter Server.

Owner-run, and the one write path from this project to Home Assistant (spec: Safety rules). It sends exactly one
command, `commission_with_code` with `network_only: true`: the device must already be on the network and advertising
that it is open for pairing (`avahi-browse -rt _matterc._udp` shows it with CM=1). Nothing else can be sent.

HA OS's Matter Server add-on listens only on HA's internal addresses (172.30.32.1:5580 and 127.0.0.1), so by default
the WebSocket runs through an SSH session to HA (the "Advanced SSH & Web Terminal" or "Terminal & SSH" add-on, with
key login), piped through `nc`. Port forwarding is not needed. If your Matter Server is reachable directly, use --url.

  tools/matter_commission.py --ssh root@<ha address> --code 34970112332
  tools/matter_commission.py --url ws://<matter server>:5580/ws --code 34970112332
"""
from __future__ import annotations

import argparse
import json
import os
import re
import select
import subprocess
import sys
import time

COMMAND = "commission_with_code"


def _handle(m: dict, sent: bool) -> tuple[dict | None, bool]:
    """Returns (final reply or None, whether the command should be sent now)."""
    if not sent and "fabric_id" in m:  # server info, sent once on connect
        print(f"Matter Server: fabric {m.get('fabric_id')}, SDK {m.get('sdk_version')}", flush=True)
        return None, True
    if m.get("message_id") == "1":
        return m, False
    return None, False


def _request(code: str) -> str:
    return json.dumps({"message_id": "1", "command": COMMAND, "args": {"code": code, "network_only": True}})


def via_ssh(target: str, server: str, code: str, timeout: float) -> dict:
    from websockets.client import ClientProtocol
    from websockets.frames import Opcode
    from websockets.uri import parse_uri

    host, port = server.rsplit(":", 1)
    p = subprocess.Popen(["ssh", "-o", "BatchMode=yes", target, f"nc {host} {port}"],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
    proto = ClientProtocol(parse_uri(f"ws://{server}/ws"), max_size=None)

    def flush():
        for d in proto.data_to_send():
            p.stdin.write(d)

    try:
        proto.send_request(proto.connect())
        flush()
        sent, end = False, time.time() + timeout
        while time.time() < end:
            if not select.select([p.stdout], [], [], 1)[0]:
                continue
            data = os.read(p.stdout.fileno(), 65536)
            if not data:
                raise SystemExit("connection closed (check SSH key login and that nc can reach " + server + ")")
            proto.receive_data(data)
            flush()
            for ev in proto.events_received():
                if getattr(ev, "opcode", None) != Opcode.TEXT:
                    continue
                reply, send_now = _handle(json.loads(ev.data), sent)
                if send_now:
                    proto.send_text(_request(code).encode())
                    flush()
                    sent = True
                if reply is not None:
                    return reply
        raise SystemExit(f"no answer within {timeout:.0f} s")
    finally:
        p.kill()


def via_url(url: str, code: str, timeout: float) -> dict:
    from websockets.sync.client import connect

    with connect(url, open_timeout=10, max_size=None) as ws:
        _handle(json.loads(ws.recv(10)), False)
        ws.send(_request(code))
        end = time.time() + timeout
        while time.time() < end:
            reply, _ = _handle(json.loads(ws.recv(max(1, end - time.time()))), True)
            if reply is not None:
                return reply
    raise SystemExit(f"no answer within {timeout:.0f} s")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    where = ap.add_mutually_exclusive_group(required=True)
    where.add_argument("--ssh", metavar="USER@HA", help="SSH login on HA; the WebSocket is piped through nc there")
    where.add_argument("--url", help="direct Matter Server WebSocket URL, e.g. ws://host:5580/ws")
    ap.add_argument("--server", default="172.30.32.1:5580", help="Matter Server address as seen from HA (with --ssh)")
    ap.add_argument("--code", required=True, help="11-digit manual pairing code (dashes allowed) or an MT: QR payload")
    ap.add_argument("--timeout", type=float, default=200, help="seconds to wait for commissioning (default 200)")
    a = ap.parse_args()

    code = a.code if a.code.startswith("MT:") else re.sub(r"[\s-]", "", a.code)
    print("Commissioning; this usually takes 20-60 s ...", flush=True)
    reply = via_ssh(a.ssh, a.server, code, a.timeout) if a.ssh else via_url(a.url, code, a.timeout)
    if "error_code" in reply:
        sys.exit(f"failed: error {reply.get('error_code')}: {reply.get('details')}")
    res = reply.get("result") or {}
    print(f"commissioned: node {res.get('node_id')}, available {res.get('available')}. It now appears in HA.")


if __name__ == "__main__":
    main()
