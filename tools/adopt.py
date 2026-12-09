#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 c5-otbr contributors
# SPDX-License-Identifier: Apache-2.0
"""Give the C5 border router a Thread dataset over REST (spec: Dataset adoption).

Two deployment flows:
  Join an existing network (default):
    --source ha            HA WebSocket via tools/ha.py: thread/list_datasets, then thread/get_dataset_tlv
                           for the entry whose ext PAN equals --ext-panid (default APPLE_EXT_PANID)
  Start a new network (the C5 becomes its leader):
    --new-network NAME --channel N --save-tlv FILE
                           generate a complete, random dataset on this computer, save it to FILE (mode 600,
                           holds the network key: keep it private), then load it onto the C5
  Either flow:
    --tlv-file F           a file holding a hex TLV (e.g. one saved by --save-tlv, to restore a C5)

Guards (refuse, exit 3):
  - the dataset is incomplete (the C5 must never fill gaps with generated values)
  - APPLE_EXT_PANID is empty (an Apple dataset could not be told apart)
  - the dataset is the Apple network's and ALLOW_LIVE_DATASET != 1
  - the dataset is any other network's and ALLOW_NEW_NETWORK != 1
  - the C5 already holds a different network's dataset and --replace was not given
  - --new-network: the channel is outside 11-26, the name is empty or longer than 16 bytes,
    or the --save-tlv file already exists
--dry-run checks everything and changes nothing; it needs neither ALLOW_ variable.
Never prints the network key or PSKc (first 4 hex characters only).

Exit codes: 0 adopted and attached; 1 REST or attach failure; 2 usage/source error; 3 refused by a guard.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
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
SECURITY_POLICY = bytes.fromhex("02a0f7f8")   # key rotation 672 h, OpenThread's default flags
CHANNEL_MASK_11_26 = bytes.fromhex("0004001fffe0")  # page 0, channels 11-26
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


def encode_tlv(tlvs: dict[int, bytes]) -> str:
    out = b""
    for t in sorted(tlvs):
        v = tlvs[t]
        if len(v) > 255:
            raise ValueError(f"TLV {t} too long")
        out += bytes([t, len(v)]) + v
    return out.hex()


def new_dataset(name: str, channel: int) -> str:
    """A complete active dataset with fresh random credentials, like OpenThread's `dataset init new`."""
    raw = name.encode()
    if not raw or len(raw) > 16:
        raise ValueError("network name must be 1-16 bytes")
    if not 11 <= channel <= 26:
        raise ValueError("channel must be 11-26")
    while True:
        pan = secrets.token_bytes(2)
        if pan != b"\xff\xff":
            break
    return encode_tlv({
        0: bytes([0]) + channel.to_bytes(2, "big"),
        1: pan,
        2: secrets.token_bytes(8),
        3: raw,
        4: secrets.token_bytes(16),
        5: secrets.token_bytes(16),
        7: b"\xfd" + secrets.token_bytes(5) + b"\x00\x00",   # ULA mesh-local prefix fdxx:xxxx:xxxx:0::/64
        12: SECURITY_POLICY,
        14: (int(time.time()) << 16).to_bytes(8, "big"),     # seconds since 1970, ticks 0, not authoritative
        53: CHANNEL_MASK_11_26,
    })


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


def current_ext_panid(br: "BR") -> str | None:
    """The extended PAN ID of the dataset the C5 holds now, or None if it holds none."""
    try:
        code, body = br.req("GET", "/node/dataset/active", accept="text/plain")
    except (urllib.error.URLError, OSError):
        raise SystemExit(f"cannot reach the border router at {br.base}")
    body = body.strip()
    if code != 200 or not re.fullmatch(r"[0-9a-fA-F]{8,}", body):
        return None
    try:
        t = parse_tlv(body)
    except ValueError:
        return None
    return t[2].hex() if 2 in t else None


def main() -> int:
    env = envfile.load()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", choices=["ha"])
    ap.add_argument("--tlv-file")
    ap.add_argument("--new-network", metavar="NAME", help="generate a new network with this name (1-16 bytes)")
    ap.add_argument("--channel", type=int, help="802.15.4 channel for --new-network (11-26)")
    ap.add_argument("--save-tlv", metavar="FILE", help="where --new-network saves the dataset (must not exist)")
    ap.add_argument("--br", default="http://c5-otbr.local")
    ap.add_argument("--ext-panid", default=env.get("APPLE_EXT_PANID", ""))
    ap.add_argument("--replace", action="store_true",
                    help="allow replacing a different network's dataset already on the C5 (it leaves that network)")
    ap.add_argument("--attach-timeout", type=int, default=120)
    ap.add_argument("--dry-run", action="store_true", help="fetch or generate and check the dataset, change nothing")
    a = ap.parse_args()
    if sum(map(bool, (a.source, a.tlv_file, a.new_network))) != 1:
        ap.error("give exactly one of --source, --tlv-file or --new-network")
    if a.new_network and (a.channel is None or not a.save_tlv):
        ap.error("--new-network needs --channel and --save-tlv")

    apple = (env.get("APPLE_EXT_PANID") or "").lower()
    if not apple:
        print("REFUSED: APPLE_EXT_PANID is empty, so the Apple network cannot be told apart", file=sys.stderr)
        return 3
    if a.source == "ha" and not a.ext_panid:
        ap.error("--ext-panid (or APPLE_EXT_PANID in .env) is required for --source ha")

    if a.new_network:
        if Path(a.save_tlv).exists():
            print(f"REFUSED: {a.save_tlv} already exists; choose a new file", file=sys.stderr); return 3
        try:
            tlv = new_dataset(a.new_network, a.channel)
        except ValueError as e:
            print(f"REFUSED: {e}", file=sys.stderr); return 3
    elif a.source == "ha":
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
    is_apple = ext == apple
    if a.new_network and is_apple:
        print("REFUSED: generated ext PAN collides with the Apple network; run again", file=sys.stderr); return 3
    gate = "ALLOW_LIVE_DATASET" if is_apple else "ALLOW_NEW_NETWORK"
    print(f"network: {'the Apple network (join)' if is_apple else 'not the Apple network'}; go-ahead variable {gate}")

    br = BR(a.br)
    held = current_ext_panid(br)
    if held and held != ext and not a.replace:
        what = "the Apple network" if held == apple else f"network {held}"
        print(f"REFUSED: the C5 is on {what}; add --replace to move it (it leaves that network)", file=sys.stderr)
        return 3
    if a.dry_run:
        print(f"dry run: checks passed, nothing changed (C5 currently holds: {held or 'no dataset'})"); return 0
    if env.get(gate) != "1":
        print(f"REFUSED: set {gate}=1 (owner go-ahead) to load this dataset", file=sys.stderr); return 3

    if a.new_network:
        fd = os.open(a.save_tlv, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(tlv + "\n")
        print(f"saved the new dataset to {a.save_tlv} (mode 600; holds the network key, keep it private)")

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
