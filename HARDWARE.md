# Hardware

The border router is a **single ESP32-C5 with no external hardware**: Wi-Fi (5 GHz) and the Thread
802.15.4 radio both run on its own chip.

| Role | Board | Chip | Serial path (`/dev/serial/by-id/…`) | `.env` key |
| --- | --- | --- | --- | --- |
| Border router | Espressif ESP32-C5-DevKitC-1, UART USB port (CH340 bridge) | ESP32-C5HF4 rev 1.0, **4 MB** flash, 48 MHz crystal | `usb-1a86_USB_Serial-if00-port0` | `PORT_C5_BR` |

Notes:
- Always use the `/dev/serial/by-id/` path, not `/dev/ttyUSB*`, which changes on re-enumeration.
- The CH340's by-id name contains no serial number. If a second CH340 device is plugged in, identify the C5
  with `esptool --port <p> chip-id`.
- Opening the serial port resets the C5 (DTR/RTS drive EN).
- The C5's Wi-Fi station MAC is its base MAC; use it for a DHCP reservation.

Related boards (separate repositories): ESP32-C6 boards running `c6-thread-extender` (Matter-over-Thread router)
and `c6-test-light` (Matter RGB light).
