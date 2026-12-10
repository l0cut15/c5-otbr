# ESP32-C5 Thread Border Router: Deployment Spec

Dec 9, 2026

> **Revised 2026-12-10: own network.** With the C5 and the Apple border router on the same network, devices went
> offline when they moved between the two border routers, and stayed unreachable until they re-registered. The
> owner therefore made the **new-network flow the main deployment**: the C5 is the border router and leader of its
> own network (a dataset generated on the build host), Home Assistant's preferred network. The Apple network
> carries on separately with the Apple TV as its border router; devices on it are unaffected. Joining the Apple
> network remains documented as an option. Where the sections below describe the C5 as a member of the Apple
> network, they describe that option.

> **Revised 2026-12-09: simplified.** The owner removed the acceptance-test suite, the bench lab network and
> the automated test loop. There is **one Thread network, HomeThread** (the Apple network). The C5 is built,
> given the HomeThread dataset from HA, and checked by hand with the short deployment checklist below.

## Scope and target architecture

The deliverable is a Wi-Fi-backhauled Thread border router on a **single ESP32-C5, with no external hardware**: one chip runs the Wi-Fi backhaul and the Thread (802.15.4) radio in the same unit. It joins the existing Apple Thread network as a second border router and never forms a network of its own. Home Assistant (HA), which runs in a VM, manages it over the network through its REST API, not over USB.

Target topology:

- **Dataset origin:** the Apple TV. Its operational dataset is the only one in the house.
- **Home Assistant:** treats the Apple network as its preferred network and holds a copy of the dataset, synced from the iOS companion app.
- **ESP32-C5 border router (this spec):** a second border router and router on the Apple dataset, with its backhaul on 5 GHz Wi-Fi and Thread on its own native 802.15.4 radio.
- **ESP32-C6 FTD routers (separate build, see Build, flash and configuration):** mains-powered routers placed so the two floors always form one partition.
- **RGB light (separate build, `c6-rgb-light`):** an ESP32-C6 Super Mini running esp-matter's colour light on HomeThread, paired in Apple Home and shared to HA. It is the device used to check the network by hand.

No other Thread network exists in the house, on the bench or anywhere else.

Out of scope: running Matter on the border router itself, an external RCP radio, Ethernet backhaul, and Zigbee.

### Glossary

| Term | Meaning |
| --- | --- |
| BR | Border router: routes IPv6 between the Thread mesh and the LAN |
| RCP | Radio co-processor: a chip that runs only the 802.15.4 radio and lower MAC; the stack runs on a host over UART using the Spinel protocol |
| FTD | Full Thread Device: can act as a router |
| REED | Router-eligible end device: an FTD that is not currently a router |
| SED | Sleepy end device: battery node that polls its parent, never routes |
| MLE | Mesh Link Establishment: attach, parent selection, router promotion |
| TLV | Type-length-value: the binary encoding of the operational dataset, exchanged as a hex string |
| OMR prefix | Off-mesh-routable prefix: the /64 that Thread devices use for addresses reachable from the LAN |
| RA / RIO | Router Advertisement / Route Information Option: how the BR tells LAN hosts to route the OMR prefix via itself |
| SRP | Service Registration Protocol: Thread devices register their services with the BR |
| mDNS | Multicast DNS: the BR republishes SRP registrations on the LAN (advertising proxy) |
| MeshCoP | Mesh Commissioning Protocol: the BR advertises `_meshcop._udp` so controllers can discover it |
| NAT64 | Lets Thread devices reach IPv4-only hosts |
| PTA | Packet Traffic Arbitration: wired signalling between two radio chips to avoid transmitting over each other |
| NVS | Non-volatile storage: the ESP-IDF key/value store in flash |
| OTBR | OpenThread Border Router; `ot-br-posix` is its Linux implementation and defines the REST API that HA uses |

## Software baseline

The build pins ESP-IDF **v6.0.2** for every image (the border router and the C6 routers), and uses esp-thread-br's `basic_thread_border_router` example as the base application.

