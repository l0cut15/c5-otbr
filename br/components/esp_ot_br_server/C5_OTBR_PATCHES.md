# c5-otbr patches to esp_ot_br_server

Vendored from esp-thread-br @ 14fee1d8 (`components/esp_ot_br_server`). The border router must never
form a Thread network (spec: Dataset adoption), so every path that called
`otDatasetCreateNewNetwork()` is changed:

| Path | Upstream behaviour | Patched |
|---|---|---|
| `PUT /node/dataset/active` (REST, used by HA and `tools/adopt.py`) | with no active dataset, generates a new network and merges the body into it | with no active dataset, only a complete hex TLV is accepted (409 for JSON, 400 if incomplete). Any complete active TLV is stored verbatim (replace, not merge), so the read-back is byte-identical |
| Web GUI dataset set (`handle_ot_resource_node_set_dataset_request`) | same generate-and-merge | merges into an empty base; the result must be a complete active dataset or it is rejected (400) |
| Web GUI "Form network" (`ESP_OT_REST_API_FORM_NETWORK_PATH`) | forms a new network | route not registered (404); the handler returns `OT_ERROR_NOT_IMPLEMENTED` |

To re-vendor: copy the upstream component, re-apply the changes above, and check
`grep -rn otDatasetCreateNewNetwork br/components` prints nothing.
