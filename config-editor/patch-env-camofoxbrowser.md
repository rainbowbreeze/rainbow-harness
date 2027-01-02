---
edit_id: patch-env-camofoxbrowser
filename: .env
---

# Camofox browser access - remember to configure also config.yaml
CAMOFOX_URL=http://camofox-browser:9377
# Use by some cronjon that access directly to Camofox. They need to use a different env var because $CAMOFOX_URL is not passed by security
CRON_CAMOFOX_URL=http://camofox-browser:9377
# Needed to use camofox to access locally hosted services (on the same host machine)
CAMOFOX_REWRITE_LOOPBACK_URLS=true
CAMOFOX_LOOPBACK_HOST_ALIAS=host.docker.internal