> **Revised 2026-12-09.** This spec originally pinned v5.5.6, because esp-thread-br's build guide names it and community reports said esp-thread-br did not build on 6.x. Both reasons are out of date. esp-thread-br `main` (2026-12-02) runs its CI on IDF v6.2 images, and a test build of `basic_thread_border_router` for the C5 on v6.0.2 succeeded with no warnings (RCP auto-update off). esp-matter `release/v1.6.1` recommends v6.0.2. IDF 6.0 also has full C5 support, where 5.5 only had initial support, which removes the top open risk.

| Component | Pin | Why |
| --- | --- | --- |
| ESP-IDF | `v6.0.2` (`7101770d`) | One toolchain for the whole fleet. esp-matter 1.6.1 recommends it, esp-thread-br CI builds on 6.x, and a C5 test build passed (see the note above). Each repo holds IDF as a shallow submodule cloned from the official repo |
| Python (host) | `3.12` (from `uv`) | connectedhomeip pins `typing-extensions==4.8.0`, and on Python 3.13 or later pydantic 2.8+ needs 4.12.2 or later, so pip cannot resolve the Matter requirements (3.11/3.12 resolve; 3.13/3.14 fail). The host's system Python is 3.14 |
| esp-thread-br | `main` at a recorded commit SHA, as a git submodule | No named release tag is published. The example ships `sdkconfig.defaults.esp32c5` and provides the web server and REST API that HA needs. |
| OpenThread + BR library | Whatever ESP-IDF v6.0.2 bundles (pre-built in IDF) | Record the `ot version` output in the build log; do not swap in an upstream OpenThread. |
| esp-matter (C6 routers only) | `release/v1.6.1` @ `af09616d` (connectedhomeip `0998b87d`) | Latest 1.6 patch; recommends IDF v6.0.2, the fleet's IDF |

Rejected options:

- **ESP-IDF v5.5.6**: the original pin (see the note above). Dropped on 2026-12-09.
- **ESP-IDF v6.1.1** (2026-11-15): newer than 6.0.2, but esp-matter 1.6.1 is validated on 6.0.2. Revisit with the next esp-matter release.
- **ESP-IDF v6.2-beta1** (2026-12-07): pre-release, excluded.
- **ESP-IDF `ot_br` example alone:** simpler, but it lacks esp-thread-br's partition layout, web server and REST API.

### Hardware

**A single ESP32-C5 (ESP32-C5-DevKitC-1, C5HF4, 4 MB flash) with no external hardware.** It runs the 5 GHz Wi-Fi
backhaul, the OpenThread stack, the border-router services and the 802.15.4 Thread radio, all on one chip.

The C5 has one RF path. Its datasheet specifies time-division coexistence between Wi-Fi, Bluetooth and 802.15.4,
so the radio cannot receive Thread while it is serving Wi-Fi, even with Wi-Fi on 5 GHz. Software coexistence
arbitrates the time-sharing. That cost is accepted by design (see Known limitations).

> **Revised 2026-12-09.** An earlier draft made a C5 host with an ESP32-C6 RCP over UART the primary build
> (profile B), with this single-chip build only as a fallback (profile A). The owner's intent is the single
> chip. There is no external-radio variant, and the RCP build is retired.

Matter is not built into the border router image. A border router needs no Matter stack: Apple Home and HA commission and control Matter devices through it. Network configuration lists the BR services that Matter depends on.

## Radio and coexistence configuration

Wi-Fi is locked to 5 GHz, so Wi-Fi and Thread (2.4 GHz) never share a band. They still share the chip's single RF path in time.
Thread's channel always comes from the adopted Apple dataset; the firmware never sets it.

### Thread radio and coexistence

| Setting | Value | Reason |
| --- | --- | --- |
| Radio mode | `CONFIG_OPENTHREAD_RADIO_NATIVE=y` | Thread uses the C5's own 802.15.4 radio |
| Software coexistence | `CONFIG_ESP_COEX_SW_COEXIST_ENABLE=y` | Arbitrates the shared RF path between Wi-Fi and 802.15.4 |
| Spinel / RCP transport | Off: `CONFIG_OPENTHREAD_RADIO_SPINEL_UART` unset | esp-thread-br's defaults assume an external RCP and must be overridden |
| RCP auto-update | `CONFIG_AUTO_UPDATE_RCP=n` | No RCP. Leaving it on also breaks the build, because it needs a prebuilt `ot_rcp` image |
| External PTA coex | `EXTERNAL_COEX_ENABLE` off | There is no second radio chip |
| Bluetooth | Off | Frees air time and RAM. Nothing on the BR uses BLE |

