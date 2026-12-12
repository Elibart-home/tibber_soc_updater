"""The Tibber SOC Updater integration."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from datetime import timedelta

import aiohttp
import async_timeout
import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import (
    ConfigEntryNotReady,
    HomeAssistantError,
    ServiceValidationError,
)
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_interval

from .const import DOMAIN, MUTATION_SET_VEHICLE_CHARGER_SETTINGS
from .helpers import (
    async_get_chargers,
    async_get_vehicles,
    async_resolve_home,
    async_resolve_vehicle,
    async_set_soc,
)

__version__ = "2.3.0"
__version_info__ = (2, 3, 0)
__all__ = ["TibberGraphAPI"]

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = []  # service-only integration

SERVICES = (
    "set_vehicle_soc",
    "get_connected_vehicle",
    "get_chargers_and_vehicles",
    "set_preferred_vehicle",
)

SOC_SCHEMA = vol.Schema(
    {
        vol.Required("battery_level"): vol.All(
            vol.Coerce(int), vol.Range(min=0, max=100)
        ),
        vol.Optional("home_id"): cv.string,
        vol.Optional("charger_id"): cv.string,
        vol.Optional("vehicle_id"): cv.string,
        vol.Optional("vehicle_name"): cv.string,
    }
)
PREFERRED_SCHEMA = vol.All(
    vol.Schema(
        {
            vol.Optional("charger_id"): cv.string,
            vol.Optional("home_id"): cv.string,
            vol.Optional("vehicle_id"): cv.string,
            vol.Optional("vehicle_name"): cv.string,
        }
    ),
    cv.has_at_least_one_key("vehicle_id", "vehicle_name"),
)
HOME_SCHEMA = vol.Schema({vol.Optional("home_id"): cv.string})

def _get_api(hass: HomeAssistant) -> TibberGraphAPI:
    apis = hass.data.get(DOMAIN) or {}
    if not apis:
        raise HomeAssistantError("Geen Tibber-account geconfigureerd")
    return next(iter(apis.values()))


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Tibber SOC Updater from a config entry."""
    session = async_get_clientsession(hass)
    api = TibberGraphAPI(session, entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD])
    try:
        await api.authenticate()
    except Exception as err:
        raise ConfigEntryNotReady(f"Tibber login mislukt: {err}") from err

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = api

    async def refresh_token(_now=None) -> None:
        try:
            await api.authenticate()
            _LOGGER.debug("Token refreshed successfully")
        except Exception as err:  # noqa: BLE001
            _LOGGER.error("Failed to refresh token: %s", err)

    entry.async_on_unload(
        async_track_time_interval(hass, refresh_token, timedelta(hours=18))
    )

    if not hass.services.has_service(DOMAIN, "set_vehicle_soc"):
        _register_services(hass)
    return True


