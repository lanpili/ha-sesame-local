"""Config flow for SESAME Local."""

from __future__ import annotations

from typing import Any, override

import voluptuous as vol
from homeassistant.components import bluetooth
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from .connection import (
    SesameAuthenticationError,
    SesameConnectionError,
    SesameConnectionManager,
)
from .const import (
    CONF_ADDRESS,
    CONF_CONNECTION_MODE,
    CONF_DEVICE_ID,
    CONF_MODEL,
    CONF_QR_CODE,
    CONF_SECRET,
    CONF_SYNC_INTERVAL,
    CONNECTION_MODES,
    DEFAULT_CONNECTION_MODE,
    DEFAULT_SYNC_INTERVAL,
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


async def async_validate_key(hass: HomeAssistant, key: SesameKey) -> str:
    """Authenticate a temporary local session before persisting owner credentials."""
    address = await async_validate_device(hass, key)
    if address is None:
        raise SesameConnectionError("No connectable Bluetooth path is available")
    manager = SesameConnectionManager(
        hass,
        address,
        key.secret,
        name=f"SESAME {str(key.device_id)[-4:]}",
        status_callback=lambda _status, _settings: None,
        idle_disconnect_timeout=0.0,
    )
    try:
        await manager.async_sync()
    finally:
        await manager.async_close()
    return address


class SesameLocalConfigFlow(ConfigFlow, domain=DOMAIN):
    """Configure a registered SESAME using a local share QR URI."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> SesameLocalOptionsFlow:
        """Return the options flow for connection policy."""
        return SesameLocalOptionsFlow()

    async def async_step_reauth(self, _entry_data: dict[str, Any]) -> ConfigFlowResult:
        """Start replacement of rejected local owner credentials."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Validate replacement credentials requested after authentication failure."""
        return await self._async_step_update_credentials(user_input, reauth=True)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Validate a user-requested replacement share key for this device."""
        return await self._async_step_update_credentials(user_input, reauth=False)

    async def _async_step_update_credentials(
        self, user_input: dict[str, Any] | None, *, reauth: bool
    ) -> ConfigFlowResult:
        """Authenticate a same-device key before atomically replacing stored data."""
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry() if reauth else self._get_reconfigure_entry()
        if user_input is not None and CONF_QR_CODE in user_input:
            try:
                key = parse_share_uri(user_input[CONF_QR_CODE])
            except KeyFormatError:
                errors["base"] = "invalid_qr"
            else:
                if str(key.device_id) != entry.unique_id:
                    errors["base"] = "wrong_device"
                elif key.model != 5:
                    errors["base"] = "unsupported_device"
                else:
                    try:
                        address = await async_validate_key(self.hass, key)
                    except SesameAuthenticationError:
                        errors["base"] = "invalid_auth"
                    except SesameConnectionError:
                        errors["base"] = "cannot_find_device"
                    else:
                        return self.async_update_reload_and_abort(
                            entry,
                            data_updates={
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
        return self.async_show_form(
            step_id="reauth_confirm" if reauth else "reconfigure",
            data_schema=schema,
            errors=errors,
        )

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
                    try:
                        address = await async_validate_key(self.hass, key)
                    except SesameAuthenticationError:
                        errors["base"] = "invalid_auth"
                    except SesameConnectionError:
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


class SesameLocalOptionsFlow(OptionsFlowWithReload):
    """Configure the local BLE connection policy."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_CONNECTION_MODE,
                    default=self.config_entry.options.get(
                        CONF_CONNECTION_MODE, DEFAULT_CONNECTION_MODE
                    ),
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=CONNECTION_MODES,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                        translation_key="connection_mode",
                    )
                ),
                vol.Required(
                    CONF_SYNC_INTERVAL,
                    default=self.config_entry.options.get(
                        CONF_SYNC_INTERVAL, DEFAULT_SYNC_INTERVAL
                    ),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=60,
                        max=3600,
                        step=60,
                        mode=selector.NumberSelectorMode.BOX,
                        unit_of_measurement="s",
                    )
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
