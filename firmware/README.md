# Prebuilt firmware

Ready-to-flash images of `br/`, for deploying a C5 without setting up ESP-IDF.

**Version 1.0.0**, released as [v1.0.0](https://github.com/l0cut15/c5-otbr/releases/tag/v1.0.0). The images are
built from the source at that tag, with ESP-IDF v6.0.2 and esp-thread-br @ `14fee1d8`, using
`br/sdkconfig.defaults*` unchanged. The version comes from `br/version.txt`. The C5 logs it at boot
(`App version: 1.0.0`), and `version` at the console shows it too.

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

## Making a release

1. Change the firmware, then bump `br/version.txt` (for example `1.0.1`) and the version at the top of this file.
2. Build, regenerate the images as above, and check them: no credentials, no home details, no build-host paths
   (`strings -n 4 firmware/*.bin | grep -i /home/` finds nothing).
3. Commit the source and the images together, so the tagged commit holds both.
4. Tag and publish:

   ```bash
   git tag -a v1.0.1 -m "c5-otbr 1.0.1" && git push origin v1.0.1
   gh release create v1.0.1 firmware/c5-otbr-full.bin firmware/c5-otbr-app.bin firmware/SHA256SUMS \
       --title "c5-otbr 1.0.1" --notes "..."
   ```

The images in `firmware/` on `main` are always those of the latest release.

## Licence

The images contain this project's code (Apache-2.0) and the ESP-IDF components it links, including OpenThread,
lwIP, mbedTLS and Espressif's binary-only Wi-Fi, PHY and coexistence libraries, all under Apache-2.0 or BSD-3-Clause.
See [`NOTICE`](../NOTICE).
