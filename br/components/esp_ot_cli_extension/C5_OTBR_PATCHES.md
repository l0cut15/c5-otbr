# c5-otbr patches to esp_ot_cli_extension

Vendored from the component registry, `espressif/esp_ot_cli_extension` 2.0.3. The spec forbids printing
`WIFI_PSK`, and console output is captured in test logs, so:

- `wifi connect -s <ssid> -p <psk>` prints `psk: ********` instead of echoing the PSK.
- The stored-credentials query prints `Wi-Fi password: ******** (stored)` instead of the password.

Check after re-vendoring: `grep -nE 'otCliOutputFormat\(.*(psk|password)' src/*.c` must not show a `%s` with the PSK.
