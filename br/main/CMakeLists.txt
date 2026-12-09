idf_component_register(SRCS "esp_ot_br.c" "c5_boot.c" "c5_coex.c" "never_form.c"
                       INCLUDE_DIRS "."
                       EMBED_TXTFILES ${project_dir}/server_certs/ca_cert.pem
                       )

# Never form a network: route these OpenThread APIs through never_form.c for the whole image.
target_link_libraries(${COMPONENT_LIB} INTERFACE
    "-Wl,--wrap=otDatasetCreateNewNetwork"
    "-Wl,--wrap=otThreadSetEnabled"
    "-u __wrap_otDatasetCreateNewNetwork"
    "-u __wrap_otThreadSetEnabled")
