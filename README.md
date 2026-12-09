# c5-otbr

A Thread border router on a **single ESP32-C5**. It uses the chip's own radios: 5 GHz Wi-Fi to the LAN and
802.15.4 for Thread. There is no external radio and nothing is wired between boards. It is managed by Home
Assistant over the OpenThread Border Router (OTBR) REST API, and has two deployment flows:

- **Join an existing network** (main flow): the C5 joins the Apple Thread network (called *HomeThread* in these
  docs) as an extra border router.
- **Start a new network** (alternative): the C5 leads a separate network, using a dataset generated on the build
  computer.

Either way, the firmware itself never generates a network.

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

## Dependencies

Every dependency is pinned, so a fresh clone builds the same firmware:

| Dependency | Pinned by | Version |
| --- | --- | --- |
| ESP-IDF | git submodule `esp-idf/` | v6.0.2 (`7101770d`). Its toolchain (GCC, OpenOCD) is installed by `scripts/idf.sh install` for that version |
| OpenThread, lwIP, mbedTLS | bundled with ESP-IDF | as shipped in v6.0.2 |
| esp-thread-br | git submodule `esp-thread-br/` | `main` @ `14fee1d8` (2026-12-02). Two components are vendored and patched under `br/components/` |
| Registry components (`espressif/mdns`, `espressif/cjson`, `espressif/esp_rcp_update`, …) | `br/dependencies.lock` (IDF Component Manager) | exact versions in the lock file; ranges in `br/main/idf_component.yml` |
| Python | `uv` | 3.12 |
| Host Python packages | `tools/requirements.txt` | exact versions |

To update a dependency, change the submodule commit or run `scripts/idf.sh update-dependencies`. Rebuild, deploy,
then commit the new `dependencies.lock` together with the change.

## What you need

- A Linux computer with about **7 GB** free disk space and an internet connection for the first build. Tested
  on Ubuntu 24.04 and Arch Linux; other Debian-based distributions should work with the same packages.
- ESP32-C5-DevKitC-1 (ESP32-C5HF4, 4 MB flash), connected through its UART (CH340) USB port.
- A 5 GHz SSID on the same IPv6-capable LAN segment as the Apple border router and Home Assistant.
- Home Assistant with the Thread integration and the Apple network's credentials synced from the iOS companion
  app (Settings → Companion App → Troubleshooting → Sync Thread credentials).

## 1. Set up the build host (once)

### System packages

ESP-IDF's build tools need these packages.

Ubuntu / Debian:

```bash
sudo apt-get update
sudo apt-get install -y git wget curl flex bison gperf python3 python3-venv cmake ninja-build ccache \
    libffi-dev libssl-dev dfu-util libusb-1.0-0 avahi-utils
```

Arch:

```bash
sudo pacman -S --needed git wget curl gcc make flex bison gperf python cmake ninja ccache dfu-util libusb avahi
```

`avahi-utils` / `avahi` are only needed for the discovery check in step 6.

### uv and Python 3.12

