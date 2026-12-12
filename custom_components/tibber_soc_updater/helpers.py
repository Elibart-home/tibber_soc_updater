"""Auto-resolve helpers for Tibber SOC Updater."""
from __future__ import annotations

import json
import logging
from typing import Any

from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from .const import (
    MUTATION_SET_VEHICLE_SOC,
    QUERY_GET_CONNECTED_VEHICLE,
    QUERY_HOMES,
    QUERY_MY_VEHICLES,
    QUERY_GIZMOS,
)

_LOGGER = logging.getLogger(__name__)


async def async_resolve_home(api, home_id: str | None) -> str:
    """Use the given home_id, or the only home on the account."""
    if home_id:
        return home_id
    data = await api.execute_gql(QUERY_HOMES)
    homes = [h["id"] for h in data["me"]["homes"]]
    if len(homes) == 1:
        return homes[0]
    raise ServiceValidationError(
        f"Meerdere homes gevonden, geef home_id op: {', '.join(homes)}"
    )


async def async_get_vehicles(api, home_id: str) -> list[dict[str, Any]]:
    """Geïntegreerde auto's (electricVehicles) plus handmatige auto's (myVehicles)."""
    data = await api.execute_gql(QUERY_GET_CONNECTED_VEHICLE)
    result: list[dict[str, Any]] = []
    home_found = False
    for home in data["me"]["homes"]:
        if home["id"] != home_id:
            continue
        home_found = True
        for v in home.get("electricVehicles") or []:
            result.append(
                {
                    "id": v["id"],
                    "name": v.get("shortName") or "Unknown",
                    "battery_level": (v.get("battery") or {}).get("percent"),
                    "charging": (v.get("battery") or {}).get("isCharging", False),
                    "last_seen": v.get("lastSeen"),
                    "source": "electricVehicles",
                }
            )
    if not home_found:
        raise ServiceValidationError(f"Home {home_id} niet gevonden")

    known = {v["id"] for v in result}
    try:
        mine = await api.execute_gql(QUERY_MY_VEHICLES)
        for v in (mine["me"]["myVehicles"] or {}).get("vehicles") or []:
            if v["id"] not in known:
                result.append(
                    {
                        "id": v["id"],
                        "name": v.get("title") or "Unknown",
                        "battery_level": None,
                        "charging": None,
                        "last_seen": None,
                        "source": "myVehicles",
                    }
                )
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("myVehicles niet beschikbaar: %s", err)
    return result

async def async_get_chargers(api, home_id: str) -> list[dict[str, Any]]:
    """Laders van een home, uit de gizmo-lijst van de Tibber-app."""
    data = await api.execute_gql(QUERY_GIZMOS)
    chargers: list[dict[str, Any]] = []
    for home in data["me"]["homes"]:
        if home["id"] != home_id:
            continue
        for g in home.get("gizmos") or []:
            if g.get("type") == "EV_CHARGER" and g.get("id"):
                chargers.append({"id": g["id"], "name": g.get("title") or "Lader"})
    return chargers
    
async def async_resolve_vehicle(
    api,
    home_id: str,
    vehicle_id: str | None = None,
    vehicle_name: str | None = None,
    charger_id: str | None = None,
) -> str:
    """Explicit id > name > only vehicle > preferred vehicle of the charger."""
    if vehicle_id:
        return vehicle_id

    vehicles = await async_get_vehicles(api, home_id)

    if vehicle_name:
        needle = vehicle_name.lower()
        matches = [v for v in vehicles if v["name"].lower() == needle] or [
            v for v in vehicles if needle in v["name"].lower()
        ]
        if len(matches) == 1:
            return matches[0]["id"]
        raise ServiceValidationError(
            f"Voertuig '{vehicle_name}' niet (eenduidig) gevonden. "
            f"Beschikbaar: {', '.join(v['name'] for v in vehicles)}"
        )
        
    if len(vehicles) == 1:
        return vehicles[0]["id"]

    try:
        chargers = await async_get_chargers(api, home_id)
    except HomeAssistantError:
        chargers = []
    if charger_id:
        chargers = [c for c in chargers if c["id"] == charger_id]
    preferred = {
        v["id"]
        for c in chargers
        for v in c.get("vehicles") or []
        if v.get("isPreferred")
    }
    if len(preferred) == 1:
        return preferred.pop()

    names = ", ".join(f"{v['name']} ({v['id']})" for v in vehicles)
    raise ServiceValidationError(
        f"Kan voertuig niet automatisch bepalen, geef vehicle_name of vehicle_id op. Beschikbaar: {names}"
    )


async def async_set_soc(api, vehicle_id: str, home_id: str, level: int) -> None:
    settings = [{"key": "offline.vehicle.batteryLevel", "value": int(level)}]
    try:
        await api.execute_gql(
            MUTATION_SET_VEHICLE_SOC,
            {"vehicleId": vehicle_id, "homeId": home_id, "settings": settings},
        )
    except Exception as err:  # noqa: BLE001
        raise HomeAssistantError(f"SoC instellen mislukt: {err}") from err
