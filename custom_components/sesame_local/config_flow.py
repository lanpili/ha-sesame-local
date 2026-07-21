"""Config flow for SESAME Local."""

from __future__ import annotations

from typing import Any, override

import voluptuous as vol
from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from .const import (
    CONF_ADDRESS,
    CONF_DEVICE_ID,
    CONF_MODEL,
    CONF_QR_CODE,
    CONF_SECRET,
    CONF_STATE_ENTITY_ID,
    DOMAIN,
    SESAME_MANUFACTURER_ID,
    SESAME_SERVICE_UUID,
)
from .protocol.advertisement import AdvertisementError, parse_manufacturer_data
from .protocol.qr import KeyFormatError, SesameKey, parse_share_uri


def _service_info_matches_key(
    service_info: bluetooth.BluetoothServiceInfoBleak, key: SesameKey
) -> bool:
    """Return whether a connectable FD81 advertisement owns the QR identity."""
    if SESAME_SERVICE_UUID not in {uuid.lower() for uuid in service_info.service_uuids}:
        return False
    data = service_info.manufacturer_data.get(SESAME_MANUFACTURER_ID)
    if data is None:
        return False
    try:
        advertisement = parse_manufacturer_data(data)
    except AdvertisementError:
        return False
    return advertisement.device_id == key.device_id and advertisement.model == key.model


async def async_validate_device(hass: HomeAssistant, key: SesameKey) -> str | None:
    """Return the current BLE address matching the stable SESAME UUID."""
    for service_info in bluetooth.async_discovered_service_info(hass, connectable=True):
        if _service_info_matches_key(service_info, key):
            return service_info.address

    try:
        service_info = await bluetooth.async_process_advertisements(
            hass,
            lambda discovered: _service_info_matches_key(discovered, key),
            {
                "connectable": True,
                "manufacturer_id": SESAME_MANUFACTURER_ID,
                "service_uuid": SESAME_SERVICE_UUID,
            },
            bluetooth.BluetoothScanningMode.ACTIVE,
            timeout=20,
        )
    except TimeoutError:
        return None
    return service_info.address if _service_info_matches_key(service_info, key) else None


class SesameLocalConfigFlow(ConfigFlow, domain=DOMAIN):
    """Configure a registered SESAME using a local share QR URI."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: Any) -> OptionsFlow:
        return SesameLocalOptionsFlow()

    @override
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                key = parse_share_uri(user_input[CONF_QR_CODE])
            except KeyFormatError:
                errors["base"] = "invalid_qr"
            else:
                if key.model != 5:
                    errors["base"] = "unsupported_device"
                else:
                    await self.async_set_unique_id(str(key.device_id))
                    self._abort_if_unique_id_configured()
                    address = await async_validate_device(self.hass, key)
                    if address is None:
                        errors["base"] = "cannot_find_device"
                    else:
                        return self.async_create_entry(
                            title="SESAME 5 Local",
                            data={
                                CONF_DEVICE_ID: str(key.device_id),
                                CONF_ADDRESS: address,
                                CONF_SECRET: key.secret.hex(),
                                CONF_MODEL: key.model,
                            },
                        )

        schema = vol.Schema(
            {
                vol.Required(CONF_QR_CODE): selector.TextSelector(
                    selector.TextSelectorConfig(
                        type=selector.TextSelectorType.PASSWORD,
                        multiline=True,
                    )
                )
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)


class SesameLocalOptionsFlow(OptionsFlow):
    """Configure an optional always-online entity as the lock-state source."""

    @override
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_STATE_ENTITY_ID,
                    default=self.config_entry.options.get(CONF_STATE_ENTITY_ID, ""),
                ): selector.EntitySelector(selector.EntitySelectorConfig(domain="lock"))
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