### Wi-Fi

| Setting | Value | Reason |
| --- | --- | --- |
| Band | `esp_wifi_set_band_mode(WIFI_BAND_MODE_5G_ONLY)` after `esp_wifi_init()` and before connecting | The station must never fall back to 2.4 GHz |
| Power save | `esp_wifi_set_ps(WIFI_PS_NONE)` | Modem sleep drops multicast between DTIM beacons. The BR relies on multicast for RA, mDNS and MeshCoP. |
| Mode | Station only | No soft-AP once provisioned (see Network configuration) |

The 5 GHz lock removes RF interference but not time-sharing. Thread frames that arrive while the radio is serving Wi-Fi are lost and must be retried at the MAC layer (see Known limitations).

Coexistence priorities stay at ESP-IDF's defaults for an always-listening device: 802.15.4 `txrx` LOW,
`txrx_at` MIDDLE. Raising `txrx` to MIDDLE or HIGH starves Wi-Fi completely, so the C5 drops off the LAN. The
firmware's `coex` console command changes them at runtime only, for diagnosis.

## Network configuration

The border router is a Wi-Fi station on the same IPv6-capable LAN segment as the Apple TV and the HA VM. It runs as a router-eligible FTD with every border-router service that Matter depends on. No credential or dataset is compiled into the image.

### Wi-Fi provisioning

- Credentials live only in NVS. The image boots with empty Wi-Fi credentials; esp-thread-br tries NVS first and then the menuconfig values, so `EXAMPLE_WIFI_SSID` and `EXAMPLE_WIFI_PASSWORD` stay empty in every committed `sdkconfig.defaults*`.
- Provisioning is by serial console: `ot wifi connect -s <ssid> -p <psk>` (an OpenThread CLI extension, hence the `ot` prefix), which persists to NVS. The SSID is `<5 GHz SSID>` (5 GHz only).
- The SSID must offer 5 GHz. If the access point is dual-band under one SSID, the 5 GHz band lock still keeps the station off 2.4 GHz.
- After a disconnect, reconnect with backoff (1 s doubling to a 60 s cap). The Thread side keeps running while Wi-Fi is down.

### IPv6 and LAN requirements

| Item | Requirement |
| --- | --- |
| `LWIP_IPV6_NUM_ADDRESSES` | `12` (esp-thread-br requirement for IDF 5.4 and later) |
| LAN IPv6 | Link-local IPv6 and multicast must pass between the BR, the Apple TV and the HA VM. Global IPv6 from the ISP is not required. |
| Hypervisor bridge | The bridge in front of the HA VM must forward IPv6 multicast. On a Linux bridge with MLD snooping that drops mDNS, set `multicast_snooping` to 0. |
| HA host routing | The HA VM must accept RA route options, so `ip -6 route` on HA shows the OMR prefix via a BR link-local address. |
| VLAN | The REST API on port 80 is unauthenticated and can change the dataset, so the BR, Apple TV and HA must share a trusted segment that untrusted clients cannot reach. |

### Border router services

| Service | State | Why it matters |
| --- | --- | --- |
| Border routing (OMR prefix, RA with RIO on Wi-Fi) | On | LAN hosts, including HA and Apple controllers, reach Thread devices through either BR |
| SRP server + advertising proxy (mDNS) | On | Matter devices register here; controllers find them by service name |
| MeshCoP advertisement (`_meshcop._udp`) | On | HA's Thread panel discovers the BR and groups it with the Apple network by extended PAN ID |
| Multicast forwarding (realm-local to LAN and back) | On | Required for Matter group messages |
| NAT64 | On | Thread devices can reach IPv4-only services |
| Web server and REST API | On: `CONFIG_OPENTHREAD_BR_START_WEB=y`, port 80 | The interface HA's OpenThread Border Router integration uses |
| TREL | Off at first | An optional later test (see Open risks) |
| mDNS hostname | `c5-otbr` (replacing the default `esp-ot-br`) | Unique and recognisable in HA and on the LAN |

