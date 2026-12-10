# c5-otbr

A Thread border router on a **single ESP32-C5**. It uses the chip's own radios: 5 GHz Wi-Fi to the LAN and
802.15.4 for Thread. There is no external radio and nothing is wired between boards. It is managed by Home
Assistant over the OpenThread Border Router (OTBR) REST API, and has two deployment flows:

- **Its own network** (standard deployment): the C5 is the border router and leader of its own Thread network,
  using a dataset generated on the build computer. Home Assistant uses it as its preferred network.
- **Join an Apple Thread network** (optional): the C5 joins an existing Apple network (called *HomeThread* in these
  docs) as an extra border router. See the known issue in that section before choosing it.

You can build the firmware yourself, or flash the prebuilt image in [`firmware/`](firmware/), which contains no
credentials and no network data.

Either way, the firmware itself never generates a network.

Status: **deployed 2026-12-10** as the border router of its own network, managed by Home Assistant. The Apple
network carries on separately with its own border router. Joining the Apple network was deployed on 2026-12-09
and then dropped, because devices went offline when they moved between the Apple and C5 border routers.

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
- A 5 GHz SSID on the same IPv6-capable LAN segment as Home Assistant.
- Home Assistant with the Thread and Matter integrations.
- To join an Apple network instead (optional): its credentials synced into HA from the iOS companion app
  (Settings → Companion App → Troubleshooting → Sync Thread credentials).

## Quick deploy with the prebuilt image

Skip building: flash the image in [`firmware/`](firmware/) and carry on at step 3. You still need the repository
for its host tools, but not its submodules or ESP-IDF, so the clone is small.

