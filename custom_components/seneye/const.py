"""Constants for the Seneye integration."""

DOMAIN = "seneye"

# Keep in step with manifest.json "version".
VERSION = "0.2.0"

CONF_EMAIL = "email"
CONF_PASSWORD = "password"  # noqa: S105 - config key name, not a secret

# Readings only change every 30 minutes on the device, and Seneye's
# API is rate-limited (exact limit undocumented; ~20 requests/hour is
# the community-reported figure). One device-list call every 5 minutes
# is 12/hour for all tanks together, safely under that.
DEFAULT_POLL_INTERVAL_MINUTES = 5
MIN_POLL_INTERVAL_MINUTES = 3
MAX_POLL_INTERVAL_MINUTES = 30

REQUEST_TIMEOUT = 15  # seconds; cloud API, one GET per poll
