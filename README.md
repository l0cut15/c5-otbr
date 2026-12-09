# c5-otbr

A Thread border router on a **single ESP32-C5**. It uses the chip's own radios: 5 GHz Wi-Fi to the LAN and
802.15.4 for Thread. There is no external radio and nothing is wired between boards. It joins the existing Apple
Thread network (called *HomeThread* in these docs) as an extra border router, never forms a network of its own, and is managed by Home
Assistant over the OpenThread Border Router (OTBR) REST API.

Status: **deployed 2026-12-09**. It is a router on HomeThread, listed under HomeThread in Home Assistant, next to the
Apple border router.

| Document | Contents |
| --- | --- |
| [Deployment spec](ESP32-C5%20Thread%20Border%20Router%20Deployment%20Spec.md) | Design, configuration, safety rules, checklist, known limitations |
| [`HARDWARE.md`](HARDWARE.md) | Boards, serial paths, MACs |
| [`STATUS.md`](STATUS.md) | What was verified, known limitations and design decisions |

Related builds: [`c6-thread-extender`](https://github.com/l0cut15/c6-thread-extender), a Matter-over-Thread router
(ESP32-C6) that extends the Thread network's coverage, and [`c6-rgb-light`](https://github.com/l0cut15/c6-rgb-light),
a Matter RGB light that is handy for checking the network.

## What the firmware does

The firmware is `br/`, based on esp-thread-br's `basic_thread_border_router`.

- **Wi-Fi:** station only, locked to 5 GHz, power save off. Credentials are stored in NVS and never in the image.
  It reconnects with backoff (1 s, doubling to 60 s).
- **Thread:** a router-eligible FTD on the C5's native 802.15.4 radio, with software coexistence. At boot it stays
  idle until a commissioned dataset is stored. It **cannot form a network**:
  - `br/main/never_form.c` wraps `otDatasetCreateNewNetwork` and `otThreadSetEnabled` at link time.
  - The web GUI's "form network" route has been removed.
- **Border router services:**
  - OMR prefix and route advertisements on Wi-Fi
  - SRP server and mDNS advertising proxy
  - `_meshcop._udp` discovery record
  - multicast forwarding
  - NAT64
  - REST API and web GUI on port 80
- **mDNS hostname:** `c5-otbr`.
- **Secrets:** the console and logs never print the Wi-Fi password. Network keys and PSKc are masked.

Patches to the vendored esp-thread-br components are listed in
`br/components/*/C5_OTBR_PATCHES.md`.

## Requirements

- Linux host with `git`, `uv` (for Python 3.12) and `avahi-browse` (optional, for checks).
- ESP32-C5-DevKitC-1 (ESP32-C5HF4, 4 MB flash), connected through its UART (CH340) USB port.
- A 5 GHz SSID on the same IPv6-capable LAN segment as the Apple border router and Home Assistant.
- Home Assistant with the Thread integration and the Apple network's credentials synced from the iOS companion
  app (Settings → Companion App → Troubleshooting → Sync Thread credentials).

## 1. Get the source

```bash
git clone --recurse-submodules --shallow-submodules git@github.com:l0cut15/c5-otbr.git
cd c5-otbr
uv python install 3.12
uv venv -p 3.12 .venv && uv pip install -p .venv -r tools/requirements.txt
cp .env.example .env        # fill in; .env is git-ignored and must never be committed
```

`.env` keys:

| Key | Secret | Use |
| --- | --- | --- |
| `HA_URL` | no | e.g. `http://homeassistant.local:8123` |
| `HA_TOKEN` | **yes** | Long-lived token. Create it on a dedicated HA user so it can be revoked on its own |
| `APPLE_EXT_PANID` | no | HomeThread's extended PAN ID (`<ext-panid>`). `tools/adopt.py` adopts only this network |
| `ALLOW_LIVE_DATASET` | no | Keep `0`. Set it to `1` on the command line for the one adoption run |
| `WIFI_SSID`, `WIFI_PSK` | PSK **yes** | Used only by you at the console; never compiled in |
| `PORT_C5_BR` | no | `/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0` |

## 2. Build and flash

`scripts/idf.sh` runs `idf.py` on `br/` in a clean environment with this repo's ESP-IDF v6.0.2 and Python 3.12.
A shell with another IDF version active breaks the build, which is why the script exists.

```bash
scripts/idf.sh install                        # once: ESP-IDF tools for esp32c5
scripts/idf.sh set-target esp32c5 build
PORT=/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0 scripts/idf.sh flash monitor
```

Notes:

- Opening the C5's serial port resets it, because the CH340's DTR/RTS lines drive EN.
- To update the firmware later, use `scripts/idf.sh app-flash`, or `flash`. Neither touches NVS, so the Wi-Fi
  credentials and the Thread dataset survive.
- To check the build, look for these keys in the generated `br/sdkconfig`. A misspelt symbol is silently
  ignored, so check by grepping:

  ```bash
  grep -E "RADIO_NATIVE|SW_COEXIST_ENABLE|BR_AUTO_START|BR_START_WEB|FLASHSIZE_4MB" br/sdkconfig
  ```

## 3. Connect Wi-Fi (once)

In the monitor (`esp32c5>` prompt):

```text
wifi connect -s <ssid> -p <password>
wifi state
```

The credentials are saved to NVS. After a reboot the C5 reconnects on its own and starts the border router
services. With no Thread dataset yet, it logs `awaiting dataset` every minute. That is the expected idle state.

Find the C5's IP address in the boot log, or in your router's client list. It is easiest to give the C5 a DHCP
reservation, using its Wi-Fi MAC `<c5 wifi mac>`.

## 4. Commission onto the Thread network

The C5 gets the Apple network's dataset from Home Assistant and nothing else. First a dry run, which changes
nothing:

```bash
.venv/bin/python tools/adopt.py --source ha --dry-run
# dataset: name='HomeThread' ext_panid=<ext-panid> pan_id=0x1234 channel=25 network_key=xxxx… pskc=xxxx…
```

Then adopt it:

```bash
ALLOW_LIVE_DATASET=1 .venv/bin/python tools/adopt.py --source ha --br http://<c5 address>
```

`adopt.py` does the following, in order:
1. Fetches the TLV over HA's WebSocket API.
2. Refuses any dataset that is incomplete or is not `APPLE_EXT_PANID`.
3. Over REST: disables Thread, writes the dataset, and enables Thread again.
4. Checks the stored dataset is byte-identical to HA's.
5. Waits for the C5 to attach.

It never prints the network key. Expect `child` within seconds and `router` within a couple of minutes:

```bash
curl -s http://<c5 address>/node/state          # "router"
curl -s http://<c5 address>/node/ext-panid      # "<ext-panid>"
```

## 5. Add to Home Assistant

Settings → Devices & services → Add integration → **OpenThread Border Router**, URL `http://<c5 address>:80`.
Add it only *after* step 4, because HA may push its own choice of dataset into an empty border router. The
Thread panel should list `c5-otbr` under HomeThread. HomeThread stays the preferred network.

## 6. Check

1. `curl -s http://<c5 address>/node/state` returns `router` or `leader`.
2. `avahi-browse -rt _meshcop._udp` shows `c5-otbr` and the Apple border router, both `nn=HomeThread`.
3. HA's Thread panel lists `c5-otbr` under HomeThread.
4. A Thread device, such as the RGB light, works from both Apple Home and HA.

## Operating rules

- There is one Thread network, HomeThread. Its channel and key belong to the Apple side.
- Never use HA's OTBR channel-change or reset actions on this router.
- Never send a pending dataset.
- Don't use the **Join** or form buttons in the C5's web GUI.
- The REST API on port 80 is unauthenticated and can change the dataset. Keep the C5 on a trusted LAN segment.
- Don't give the C5 other heavy Wi-Fi work. Wi-Fi and Thread share one RF path, and Thread loses frames under
  sustained Wi-Fi load. See the spec, "Known limitations".

## Maintenance and recovery

| Situation | What to do |
| --- | --- |
| Firmware update | `scripts/idf.sh build`, then `PORT=… scripts/idf.sh app-flash`. The C5 rejoins as router on its own |
| Wi-Fi password change | At the console: `wifi connect -s <ssid> -p <new password>` |
| Apple network re-formed (all Apple BRs reset) | Resync Thread credentials in the iOS app, then repeat step 4 |
| Remove the C5 from Thread | At the console: `ot factoryreset`. This clears only the Thread settings; Wi-Fi stays. The C5 returns to `awaiting dataset` |
| Start from scratch | `.venv/bin/esptool --port <p> erase-flash`, then steps 2-5 |
| Diagnose coexistence | Console `coex [txrx [txrx_at [idle]]]` changes the 802.15.4 priority at runtime only. Defaults: `low middle`. Raising `txrx` takes Wi-Fi off the air |

## License

Apache License 2.0; see [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE). The firmware is derived from Espressif's
[esp-thread-br](https://github.com/espressif/esp-thread-br) and built with
[ESP-IDF](https://github.com/espressif/esp-idf), both Apache-2.0. Files changed from upstream carry a
"Modified for c5-otbr" notice, and the patches are described in `br/components/*/C5_OTBR_PATCHES.md`.

## Repository layout

```text
br/                       firmware (ESP-IDF project)
  main/                   app: boot sequence, never-form guard, coex command
  components/             vendored, patched esp-thread-br components (see C5_OTBR_PATCHES.md)
  sdkconfig.defaults*     committed configuration; no credentials
scripts/idf.sh            clean-environment idf.py wrapper
tools/adopt.py            adopt HomeThread from HA over REST
tools/ha.py               read-only HA access (Thread datasets, entity states)
tools/console.py          serial console helper with secret masking
tools/envfile.py          .env loader and masking
LICENSE, NOTICE           Apache-2.0 licence and third-party attributions
esp-idf/, esp-thread-br/  pinned submodules (ESP-IDF v6.0.2 @ 7101770d, esp-thread-br @ 14fee1d8)
```