You need: a Linux computer with `git` and [uv](https://docs.astral.sh/uv/) (`curl -LsSf https://astral.sh/uv/install.sh | sh`),
and access to the serial port (see "Serial port access" below).

```bash
git clone https://github.com/l0cut15/c5-otbr.git && cd c5-otbr
(cd firmware && sha256sum -c SHA256SUMS)
uvx esptool@5.7.0 --chip esp32c5 --port /dev/serial/by-id/usb-1a86_USB_Serial-if00-port0 -b 460800 \
    write-flash 0x0 firmware/c5-otbr-full.bin
uv python install 3.12
uv venv -p 3.12 .venv && uv pip install -p .venv -r tools/requirements.txt
cp .env.example .env        # fill in; see the .env table below
```

`c5-otbr-full.bin` is a complete image for a new or erased C5. It also **wipes NVS**: the Wi-Fi settings and
any Thread dataset. To restore a C5 that was already on your network, run step 4 with `--tlv-file` and the saved
dataset, not a new network.

To update a deployed C5 and keep its settings, flash only the app:

```bash
uvx esptool@5.7.0 --chip esp32c5 --port <port> -b 460800 write-flash 0x10000 firmware/c5-otbr-app.bin
```

Then open the console for step 3 (any serial terminal at 115200 baud works, for example
`uvx --from pyserial pyserial-miniterm <port> 115200`; exit with `Ctrl+]`).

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
| `APPLE_EXT_PANID` | no | HomeThread's extended PAN ID (`<ext-panid>`). Used by the join flow, which adopts only this network, and to keep the new-network flow from loading it |
| `ALLOW_LIVE_DATASET` | no | Keep `0`. Set it to `1` on the command line for the one run that joins the Apple network (optional flow) |
| `ALLOW_NEW_NETWORK` | no | Keep `0`. Set it to `1` on the command line for the one run that loads a new network |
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

In the monitor (`esp32c5>` prompt). The Wi-Fi commands are part of the OpenThread CLI, so they start with `ot`:

```text
ot wifi connect -s <ssid> -p <password>
ot wifi state
```

The credentials are saved to NVS. After a reboot the C5 reconnects on its own and starts the border router
services. With no Thread dataset yet, it logs `awaiting dataset` every minute. That is the expected idle state.

Find the C5's IP address in the boot log, or in your router's client list. It is easiest to give the C5 a DHCP
reservation, using its Wi-Fi MAC `<c5 wifi mac>`.

## 4. Start the Thread network

This is the standard deployment: the C5 becomes the border router and **leader** of a new network. The firmware still never generates a network
itself: `adopt.py` generates a complete dataset on the build computer, with fresh random credentials, saves it, and
loads it onto the C5.

Before you start:
- **Pick a channel** from 11 to 26. If another Thread or Zigbee network is nearby, such as an Apple one, choose a
  different channel so the networks don't share airtime. HA's Thread panel shows the channel of each known network.
- **Choose a network name** of 1-16 bytes.
- **Choose a private place** for the saved dataset. The file holds the network key. `*.tlv` is git-ignored, but
  keep it outside the repository anyway, for example in `~/secure/` (mode 700) or a password manager.

Dry run first. It generates a dataset in memory, checks it, checks what the C5 holds now, and changes nothing:

```bash
.venv/bin/python tools/adopt.py --new-network MyThread --channel 20 \
    --save-tlv ~/secure/mythread.tlv --br http://<c5 address> --dry-run
```

Then load it:

```bash
ALLOW_NEW_NETWORK=1 .venv/bin/python tools/adopt.py --new-network MyThread --channel 20 \
    --save-tlv ~/secure/mythread.tlv --br http://<c5 address>
# saved the new dataset to ~/secure/mythread.tlv (mode 600; holds the network key, keep it private)
# read-back: HTTP 200, byte-identical
# state=leader after 9s
```

`adopt.py` does the following, in order:
1. Generates the network key, PSKc, PAN ID, extended PAN ID and mesh-local prefix from a cryptographic random
   source. It also sets the channel, an active timestamp, the default security policy and the channel mask.
2. Refuses to run without `ALLOW_NEW_NETWORK=1`, if the save file already exists, or if the C5 already holds a
   different network.
3. Saves the dataset to `--save-tlv` with mode 600, *before* touching the C5, so it can't be lost.
4. Over REST: disables Thread, writes the dataset, enables Thread again, checks the read-back is byte-identical
   and waits for the C5 to attach. Expect `leader` within about 10 seconds.

It prints only the masked summary. The network key and PSKc show their first 4 hex characters only.

**If the C5 is already on a network**, `adopt.py` refuses. Add `--replace` to move it: the C5 then leaves that
network.

## 5. Add to Home Assistant

HA gets the new network's credentials only through its OpenThread Border Router integration, and it can make a
network preferred only once it holds them. But when the integration is added, HA does two things in a row:
1. It imports the network the C5 holds, so the new network appears in its Thread panel.
2. It writes **its current preferred network** into the C5. If that is an Apple network, the C5 now leaves your
   new network and joins the Apple one as a router.

So the C5 gets moved, and you move it straight back. Do these steps one after the other. While the C5 is on an
Apple network it can renumber that network's mesh and knock its devices offline (see the known issue under
[Optional: join an existing Apple Thread network](#optional-join-an-existing-apple-thread-network)).

1. Settings → Devices & services → Add integration → **OpenThread Border Router**, URL `http://<c5 address>:80`.
   Add it only *after* step 4. If HA already has an entry for this address, delete it and add it again.
2. Settings → Devices & services → **Thread** → Configure. The new network is listed under "Other networks". Open
   its ⋮ menu and choose **Use as preferred network**. If there is no ⋮ menu, HA has not imported the network:
   check the integration entry loaded without errors.
3. Move the C5 back onto the new network from the saved dataset:

   ```bash
   ALLOW_NEW_NETWORK=1 .venv/bin/python tools/adopt.py --tlv-file ~/secure/mythread.tlv --replace \
       --br http://<c5 address>
   ```

   If the C5 was not moved, this just rewrites the same network: Thread restarts briefly and the C5 is leader again
   within about 30 seconds.
4. Check the C5 holds the new network and stays on it. HA does not push again once the new network is preferred:

   ```bash
   curl -s http://<c5 address>/node/ext-panid      # the new network's extended PAN ID, not the Apple one
   ```

5. On each iPhone you use to add devices through the HA companion app, run "Sync Thread credentials", so the
   phone knows the network.

Devices already on another network, such as an Apple one, are not affected: they stay on it and keep working in
Apple Home and HA. "Preferred" only decides where HA puts **new** devices.

### Adding a device by hand, when the companion app fails

The companion app's "Add Matter device" flow can put a device on the new network but never hand it to HA's Matter
Server: the device joins, stays open for pairing, and HA's Matter Server logs nothing. In that case, finish
commissioning straight through the Matter Server:

1. Factory reset the device and power it from a charger, not a computer. On the XIAO and Super Mini C6 boards,
   opening the serial port resets the chip, and a reset during commissioning silently aborts it. Check that nothing
   holds the port: `fuser -v /dev/ttyACM*`.
2. Get it onto the network: run the companion app's add flow once. Even when that fails, the device usually joins.
3. Check it is on the network and open for pairing. A router device, such as the light or the extender, raises
   the C5's router count. The device is listed as open for pairing (`CM=1`) with an address in the new network's
   prefix, not your Apple network's:

   ```bash
   curl -s http://<c5 address>/node/num-of-router   # one more than before
   avahi-browse -rpt _matterc._udp | grep '^='       # new entry with CM=1
   ```

4. Commission it through the Matter Server, within the device's pairing window (about 15 minutes):

   ```bash
   .venv/bin/python tools/matter_commission.py --ssh root@<ha address> --code <11-digit pairing code>
   # Matter Server: fabric 2, SDK matter-server/...
   # commissioned: node 27, available True. It now appears in HA.
   ```

   HA OS's Matter Server add-on listens only on HA's internal addresses, so the tool runs over SSH to HA: install
   the "Terminal & SSH" or "Advanced SSH & Web Terminal" add-on with key login. Port forwarding is not needed. If
   your Matter Server is reachable directly, use `--url ws://<address>:5580/ws` instead. Test-credential builds,
   such as `c6-rgb-light` and `c6-thread-extender`, also need `enable_test_net_dcl` turned on in the Matter Server
   add-on, or HA rejects them at attestation.

## 6. Check

1. `curl -s http://<c5 address>/node/state` returns `leader`. Once other routers join, it may return `router`.
   A few minutes after step 5, `/node/ext-panid` is still the new network's.
2. `avahi-browse -rt _meshcop._udp` shows `c5-otbr` with `nn=MyThread`.
3. HA's Thread panel lists `c5-otbr` under MyThread, marked preferred.
4. A Matter-over-Thread device added from HA joins MyThread and responds. To also control it from Apple Home,
   share it from HA (device page → Matter → Share device).

### Things to know about your own network

- **Separate from any Apple network:** devices on two networks don't route through each other at the Thread
  level. Apple Home can still control Matter devices on this network over IP once they are shared with it.
- **The C5 is its only border router.** Thread loses frames under heavy Wi-Fi load on the C5 (see Operating
  rules), and there is no second border router to take over.
- **Coverage needs routers:** add mains-powered Thread devices, such as `c6-thread-extender`, commissioned onto
  this network from HA. A device moving from another network must be factory reset, removed from its old
  controller, and added again from HA.
- **Keep the saved dataset:** restoring a replaced or erased C5 to the same network is
  `ALLOW_NEW_NETWORK=1 .venv/bin/python tools/adopt.py --tlv-file ~/secure/mythread.tlv --br http://<c5 address>`.
  Without it, every device would have to be commissioned again onto a new network.
- **Channel and key changes** on this network are yours to make, as a pending dataset. HA's OTBR integration can
  change the channel.

## Optional: join an existing Apple Thread network

The C5 joins an Apple network as an extra border router, using the dataset HA has from the iOS companion app.

> **Known issue:** with the C5 and an Apple border router on the same network, devices went offline when they
> moved from one border router to the other, and stayed unreachable from Apple Home and HA until they
> re-registered. Joining was deployed on 2026-12-09 and then dropped for the standard deployment above. Use it only if you
> can test and live with that.

### 4a. Join

First a dry run, which changes nothing:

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

Expect `child` within seconds and `router` within a couple of minutes. If the C5 holds another network, add
`--replace`.

### 5a. Add to Home Assistant

Add the integration as in step 5, item 1, and leave HomeThread as the preferred network. HA writes its preferred
network into the C5, which here is HomeThread, the network it already holds, so nothing changes. The Thread panel
should list `c5-otbr` under HomeThread.

### 6a. Check

1. `curl -s http://<c5 address>/node/state` returns `router`, and `/node/ext-panid` returns HomeThread's.
2. `avahi-browse -rt _meshcop._udp` shows `c5-otbr` and the Apple border router, both `nn=HomeThread`.
3. A Thread device works from both Apple Home and HA.

**Rules while joined:** the channel and key belong to the Apple side. Never use HA's OTBR channel-change or reset
actions on this router, and never send a pending dataset.

## Operating rules

- Datasets reach the C5 only through `tools/adopt.py`, with `ALLOW_NEW_NETWORK=1` or `ALLOW_LIVE_DATASET=1` set
  for that one run.
- When joined to an Apple network, see the rules in that section.
- Don't use the **Join** or form buttons in the C5's web GUI.
- The REST API on port 80 is unauthenticated and can change the dataset. Keep the C5 on a trusted LAN segment.
- Don't give the C5 other heavy Wi-Fi work. Wi-Fi and Thread share one RF path, and Thread loses frames under
  sustained Wi-Fi load. See the spec, "Known limitations".

## Maintenance and recovery

| Situation | What to do |
| --- | --- |
| Firmware update | `scripts/idf.sh build`, then `PORT=… scripts/idf.sh app-flash`. The C5 resumes its network on its own |
| Wi-Fi password change | At the console: `ot wifi connect -s <ssid> -p <new password>` |
| Restore the C5 on your network | `ALLOW_NEW_NETWORK=1 tools/adopt.py --tlv-file <saved file> --br …` (add `--replace` if it holds another network) |
| Joined to an Apple network that was re-formed | Resync Thread credentials in the iOS app, then repeat step 4a |
| Remove the C5 from Thread | At the console: `ot factoryreset`. This clears only the Thread settings; Wi-Fi stays. The C5 returns to `awaiting dataset` |
| Start from scratch | `.venv/bin/esptool --port <p> erase-flash`, then steps 2-5. To keep the same network, use `--tlv-file` with the saved dataset in step 4 |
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
firmware/                 prebuilt images (full and app-only) with checksums; see firmware/README.md
br/version.txt            firmware version (shown at boot); bumped for each release
tools/adopt.py            load a dataset onto the C5: start a new network, restore a saved one, or join the Apple network
tools/ha.py               read-only HA access (Thread datasets, entity states)
tools/matter_commission.py commission a device already on the network through HA's Matter Server (owner-run)
tools/console.py          serial console helper with secret masking
tools/envfile.py          .env loader and masking
LICENSE, NOTICE           Apache-2.0 licence and third-party attributions
esp-idf/, esp-thread-br/  pinned submodules (ESP-IDF v6.0.2 @ 7101770d, esp-thread-br @ 14fee1d8)
```