### Thread role

- Device type: FTD, router-eligible. It may become leader, which is normal; the Apple TV and the C5 negotiate leadership.
- It must never form a network. Dataset adoption covers this in detail.

## Dataset adoption

The C5 obtains the Apple dataset at runtime, as a hex TLV string from HA, pushed over the REST API. It boots idle and attaches only once that dataset is present. It never forms a network, not even as a fallback.

### Firmware boot logic

1. `CONFIG_OPENTHREAD_BR_AUTO_START=n`. esp-thread-br's auto-start forms a new network when none is stored, so `app_main` replaces it with its own sequence.
2. Connect Wi-Fi from NVS, then start the BR services and the web/REST server.
3. If OpenThread settings in NVS hold a commissioned active dataset (`otDatasetIsCommissioned()`): enable IPv6 and start Thread. Otherwise stay detached and log `awaiting dataset` every 60 s.
4. Nothing in the image may call `esp_openthread_auto_start(NULL)`, `otDatasetCreateNewNetwork()` or the CLI `dataset init new`.
5. Logs mask the network key and PSKc (show only the first 4 hex characters).

Enforcement in the firmware:

- `br/main/never_form.c` wraps `otDatasetCreateNewNetwork()` at link time so it always fails (this also blocks the CLI `dataset init new`), and refuses to enable Thread without a commissioned dataset.
- The web GUI's "form network" action and its `/form_network` route are removed (vendored `esp_ot_br_server`, see `C5_OTBR_PATCHES.md`).
- REST `PUT /node/dataset/active` on an empty router accepts only a complete hex TLV, stored byte for byte.

### Adoption pipeline

1. **Apple to HA.** In the HA iOS companion app, go to Settings, Companion App, Troubleshooting, Sync Thread credentials. HA's Thread panel then lists the Apple network. Mark it as the preferred network.
2. **HA to the build host.** A script calls the HA WebSocket API with a long-lived token: `thread/list_datasets`, then selects the entry whose extended PAN ID matches the Apple network, then calls `thread/get_dataset_tlv` with that `dataset_id`. The output is the hex TLV string.
3. **Build host to the C5:** `tools/adopt.py --source ha` does steps 2 and 3. It fetches the TLV, refuses anything that is not HomeThread (`APPLE_EXT_PANID`) or is incomplete, then over REST disables Thread, `PUT`s the TLV to `/node/dataset/active` (`text/plain`), enables Thread, checks the read-back is byte-identical and waits for the C5 to attach. `--dry-run` fetches and checks without changing anything. A real run needs `ALLOW_LIVE_DATASET=1`, the owner's go-ahead.

The console path is equivalent and used when REST is unreachable: `dataset set active <hex>`, `ifconfig up`, `thread start`.

### Own network (standard deployment)

> **Added 2026-12-10 (owner); main deployment since 2026-12-10.** The C5 is the border router and leader of its
> own, separate network.

The firmware does not change and still never generates a dataset. `tools/adopt.py --new-network NAME --channel N
--save-tlv FILE` generates a complete active dataset on the build host:
- random network key, PSKc, PAN ID, extended PAN ID and ULA mesh-local prefix (Python `secrets`)
- the chosen channel, an active timestamp, OpenThread's default security policy and the channel mask for channels 11-26

It saves the dataset to FILE (mode 600, written exclusively) and loads it through the same REST path. With no
other device on that network, the C5 becomes its leader. Guards:
- `ALLOW_NEW_NETWORK=1` is required.
- The save file must not exist.
- `--replace` is required if the C5 already holds a different network. This protects the Apple network membership.
- `--tlv-file` with the saved file restores a C5 to the same network.

