DOMAIN = "mazda_6e"
CONF_CONTROL_PIN = "control_pin"
CONF_FULL_REFRESH_INTERVAL = "full_refresh_interval"
CONF_FULL_REFRESH_INTERVAL_CHARGING = "full_refresh_interval_charging"
CONF_FULL_REFRESH_INTERVAL_PARKED = "full_refresh_interval_parked"
CONF_PARKED_GRACE_PERIOD = "parked_grace_period"
DEFAULT_PARKED_GRACE_PERIOD = 10
FULL_REFRESH_INTERVAL_KEYS = (
    CONF_FULL_REFRESH_INTERVAL,
    CONF_FULL_REFRESH_INTERVAL_CHARGING,
    CONF_FULL_REFRESH_INTERVAL_PARKED,
)
REFRESH_SETTING_KEYS = (*FULL_REFRESH_INTERVAL_KEYS, CONF_PARKED_GRACE_PERIOD)
REGION_EUROPE = "europe"
REGION_ASIA = "asia"

PUB_KEY = "MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQCRYk7lZkHwHCJo8sSoKs5UuD/Jh9j7Pv5Lnoc6wNpVcvGj1LG+a6Kyn+OoRSa0NP24MWoLd0WE+zRYJH2RFNdiXHDdHqZYcxtTsvwyMaBjI6jsizdXrbFc3oBZY4LMfr7nV66/nQB1TP7UO7fYMti3/wfHfbFG0BCgCgWeuGeRXQIDAQAB"

DEVICE_NAME = "iPhone 17 Pro"

UPDATE_INTERVAL = 15 * 60  # Full reconciliation, independent of MQTT reports.
FALLBACK_UPDATE_INTERVAL = 60


def full_refresh_intervals(options):
    """Preserve the previous single interval for newly introduced modes."""
    default = options.get(CONF_FULL_REFRESH_INTERVAL, UPDATE_INTERVAL // 60)
    return {key: options.get(key, default) for key in FULL_REFRESH_INTERVAL_KEYS}


def refresh_settings(options):
    return {
        **full_refresh_intervals(options),
        CONF_PARKED_GRACE_PERIOD: options.get(CONF_PARKED_GRACE_PERIOD, DEFAULT_PARKED_GRACE_PERIOD),
    }


BASE_EU = "https://cma-m.iov.changanauto.com.de/cma-app-gw"
BASE_ASIA = "https://cma.iov.changanauto.sg/cma-app-gw"
