# Status

**Deployed (2026-12-10).** The ESP32-C5 is the border router and leader of its own Thread network, managed by Home
Assistant over the OTBR REST API and intended as HA's preferred network. The Apple Thread network carries on
separately with its own border router. Build and commissioning steps are in `README.md`; the design is in the spec.

From 2026-12-09 to 2026-12-10 the C5 was instead a second border router on the Apple network. That was dropped:
devices went offline when they moved between the Apple and C5 border routers.

## Verified

| Check | Result |
| --- | --- |
| Build | ESP-IDF v6.0.2, esp-thread-br @ `14fee1d8`; no credential or dataset in the image; `otDatasetCreateNewNetwork` not linked |
| Never forms | Web `/form_network` returns 405; CLI `dataset init new` is refused; with NVS erased the C5 stayed idle for 10 min and enabling Thread over REST was refused |
| Own network (2026-12-10) | Fresh flash from a clean `main` build; `tools/adopt.py --new-network` dry run, then load: saved with mode 600, read-back byte-identical, `leader` in 9 s; `_meshcop._udp` advertises `c5-otbr` with the new network name |
| HA integration (2026-12-10) | Adding the OTBR integration imported the C5's own network into HA, then wrote HA's preferred network (the Apple one) into the C5, which joined it as a router. Restored with `adopt.py --tlv-file --replace` (`leader` in 25 s) after the own network was marked preferred; the C5 then stayed on it. README step 5 documents this order |
| Prebuilt image (2026-12-10) | Release v1.0.0. `firmware/c5-otbr-full.bin` flashed at 0x0 with `uvx esptool`: boots, `ot wifi connect` works, `adopt.py --tlv-file` restored the network (byte-identical, `leader` in 9 s). `c5-otbr-app.bin` at 0x10000 kept Wi-Fi and the dataset (`leader` in 12 s). Images scanned: no credentials, network data or build-host paths |
| Joining the Apple network (2026-12-09) | `tools/adopt.py` read-back is byte-identical to Home Assistant's dataset; `child` in 3 s, `router` in 40 s |
| Discovery | `_meshcop._udp` shows `c5-otbr` next to the Apple border router with the same extended PAN ID |
| Home Assistant | The OTBR integration lists the C5 under the Apple network, not as a separate network |
| Persistence | After a reset the C5 returns to router on the same dataset with no re-adoption |
| Pending datasets | A channel change sent as a pending dataset (bench network) was applied at the delay timer and the C5 stayed attached |
| Secrets | The console never prints the Wi-Fi PSK; tools mask network keys and PSKc |

## Known limitation: Wi-Fi load

The C5 time-shares one RF path between Wi-Fi and 802.15.4. Ping loss to a Thread node through the C5 (bench network):

| C5 Wi-Fi load | Thread loss |
| --- | --- |
| None | 0 % |
| 9 Mbit/s UDP transmit | 22-28 % |
| Saturated (18.8 Mbit/s) | 52 % |

Raising the 802.15.4 coexistence priority (`txrx` MIDDLE or HIGH) does not help: the always-listening Thread radio
then never yields and Wi-Fi drops off entirely. ESP-IDF's defaults (`txrx` LOW, `txrx_at` MIDDLE) are kept. A border
router's own Wi-Fi traffic is a few kbit/s, so this matters only if the C5 is given other heavy Wi-Fi work.

## Decisions

- **Single chip:** one ESP32-C5 with its own Wi-Fi and 802.15.4 radios; no external RCP.
- **Own network (2026-12-10):** the C5 leads its own network instead of joining the Apple one, because devices went
  offline when they moved between border routers. The firmware still can never form a network; the dataset is
  generated on the build host.
- **ESP-IDF v6.0.2** (from the originally planned v5.5.6): esp-thread-br builds for the C5 on 6.0.2, and IDF 6.0 has
  full C5 support.
- **5 GHz-only Wi-Fi, power save off:** keeps Wi-Fi off the 2.4 GHz band and keeps multicast (RA, mDNS) reliable.
- **4 MB flash layout** (ESP32-C5HF4): esp-thread-br's 4 MB partition table without the RCP firmware partition.
- **New-network flow (2026-12-10), now the standard deployment:** `tools/adopt.py --new-network` generates a complete dataset on the build
  host so the C5 can lead its own network; the firmware is unchanged and still never generates one. Tested against a
  simulated border router (generation, guards, save file, byte-identical read-back) and with a read-only dry run
  against the deployed C5, which correctly refused to leave the Apple network without `--replace`.
- **No automated test suite** in the final repo: deployment is checked by hand with the checklist in `README.md`.
- **Python 3.12** for host tools and builds.

## Related builds

| Repo | Build |
| --- | --- |
| [`c6-thread-extender`](https://github.com/l0cut15/c6-thread-extender) | Matter-over-Thread FTD router (ESP32-C6) that extends the Thread network's coverage |
| [`c6-rgb-light`](https://github.com/l0cut15/c6-rgb-light) | Matter-over-Thread RGB light (ESP32-C6), handy for checking the network |