def _register_services(hass: HomeAssistant) -> None:
    async def set_vehicle_soc(call: ServiceCall) -> dict:
        api = _get_api(hass)
        d = call.data
        home_id = await async_resolve_home(api, d.get("home_id"))
        vehicle_id = await async_resolve_vehicle(
            api, home_id, d.get("vehicle_id"), d.get("vehicle_name"), d.get("charger_id")
        )
        await async_set_soc(api, vehicle_id, home_id, d["battery_level"])
        return {
            "home_id": home_id,
            "vehicle_id": vehicle_id,
            "battery_level": d["battery_level"],
        }

    async def get_connected_vehicle(call: ServiceCall) -> dict:
        api = _get_api(hass)
        home_id = await async_resolve_home(api, call.data.get("home_id"))
        return {"home_id": home_id, "vehicles": await async_get_vehicles(api, home_id)}

    async def get_chargers_and_vehicles(call: ServiceCall) -> dict:
        api = _get_api(hass)
        home_id = await async_resolve_home(api, call.data.get("home_id"))
        return {"home_id": home_id, "chargers": await async_get_chargers(api, home_id)}

    async def set_preferred_vehicle(call: ServiceCall) -> dict:
        api = _get_api(hass)
        d = call.data
        home_id = await async_resolve_home(api, d.get("home_id"))

        charger_id = d.get("charger_id")
        if not charger_id:
            chargers = await async_get_chargers(api, home_id)
            if len(chargers) != 1:
                names = ", ".join(f"{c['name']} ({c['id']})" for c in chargers)
                raise ServiceValidationError(
                    f"Geef charger_id op. Beschikbaar: {names or 'geen laders gevonden'}"
                )
            charger_id = chargers[0]["id"]

        vehicle_id = await async_resolve_vehicle(
            api, home_id, d.get("vehicle_id"), d.get("vehicle_name"), None
        )
        try:
            await api.execute_gql(
                MUTATION_SET_VEHICLE_CHARGER_SETTINGS,
                {
                    "homeId": home_id,
                    "chargerId": charger_id,
                    "settings": [
                        {"key": "selectPreferredVehicle", "value": vehicle_id}
                    ],
                },
            )
        except Exception as err:  # noqa: BLE001
            raise HomeAssistantError(f"Voertuig wisselen mislukt: {err}") from err
        return {"charger_id": charger_id, "vehicle_id": vehicle_id}

    for name, handler, schema in (
        ("set_vehicle_soc", set_vehicle_soc, SOC_SCHEMA),
        ("get_connected_vehicle", get_connected_vehicle, HOME_SCHEMA),
        ("get_chargers_and_vehicles", get_chargers_and_vehicles, HOME_SCHEMA),
        ("set_preferred_vehicle", set_preferred_vehicle, PREFERRED_SCHEMA),
    ):
        hass.services.async_register(
            DOMAIN,
            name,
            handler,
            schema=schema,
            supports_response=SupportsResponse.OPTIONAL,
        )

async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    hass.data[DOMAIN].pop(entry.entry_id, None)
    if not hass.data[DOMAIN]:
        for name in SERVICES:
            hass.services.async_remove(DOMAIN, name)
    return True


