#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 c5-otbr contributors
# SPDX-License-Identifier: Apache-2.0
"""Adopt an existing Thread dataset on the C5 border router over REST (spec: Adoption pipeline).

Sources:
  --source ha    HA WebSocket via tools/ha.py: thread/list_datasets, then thread/get_dataset_tlv
                 for the entry whose ext PAN equals --ext-panid (default APPLE_EXT_PANID)
  --tlv-file F   a file holding the hex TLV

Guards (refuse, exit 3):
  - APPLE_EXT_PANID is empty, or the dataset's ext PAN is not APPLE_EXT_PANID (only the Apple network is adopted)
  - ALLOW_LIVE_DATASET != 1 (the owner's go-ahead; --dry-run works without it)
  - the dataset is incomplete (would leave the BR to fill the gaps)
Never prints the network key or PSKc (first 4 hex characters only).

Exit codes: 0 adopted and attached; 1 REST or attach failure; 2 usage/source error; 3 refused by a guard.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import envfile  # noqa: E402

TLV_NAMES = {0: "channel", 1: "pan_id", 2: "ext_panid", 3: "network_name", 4: "pskc", 5: "network_key",
             7: "mesh_local_prefix", 12: "security_policy", 14: "active_timestamp", 53: "channel_mask"}
REQUIRED = {0, 1, 2, 3, 5, 7, 14}
ATTACHED = {"child", "router", "leader"}


def parse_tlv(hexstr: str) -> dict[int, bytes]:
    b = bytes.fromhex(hexstr)
    out, i = {}, 0
    while i < len(b):
        if i + 2 > len(b):
            raise ValueError("truncated TLV header")
        t, ln = b[i], b[i + 1]
        if i + 2 + ln > len(b):
            raise ValueError(f"truncated TLV {t}")
        out[t] = b[i + 2:i + 2 + ln]
        i += 2 + ln
    return out


def summary(tlvs: dict[int, bytes]) -> str:
    def g(t):
        return tlvs.get(t, b"")
    return (f"name={g(3).decode(errors='replace')!r} ext_panid={g(2).hex()} "
            f"pan_id=0x{g(1).hex()} channel={int.from_bytes(g(0)[1:], 'big') if g(0) else '?'} "
            f"network_key={g(5).hex()[:4]}… pskc={g(4).hex()[:4]}…")



def from_ha(env: dict, ext_panid: str) -> str:
    import ha as halib
    h = halib.HA(env)
    matches = [d for d in h.list_datasets() if (d.get("extended_pan_id") or "").lower() == ext_panid.lower()]
    if len(matches) != 1:
        raise SystemExit(f"expected exactly one HA dataset with ext PAN {ext_panid}, found {len(matches)}")
    return h.get_dataset_tlv(matches[0]["dataset_id"]).lower()


class BR:
    def __init__(self, base: str):
        self.base = base.rstrip("/")

    def req(self, method: str, path: str, body: str | None = None, ctype: str | None = None,
            accept: str | None = None) -> tuple[int, str]:
        h = {}
        if ctype:
            h["Content-Type"] = ctype
        if accept:
            h["Accept"] = accept
        r = urllib.request.Request(self.base + path, method=method, headers=h,
                                   data=body.encode() if body is not None else None)
        try:
            with urllib.request.urlopen(r, timeout=10) as resp:
                return resp.status, resp.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, ""

    def state(self) -> str:
        try:
            code, body = self.req("GET", "/node/state")
            return json.loads(body) if code == 200 else f"http-{code}"
        except (urllib.error.URLError, OSError, ValueError):
            return "unreachable"


def main() -> int:
    env = envfile.load()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", choices=["ha"])
    ap.add_argument("--tlv-file")
    ap.add_argument("--br", default="http://c5-otbr.local")
    ap.add_argument("--ext-panid", default=env.get("APPLE_EXT_PANID", ""))
    ap.add_argument("--attach-timeout", type=int, default=120)
    ap.add_argument("--dry-run", action="store_true", help="fetch and check the dataset, change nothing")
    a = ap.parse_args()
    if bool(a.source) == bool(a.tlv_file):
        ap.error("give exactly one of --source or --tlv-file")

    apple = (env.get("APPLE_EXT_PANID") or "").lower()
    live_ok = env.get("ALLOW_LIVE_DATASET") == "1"
    if a.source == "ha" and not a.ext_panid:
        ap.error("--ext-panid (or APPLE_EXT_PANID in .env) is required for --source ha")

    if a.source == "ha":
        tlv = from_ha(env, a.ext_panid)
    else:
        tlv = Path(a.tlv_file).read_text().strip().lower()

    try:
        tlvs = parse_tlv(tlv)
    except ValueError as e:
        print(f"invalid TLV: {e}", file=sys.stderr); return 2
    print("dataset:", summary(tlvs))
    missing = sorted(TLV_NAMES.get(t, str(t)) for t in REQUIRED - tlvs.keys())
    if missing:
        print(f"REFUSED: incomplete active dataset, missing {missing}", file=sys.stderr); return 3
    ext = tlvs[2].hex()
    if not apple or ext != apple:
        print(f"REFUSED: ext PAN {ext} is not the Apple network (APPLE_EXT_PANID={apple or 'unset'})", file=sys.stderr)
        return 3
    if a.dry_run:
        print("dry run: checks passed, nothing changed"); return 0
    if not live_ok:
        print("REFUSED: set ALLOW_LIVE_DATASET=1 (owner go-ahead) to adopt the Apple dataset", file=sys.stderr)
        return 3

    br = BR(a.br)
    print("before:", br.state())
    steps = [("PUT", "/node/state", '"disable"', "application/json", {200}),
             ("PUT", "/node/dataset/active", tlv, "text/plain", {200, 201}),
             ("PUT", "/node/state", '"enable"', "application/json", {200})]
    for method, path, body, ctype, ok in steps:
        code, _ = br.req(method, path, body, ctype)
        shown = body if ctype == "application/json" else "<tlv>"
        print(f"{method} {path} {shown} -> {code}")
        if code not in ok:
            print("FAILED", file=sys.stderr); return 1
    code, back = br.req("GET", "/node/dataset/active", accept="text/plain")
    identical = back.strip().lower() == tlv
    print(f"read-back: HTTP {code}, {'byte-identical' if identical else 'DIFFERENT'}")
    if not identical:
        return 1
    t0 = time.time()
    st = br.state()
    while st not in ATTACHED and time.time() - t0 < a.attach_timeout:
        time.sleep(3)
        st = br.state()
    code, got_ext = br.req("GET", "/node/ext-panid")
    print(f"state={st} after {time.time() - t0:.0f}s, ext_panid={got_ext.strip()}")
    return 0 if st in ATTACHED and got_ext.strip().strip('"') == ext else 1


if __name__ == "__main__":
    sys.exit(main())
