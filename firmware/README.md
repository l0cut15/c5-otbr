# Prebuilt firmware

Ready-to-flash images of `br/`, for deploying a C5 without setting up ESP-IDF. Built from commit `8a6bc80` of this
repository with ESP-IDF v6.0.2 and esp-thread-br @ `14fee1d8`, using `br/sdkconfig.defaults*` unchanged.

| File | Flash at | Use |
| --- | --- | --- |
| `c5-otbr-full.bin` | `0x0` | New or erased C5. Bootloader, partition table, app and web UI in one image. **Wipes NVS**: Wi-Fi settings and the Thread dataset |
| `c5-otbr-app.bin` | `0x10000` | Update a deployed C5. App only; Wi-Fi settings and the Thread dataset are kept |
| `SHA256SUMS` | | Checksums of both images |

How to flash and commission: see "Quick deploy with the prebuilt image" in the main [README](../README.md).

## What is not in the images

Nothing specific to a site or a build machine:
- no Wi-Fi credentials (`CONFIG_EXAMPLE_WIFI_SSID` and `_PASSWORD` are empty; Wi-Fi is set at the console and
  stored in NVS)
- no Thread dataset or network key (loaded over REST by `tools/adopt.py` and stored in NVS)
- no build-host paths or build date: `CONFIG_APP_REPRODUCIBLE_BUILD` plus a repository-root prefix map in
  `br/CMakeLists.txt` replace them with `/IDF`, `/PROJECT` and `/REPO`

## Rebuilding the images

After a firmware change, build as in the main README, then from the repository root:

```bash
(cd br/build && ../../.venv/bin/esptool --chip esp32c5 merge-bin -o ../../firmware/c5-otbr-full.bin @flash_args)
cp br/build/c5_otbr.bin firmware/c5-otbr-app.bin
(cd firmware && sha256sum c5-otbr-full.bin c5-otbr-app.bin > SHA256SUMS)
```

Commit the source change first and build from a clean tree, so the image's embedded version is the commit hash
without `-dirty`. Update the commit named at the top of this file.

## Licence

The images contain this project's code (Apache-2.0) and the ESP-IDF components it links, including OpenThread,
lwIP, mbedTLS and Espressif's binary-only Wi-Fi, PHY and coexistence libraries, all under Apache-2.0 or BSD-3-Clause.
See [`NOTICE`](../NOTICE).