class TibberGraphAPI:
    """Handle all communication with the Tibber GraphAPI."""

    GQL_ENDPOINT = "https://app.tibber.com/v4/gql"

    def __init__(
        self, session: aiohttp.ClientSession, username: str, password: str
    ) -> None:
        self._session = session
        self._username = username
        self._password = password
        self._token: str | None = None
        self._token_expires_at: float | None = None
        self._headers = {
            "Accept-Language": "en",
            "x-tibber-new-ui": "true",
            "User-Agent": "Tibber/25.20.0 (versionCode: 2520004Dalvik/2.1.0 (Linux; U; Android 10; Android SDK built for x86_64 Build/QSR1.211112.011))",
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json, text/plain, */*",
            "Origin": "https://app.tibber.com",
            "Referer": "https://app.tibber.com/",
        }
        self._endpoint = self.GQL_ENDPOINT
        self._login_url = "https://app.tibber.com/login.credentials"
        self._alternative_login_urls = [
            "https://app.tibber.com/login.credentials",
            "https://api.tibber.com/v1-beta/login",
            "https://api.tibber.com/v1/login",
            "https://app.tibber.com/login",
            "https://api.tibber.com/login",
        ]

    def _update_headers_for_gql(self, token: str) -> None:
        self._headers.update(
            {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {token}",
                "Accept": "application/graphql-response+json, application/json",
                "x-tibber-new-ui": "true",
            }
        )

    def _validate_token_scopes(self, token: str) -> bool:
        try:
            parts = token.split(".")
            if len(parts) != 3:
                _LOGGER.warning("Invalid JWT token format")
                return False
            payload = parts[1] + "=" * (-len(parts[1]) % 4)
            data = json.loads(base64.urlsafe_b64decode(payload))
            scopes = data.get("scopes", [])
            required = ["gw-api-write", "gw-api-read", "gw-web"]
            if not all(s in scopes for s in required):
                _LOGGER.warning(
                    "Token missing required scopes. Required: %s, Found: %s",
                    required,
                    scopes,
                )
                return False
            return True
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Failed to validate token scopes: %s", err)
            return True

    async def _try_authentication_methods(self, login_url: str) -> dict | None:
        """Try form-encoded and JSON login (aiohttp encodes the values safely)."""
        creds = {"email": self._username, "password": self._password}
        methods = [
            {"data": creds, "headers": self._headers.copy()},
            {
                "json": creds,
                "headers": {**self._headers, "Content-Type": "application/json"},
            },
        ]
        for i, method in enumerate(methods, 1):
            _LOGGER.debug("Trying authentication method %d for %s", i, login_url)
            try:
                async with async_timeout.timeout(15):
                    response = await self._session.post(login_url, **method)
                    _LOGGER.debug("Method %d response status: %s", i, response.status)
                    if response.status == 200:
                        try:
                            data = await response.json()
                            if "token" in data:
                                return data
                        except Exception as json_err:  # noqa: BLE001
                            _LOGGER.debug("Method %d JSON parse failed: %s", i, json_err)
                    else:
                        text = await response.text()
                        _LOGGER.debug("Method %d failed: %s %s", i, response.status, text[:200])
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("Method %d failed with exception: %s", i, err)
        return None

    async def _retry_with_delay(self, func, max_retries: int = 3, delay: float = 2.0):
        for attempt in range(max_retries):
            try:
                return await func()
            except Exception as err:  # noqa: BLE001
                if attempt == max_retries - 1:
                    raise
                wait = delay * (2**attempt)
                _LOGGER.debug("Attempt %d failed, retrying in %.1fs: %s", attempt + 1, wait, err)
                await asyncio.sleep(wait)

    def _store_token(self, token: str) -> None:
        if not self._validate_token_scopes(token):
            _LOGGER.warning("Token scopes validation failed, but continuing...")
        self._update_headers_for_gql(token)
        self._token = token
        self._endpoint = self.GQL_ENDPOINT
        self._token_expires_at = time.time() + 18 * 3600

    async def authenticate(self) -> None:
        """Authenticate with Tibber and get a JWT token."""

        async def _attempt():
            data = await self._try_authentication_methods(self._login_url)
            if data and "token" in data:
                self._store_token(data["token"])
                _LOGGER.debug("Authenticated with Tibber via %s", self._login_url)
                return

            _LOGGER.warning("Primary authentication failed, trying alternative endpoints...")
            for url in self._alternative_login_urls:
                if url == self._login_url:
                    continue
                data = await self._try_authentication_methods(url)
                if data and "token" in data:
                    self._login_url = url
                    self._store_token(data["token"])
                    return
            raise HomeAssistantError("Authentication failed on all endpoints")

        await self._retry_with_delay(_attempt, max_retries=3, delay=5.0)

    async def _post(self, query: str, variables: dict | None):
        return await self._session.post(
            self._endpoint,
            json={"query": query, "variables": variables or {}},
            headers=self._headers,
        )

    async def execute_gql(self, query: str, variables: dict | None = None) -> dict:
        """Execute a GraphQL query and return the `data` object."""
        if not self._token or (
            self._token_expires_at and time.time() >= self._token_expires_at
        ):
            await self.authenticate()

        _LOGGER.debug("GraphQL query: %s", query[:200])
        _LOGGER.debug("Variables: %s", variables)

        try:
            async with async_timeout.timeout(15):
                response = await self._post(query, variables)
                if response.status == 401:
                    await self.authenticate()
                    response = await self._post(query, variables)

                if response.status != 200:
                    text = await response.text()
                    _LOGGER.error("GraphQL query failed with status %s", response.status)
                    _LOGGER.error("Response text: %s", text[:500])
                    raise HomeAssistantError(
                        f"Query failed: {response.status} - {text[:300]}"
                    )

                data = await response.json()
        except asyncio.TimeoutError as err:
            raise HomeAssistantError("GraphQL query timed out") from err

        if "errors" in data:
            _LOGGER.error("GraphQL errors: %s", data["errors"])
            raise HomeAssistantError(f"Query failed: {data['errors']}")
        if "data" not in data:
            raise HomeAssistantError("No data in GraphQL response")
        return data["data"]