The build scripts and host tools use Python 3.12, installed with [uv](https://docs.astral.sh/uv/). It does not
touch your system Python.

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh     # then open a new shell so ~/.local/bin is on PATH
uv python install 3.12
```

### Serial port access

Flashing and the console need access to the USB serial port. Log out and back in afterwards.

```bash
sudo usermod -aG dialout "$USER"     # Ubuntu / Debian
sudo usermod -aG uucp "$USER"        # Arch
```

### Get the source, ESP-IDF included

**ESP-IDF is not installed separately.** This repository pins ESP-IDF v6.0.2, and esp-thread-br, as git
submodules, so cloning with submodules downloads exactly the right versions into `esp-idf/` and `esp-thread-br/`
(about 1.5 GB).

```bash
git clone --recurse-submodules --shallow-submodules https://github.com/l0cut15/c5-otbr.git
cd c5-otbr
```

### Install the ESP-IDF tools

```bash
scripts/idf.sh install
```

This runs ESP-IDF's own installer (`esp-idf/install.sh esp32c5`). It downloads the RISC-V compiler toolchain and
related tools to `~/.espressif/` (about 3.5 GB) and creates ESP-IDF's Python environment there. You only run it
once per ESP-IDF version.

**Why a wrapper script:** ESP-IDF normally asks you to run `. ./esp-idf/export.sh` in every shell before `idf.py`.
`scripts/idf.sh` does that for you in a clean environment (`env -i`, Python 3.12, this repo's ESP-IDF only), so
you never source it yourself, and an ESP-IDF version already active in your shell can't break the build.

### Host tools for commissioning

```bash
uv venv -p 3.12 .venv && uv pip install -p .venv -r tools/requirements.txt
cp .env.example .env        # fill in; .env is git-ignored and must never be committed
```

`.env` keys:

| Key | Secret | Use |
| --- | --- | --- |
| `HA_URL` | no | e.g. `http://homeassistant.local:8123` |
| `HA_TOKEN` | **yes** | Long-lived token. Create it on a dedicated HA user so it can be revoked on its own |
| `APPLE_EXT_PANID` | no | HomeThread's extended PAN ID (`<ext-panid>`). `tools/adopt.py` adopts only this network |
| `ALLOW_LIVE_DATASET` | no | Keep `0`. Set it to `1` on the command line for the one run that joins the Apple network |
| `ALLOW_NEW_NETWORK` | no | Keep `0`. Set it to `1` on the command line for the one run that loads any other network (new-network flow) |
| `WIFI_SSID`, `WIFI_PSK` | PSK **yes** | Used only by you at the console; never compiled in |
| `PORT_C5_BR` | no | `/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0` |

## 2. Build and flash

`scripts/idf.sh` runs `idf.py` on `br/` with this repo's ESP-IDF (see step 1). Later builds are incremental.

How long the first run takes depends mostly on your internet connection. A clean Ubuntu 24.04 machine (32 cores,
fast connection) took about 5 minutes from a bare system to a finished build: packages under 1 minute, clone
2.5 minutes, `install` 1 minute, build under 1 minute. The build leaves about 0.9 GB in `br/build/`.

```bash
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

There are two deployment flows. This section is the main one: **join the existing Apple network** as an extra
border router. To make the C5 the border router of a **new, separate network** instead, skip to
[Alternative: start a new Thread network](#alternative-start-a-new-thread-network) after step 3.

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

## Alternative: start a new Thread network

Use this when the C5 should be the border router of its **own** network, for example where there is no Apple
Thread network to join. The firmware is the same: the C5 still never generates a network itself. Instead,
`adopt.py` generates a complete dataset on the build computer, with fresh random credentials, and loads it. With
no other device on that network, the C5 becomes its **leader**.

Before you start:
- **Pick a channel** from 11 to 26. If another Thread or Zigbee network is nearby, choose a different channel from
  it: HA's Thread panel shows the channel of each known network.
- **Choose a network name** of 1-16 bytes.
- **Choose a private place** for the saved dataset. The file holds the network key. `*.tlv` is git-ignored, but
  keep it outside the repository anyway, for example in a password manager.

### 4b. Generate and load the new network

Dry run first. It generates a dataset in memory, checks it, checks what the C5 holds now, and changes nothing:

```bash
.venv/bin/python tools/adopt.py --new-network MyThread --channel 20 \
    --save-tlv ~/secure/mythread.tlv --br http://<c5 address> --dry-run
```

Then load it:

```bash
ALLOW_NEW_NETWORK=1 .venv/bin/python tools/adopt.py --new-network MyThread --channel 20 \
    --save-tlv ~/secure/mythread.tlv --br http://<c5 address>
```

`adopt.py` does the following, in order:
1. Generates the network key, PSKc, PAN ID, extended PAN ID and mesh-local prefix from a cryptographic random
   source. It also sets the channel, an active timestamp, the default security policy and the channel mask.
2. Refuses to run without `ALLOW_NEW_NETWORK=1`, if the save file already exists, or if the C5 already holds a
   different network.
3. Saves the dataset to `--save-tlv` with mode 600, *before* touching the C5, so it can't be lost.
4. Loads it over REST, as in step 4, checks the read-back is byte-identical and waits for the C5 to attach.
   Expect `leader`.

It prints only the masked summary. The network key and PSKc show their first 4 hex characters only.

**If the C5 is already on a network** (for example the Apple one), `adopt.py` refuses. Add `--replace` to move
it: the C5 then leaves that network. To go back, re-run step 4 with `--replace`.

### 5b. Add to Home Assistant

Settings → Devices & services → Add integration → **OpenThread Border Router**, URL `http://<c5 address>:80`.
Because the C5 already holds the new dataset, HA reads it and adds the network to its Thread panel. HA does not
replace it.

- To have HA commission new Matter devices onto this network, open the Thread panel, select the new network and
  choose **Use as preferred network**. Only do this if it should replace your current preferred network.
- To commission from an iPhone onto this network, use the HA companion app's "Sync Thread credentials", so the
  phone knows the network.

### 6b. Check

1. `curl -s http://<c5 address>/node/state` returns `leader`. If other routers have joined, it may return `router`.
2. `avahi-browse -rt _meshcop._udp` shows `c5-otbr` with `nn=MyThread`.
3. HA's Thread panel lists `c5-otbr` under MyThread.
4. A Matter-over-Thread device commissioned from HA (with MyThread preferred) joins and responds.

### Things to know about a separate network

- **Separate from the Apple network:** devices on the two networks don't route through each other at the Thread
  level. Apple Home can still control Matter devices on the new network over IP once they are shared with it.
- **Needs its own routers:** coverage comes from the C5 and any mains-powered Thread devices on the new network.
  Add a router, such as `c6-thread-extender`, commissioned onto it.
- **Keep the saved dataset:** restoring a replaced or erased C5 to the same network is
  `ALLOW_NEW_NETWORK=1 .venv/bin/python tools/adopt.py --tlv-file ~/secure/mythread.tlv --br http://<c5 address>`.
  Without it, devices would have to be re-commissioned onto a new network.
- **Channel and key changes** on this network are yours to make, as a pending dataset. HA's OTBR integration can
  change the channel. The rule against pending datasets applies to the Apple network only.

## Operating rules

- **Joined to the Apple network:**
  - Its channel and key belong to the Apple side.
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
| Restore a C5 on a network you created | `ALLOW_NEW_NETWORK=1 tools/adopt.py --tlv-file <saved file> --br …` (add `--replace` if it holds another network) |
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
tools/adopt.py            load a dataset onto the C5: join the Apple network (from HA) or start a new one
tools/ha.py               read-only HA access (Thread datasets, entity states)
tools/console.py          serial console helper with secret masking
tools/envfile.py          .env loader and masking
LICENSE, NOTICE           Apache-2.0 licence and third-party attributions
esp-idf/, esp-thread-br/  pinned submodules (ESP-IDF v6.0.2 @ 7101770d, esp-thread-br @ 14fee1d8)
```