HA imports such a network when its OTBR integration is added for the C5, but it then writes its current preferred
network into the C5 (observed 2026-12-10: the C5 moved from its own network to HomeThread as a router). The order is
therefore: add the integration, mark the new network preferred, restore the C5 with `adopt.py --tlv-file ...
--replace`, and check `/node/ext-panid`. HA did not push again once the new network was preferred. The Apple-network rules below (no pending datasets or
channel changes) do not apply to a network the owner created.

### Persistence and updates

- The active dataset persists in NVS through OpenThread settings and survives power loss. Erasing NVS returns the device to the idle `awaiting dataset` state.
- As a network member, the C5 receives pending-dataset changes (channel moves, key rotation) over the mesh and applies them at the delay timer. It needs no re-provisioning.
- Re-provisioning is needed only if the Apple side forms a brand-new network, for example after every Apple border router is reset.
- Never send a pending dataset (channel or key change) from the C5 or HA. Those changes belong to the Apple side.

## Home Assistant integration

HA manages the C5 through its OpenThread Border Router integration over REST, at `http://<c5 address>:80`. HA's Thread integration should list the C5 under the Apple network, never as a network of its own.

| Requirement | Detail |
| --- | --- |
| REST compatibility | esp-thread-br documents its API as compatible with ot-br-posix, the API HA uses ([codelab](https://docs.espressif.com/projects/esp-thread-br/en/latest/codelab/home_assistant.html)). The port is 80, not the ot-br-posix default of 8081. |
| Endpoints HA needs | `GET`/`PUT /node/dataset/active`, `PUT /node/dataset/pending`, `GET`/`PUT /node/state`, `GET /node/ba-id`, `GET /node/ext-address`. Each must return 200 with the content type that `python-otbr-api` expects. |
| Discovery | `_meshcop._udp` must advertise the Apple network's extended PAN ID and network name. HA groups border routers by extended PAN ID. |
| Adding the integration | Settings, Devices & services, Add integration, OpenThread Border Router, URL `http://c5-otbr.local:80`. Add it only after adoption. On adding, HA imports the C5's dataset and then writes HA's **preferred** dataset into the C5, replacing what it held. |
| Preferred network | Own network (standard): mark it preferred straight after adding the integration, then restore the C5 with `--tlv-file --replace`. Joining HomeThread (optional): HomeThread stays preferred, so the write changes nothing. |

Operating rules for HA:

- Never use the OTBR integration's channel-change or reset actions on this router. A channel change becomes a pending dataset that moves the whole Apple network. Channel management belongs to the Apple side.
- The Thread panel has known display bugs where routers drop out of the list ([issue](https://github.com/home-assistant/core/issues/174547)). Check the C5's state over REST or the console, not from the panel.

## Build, flash and configuration

The whole stack builds from one repository with pinned submodules, and the build is reproducible from a clean checkout. All configuration lives in committed `sdkconfig.defaults` overlays; secrets live only in NVS and the untracked `.env`.

### Repository layout

Each firmware build has its own private repository on GitHub (`l0cut15/…`), checked out side by side under
`~/esp/projects/`. Each one pins ESP-IDF v6.0.2 as a shallow submodule from the official repository, so it
builds reproducibly from a clean checkout. Each repo also has a wrapper script that builds in a clean
environment (`env -i`, Python 3.12, the repo's own IDF), because an IDF environment left active in the
calling shell breaks the installer and the build.

```text
esp-br/               -> l0cut15/c5-otbr: border router (C5)
  esp-idf/            submodule, v6.0.2
  esp-thread-br/      submodule, recorded SHA
  br/                 application, derived from basic_thread_border_router
    sdkconfig.defaults           shared
    sdkconfig.defaults.esp32c5   native radio, software coex, 4 MB flash layout
  scripts/idf.sh      clean-environment idf.py wrapper
  tools/adopt.py      HA WebSocket to REST adoption (tools/ha.py: read-only HA access)
  HARDWARE.md         boards, serial paths, board revisions
  STATUS.md           verified results, limitations, decisions
c6-thread-extender/   -> l0cut15/c6-thread-extender: Matter FTD router (esp-matter submodule too)
```

### Build and flash

```bash
git submodule update --init --recursive
scripts/idf.sh install                    # once
scripts/idf.sh set-target esp32c5 build
PORT=$PORT_C5_BR scripts/idf.sh flash monitor
```

### Committed configuration

```text
CONFIG_OPENTHREAD_ENABLED=y
CONFIG_OPENTHREAD_FTD=y
CONFIG_OPENTHREAD_BORDER_ROUTER=y
CONFIG_OPENTHREAD_RADIO_NATIVE=y
CONFIG_ESP_COEX_SW_COEXIST_ENABLE=y
CONFIG_OPENTHREAD_BR_AUTO_START=n
CONFIG_OPENTHREAD_BR_START_WEB=y
CONFIG_AUTO_UPDATE_RCP=n
CONFIG_LWIP_IPV6_NUM_ADDRESSES=12
CONFIG_ESPTOOLPY_FLASHSIZE_4MB=y        # ESP32-C5HF4 has 4 MB; use esp-thread-br's partitions_4mb.csv
CONFIG_EXAMPLE_CONNECT_WIFI=y
CONFIG_EXAMPLE_WIFI_SSID=""
CONFIG_EXAMPLE_WIFI_PASSWORD=""
```

After a build, check the generated `br/sdkconfig` contains each key above, since a misspelt symbol is silently ignored.

### Provisioning order

1. Flash the BR.
2. Over the serial console, run `ot wifi connect -s <ssid> -p <psk>` and check `ot wifi state` shows `connected` (the log shows a 5 GHz channel).
3. Own network (standard): `tools/adopt.py --new-network NAME --channel N --save-tlv FILE --br http://<c5 address> --dry-run`, then with the owner's go-ahead the same with `ALLOW_NEW_NETWORK=1`. Joining the Apple network (optional): `tools/adopt.py --source ha --dry-run`, then `ALLOW_LIVE_DATASET=1 tools/adopt.py --source ha --br http://<c5 address>`.
4. Add the OTBR integration in HA (or reload an existing entry). For the own network, mark it preferred.
5. Work through the deployment checklist.

### ESP32-C6 router builds

The C6 routers (repo `c6-thread-extender`) are built on esp-matter `release/v1.6.1` with IDF v6.0.2. The base is esp-matter's `light` example built with `CONFIG_OPENTHREAD_FTD=y`, so each router is commissioned through Apple Home and receives the dataset during commissioning. They must stay on constant USB or mains power. They are the first build, to give the Apple network proper coverage from the Apple TV before the border router work starts.

- **Board (Seeed XIAO ESP32-C6):** the RF switch needs GPIO3 driven LOW (enable) and GPIO14 LOW (onboard antenna) before the radio starts.
- **Label:** `EXT-xxxx`, the last two bytes of the MAC. It is logged at boot and stored as the Matter serial number, so it shows in Apple Home and HA. The physical unit is labelled to match.
- **Status LED** (single user LED, GPIO15): fast blink = identify (from Apple Home or HA); slow blink = not commissioned; two blinks = commissioned but detached; one blink = child; solid = router or leader. The accessory's on/off hides the child and router patterns.
- Commissioning uses esp-matter test credentials (VID 0xFFF1, passcode 20202021, discriminator 3840, manual code `3497-011-2332`), compiled in and the same on every unit. Apple Home warns that the accessory is uncertified. HA's Matter Server accepts these devices only with `enable_test_net_dcl` turned on in its add-on configuration (done 2026-12-09).

## Deployment checklist

Checked by hand. There is no automated test suite. For the standard deployment (own network), steps 2-4 read: `leader`
with the new network's extended PAN ID; `c5-otbr` advertised with the new network name; HA lists the C5 under the
new network, marked preferred; a device added from HA joins it. The steps below are for joining HomeThread.

1. Wi-Fi: `ot wifi state` on the console shows `connected`, and the log shows a channel of 36 or above.
2. Thread: `GET /node/state` returns `router` or `leader` within 5 minutes, and `GET /node/ext-panid` is HomeThread's (`<ext-panid>`).
3. Discovery: `avahi-browse -rt _meshcop._udp` shows `c5-otbr` alongside the Apple border router, with the same extended PAN ID.
4. HA: after adding the OTBR integration, the Thread panel lists the C5 under HomeThread, not as a network of its own.
5. The RGB light switches and changes colour from both Apple Home and HA, and existing Matter devices keep working.

## Safety rules

- The firmware never generates a network; a new one exists only through the owner-run new-network flow (`ALLOW_NEW_NETWORK=1`). Since 2026-12-10 the house has two: the C5's own network and HomeThread.
- The C5 is given datasets only through `tools/adopt.py`: HomeThread's with `ALLOW_LIVE_DATASET=1`, any other with `ALLOW_NEW_NETWORK=1`, and never over a different network it already holds without `--replace`.
- Never send a pending dataset, a channel change or a reset to HomeThread, from the C5, a script or HA's OTBR integration.
- Secrets live only in `.env` (never committed) and NVS. `HA_TOKEN` and `WIFI_PSK` are never printed. Network keys and PSKc are shown only as their first 4 hex characters, and datasets are read only through the masking tools.
- Home Assistant is reached only through `tools/ha.py`, which is read-only: `thread/list_datasets`, `thread/get_dataset_tlv` and entity states.
- One owner-run exception: `tools/matter_commission.py` sends a single command to HA's Matter Server, `commission_with_code` with `network_only: true`, for a device that is already on the network. It cannot send any other command.

## Known limitations

- **Thread under heavy Wi-Fi load.** One RF path is time-shared. Measured on 2026-12-09 (bench network, ping through the C5 to a Thread node): 0% loss idle, 22-28% while the C5 transmitted 9 Mbit/s over Wi-Fi, 52% at Wi-Fi saturation (18.8 Mbit/s). A border router's own Wi-Fi traffic is normally a few kbit/s, so this matters only if the C5 is given other heavy Wi-Fi work. Do not run other services on it.

## Open risks and items to verify

| Item | Risk | Action |
| --- | --- | --- |
| esp-thread-br on IDF 6.0.2 | Its docs still recommend 5.5.6, though its CI builds on 6.2 | Resolved 2026-12-09 by moving to v6.0.2 (C5 build runs). If the C5 is unstable in service, compare against v5.5.6. |
| Single-radio coexistence | Espressif recommends an external RCP for the C5 because Wi-Fi and Thread time-share one RF path | See Known limitations. Do not add hardware without an owner decision |
| Apple and HA on one network | Mixed Apple and non-Apple border routers have a history of interop rough edges | Watch for devices dropping or OMR prefix churn after the C5 joins |
| TREL | Thread over the LAN could keep the floors in one partition without RF overlap, but Apple border-router support for it is unverified | A later experiment, after the C6 routers are in place. |
| Alternative firmware | ESPHome 2026.11 added a native border-router mode ([summary](https://en.soth.pl/news/esphome-esp32-thread-border-router)), and a community single-chip C5 project exists ([thredge](https://github.com/Fexiven/thredge)) | Not evaluated. The thredge page could not be read during research because of a fetch rate limit. |

### Sources

- [ESP-IDF release notes](https://release-notes.espressif.com/)
- [esp-thread-br build and run](https://docs.espressif.com/projects/esp-thread-br/en/latest/dev-guide/build_and_run.html) and [hardware platforms](https://docs.espressif.com/projects/esp-thread-br/en/latest/hardware_platforms.html)
- [esp-thread-br Home Assistant codelab](https://docs.espressif.com/projects/esp-thread-br/en/latest/codelab/home_assistant.html)
- [ESP-IDF ot\_br example README, v6.1.1](https://raw.githubusercontent.com/espressif/esp-idf/v6.1.1/examples/openthread/ot_br/README.md)
- [ESP32-C5 datasheet](https://www.mouser.com/pdfdocs/esp32-c5_ds.pdf)
- [esp-matter 1.6 component readme](https://components.espressif.com/components/espressif/esp_matter/versions/1.6.0~1/readme)
- [HA OpenThread Border Router integration](https://www.home-assistant.io/integrations/otbr/)
