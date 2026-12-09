# SPDX-FileCopyrightText: 2026 c5-otbr contributors
# SPDX-License-Identifier: Apache-2.0
"""Serial console helper for the C5 and the C6 boards.

Opening either board's port resets it (the C5 through the CH340's DTR/RTS wiring, the XIAO C6s through
USB-JTAG re-enumeration), so `open()` waits for the boot and keeps the boot log. Output is masked:
Wi-Fi PSK and other .env secrets, and network key / PSKc values (first 4 hex characters only).
"""
from __future__ import annotations

import re
import time

import serial

import envfile

_HEX_SECRET = re.compile(r"(?i)((?:network ?key|pskc)\s*:\s*)([0-9a-f]{4})[0-9a-f]{28}")
_LONG_HEX = re.compile(r"\b([0-9a-f]{8})[0-9a-f]{40,}\b")


def mask(text: str, env: dict | None = None) -> str:
    text = envfile.mask_secrets(text, env or envfile.load())
    text = _HEX_SECRET.sub(r"\1\2…", text)
    return _LONG_HEX.sub(r"\1…<tlv>", text)


class Console:
    def __init__(self, port: str, prefix: str = "ot "):
        self.port, self.prefix = port, prefix
        self.s: serial.Serial | None = None
        self.boot_log = ""

    def open(self, boot_wait: float = 6.0) -> "Console":
        s = serial.Serial()
        s.port, s.baudrate, s.timeout, s.dtr, s.rts = self.port, 115200, 0.1, False, False
        for _ in range(15):
            try:
                s.open(); break
            except serial.SerialException:
                time.sleep(1)
        self.s = s
        self.boot_log = self.read_for(boot_wait)
        return self

    def close(self):
        if self.s:
            self.s.close()

    def _reopen(self):
        time.sleep(1.5)
        try:
            self.s.close(); self.s.open()
        except serial.SerialException:
            pass

    def read_for(self, seconds: float) -> str:
        end, buf = time.time() + seconds, b""
        while time.time() < end:
            try:
                buf += self.s.read(4096)
            except serial.SerialException:
                self._reopen()
        return buf.decode(errors="replace")

    def raw(self, line: str, wait: float = 2.5) -> str:
        """Send a line, return the unmasked output (callers must not print it unmasked)."""
        for _ in range(4):
            try:
                self.s.read(65536)
                self.s.write((line + "\n").encode())
                return self.read_for(wait)
            except serial.SerialException:
                self._reopen()
        raise RuntimeError(f"console unavailable for {line!r}")

    def cmd(self, c: str, wait: float = 2.5) -> str:
        """Run an OpenThread CLI command (with the board's `ot ` prefix); returns masked output."""
        return mask(self.raw(self.prefix + c, wait))

    def wait_for(self, pattern: str, timeout: float) -> re.Match | None:
        rx, end, buf = re.compile(pattern), time.time() + timeout, ""
        while time.time() < end:
            buf += self.read_for(1.0)
            m = rx.search(buf)
            if m:
                return m
        return None
