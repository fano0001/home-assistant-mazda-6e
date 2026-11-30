"""Offline flow unit tests with a minimal HA facade, not HA integration tests."""
import asyncio
import base64
import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
import probatio as vol
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

ROOT = Path(__file__).parents[1] / "custom_components" / "mazda_6e"


@pytest.fixture
def module(monkeypatch):
    class Flow:
        def __init_subclass__(cls, **kwargs):
            pass
        def async_show_form(self, **kwargs):
            return {"type": "form", **kwargs}
        def async_create_entry(self, **kwargs):
            return {"type": "create_entry", **kwargs}
        def async_abort(self, **kwargs):
            return {"type": "abort", **kwargs}

    modules = {name: ModuleType(name) for name in (
        "homeassistant", "homeassistant.config_entries", "homeassistant.const", "homeassistant.data_entry_flow",
        "homeassistant.helpers", "homeassistant.helpers.aiohttp_client",
        "homeassistant.helpers.selector",
        "login_test", "login_test.api", "login_test.const",
    )}
    modules["login_test"].__path__ = [str(ROOT)]
    modules["homeassistant.config_entries"].ConfigFlow = Flow
    modules["homeassistant.config_entries"].OptionsFlowWithReload = Flow
    modules["homeassistant.data_entry_flow"].probatio = vol
    modules["homeassistant.const"].CONF_EMAIL = "email"
    modules["homeassistant.const"].CONF_PASSWORD = "password"
    modules["homeassistant.const"].CONF_REGION = "region"
    modules["homeassistant.helpers.aiohttp_client"].async_get_clientsession = lambda hass: None
    modules["login_test.const"].DOMAIN = "mazda_6e"
    modules["login_test.const"].CONF_CONTROL_PIN = "control_pin"
    modules["login_test.const"].CONF_FULL_REFRESH_INTERVAL = "full_refresh_interval"
    modules["login_test.const"].FULL_REFRESH_INTERVAL_KEYS = (
        "full_refresh_interval", "full_refresh_interval_charging", "full_refresh_interval_parked",
    )
    modules["login_test.const"].full_refresh_intervals = lambda options: {
        key: options.get(key, options.get("full_refresh_interval", 15))
        for key in modules["login_test.const"].FULL_REFRESH_INTERVAL_KEYS
    }
    modules["login_test.const"].UPDATE_INTERVAL = 900
    modules["login_test.const"].REGION_EUROPE = "europe"
    modules["login_test.const"].REGION_ASIA = "asia"
    modules["homeassistant.helpers.selector"].TextSelector = lambda config: str
    modules["homeassistant.helpers.selector"].TextSelectorConfig = lambda **kwargs: kwargs
    modules["homeassistant.helpers.selector"].TextSelectorType = SimpleNamespace(PASSWORD="password")
    modules["homeassistant.helpers.selector"].SelectSelector = lambda config: str
    modules["homeassistant.helpers.selector"].SelectSelectorConfig = lambda **kwargs: kwargs
    modules["homeassistant.helpers.selector"].NumberSelector = lambda config: vol.All(
        vol.Coerce(float), vol.Range(min=config["min"], max=config["max"]),
    )
    modules["homeassistant.helpers.selector"].NumberSelectorConfig = lambda **kwargs: kwargs
    modules["homeassistant.helpers.selector"].NumberSelectorMode = SimpleNamespace(BOX="box")
    api = SimpleNamespace(refresh="synthetic-refresh", login_email_password=AsyncMock(return_value={
        "token": "synthetic-token", "refreshToken": "synthetic-refresh", "emailVerify": True,
    }), send_device_login=AsyncMock(), verify_device_code=AsyncMock())
    modules["login_test.api"].Mazda6EApi = Mock(return_value=api)
    modules["login_test.api"].MazdaLoginError = type("MazdaLoginError", (Exception,), {})
    for name, value in modules.items():
        monkeypatch.setitem(sys.modules, name, value)
    for name in ("credential_crypto", "config_flow"):
        spec = importlib.util.spec_from_file_location("login_test." + name, ROOT / (name + ".py"))
        loaded = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, spec.name, loaded)
        spec.loader.exec_module(loaded)
    return loaded, api


def new_flow(module):
    flow = module.Mazda6eConfigFlow()
    flow.hass = SimpleNamespace(config_entries=SimpleNamespace(
        async_update_entry=Mock(), async_reload=Mock(return_value=None)), async_create_task=Mock())
    return flow


def test_plaintext_login_verification_and_unique_identity(module):
    mod, api = module
    async def run():
        flow = new_flow(mod)
        assert set(mod.STEP1_SCHEMA.schema) == {"email", "password", "control_pin", "region"}
        result = await flow.async_step_user({"email": "test@example.invalid", "password": "secret", "region": "europe"})
        assert result["step_id"] == "verify"
        args = api.login_email_password.call_args.args
        assert args[0] != "test@example.invalid" and args[1] != "secret"
        assert len(base64.b64decode(args[0])) == 256
        api.verify_device_code.side_effect = ValueError("private-detail")
        assert (await flow.async_step_verify({"verification_code": "bad"}))["errors"]
        api.verify_device_code.side_effect = None
        result = await flow.async_step_verify({"verification_code": "123456"})
        assert result["type"] == "create_entry"
        assert set(result["data"]) == {
            "token", "refresh", "email_enc", "deviceid", "control_private_key", "control_pin", "region",
        }
        assert result["data"]["control_pin"] is None
        private = serialization.load_der_private_key(
            base64.b64decode(result["data"]["control_private_key"]), None,
        )
        assert isinstance(private, rsa.RSAPrivateKey)
        other = new_flow(mod)
        await other.async_step_user({"email": "test@example.invalid", "password": "secret"})
        assert other.deviceid != flow.deviceid
    asyncio.run(run())


def test_refresh_interval_options_validate_and_preserve_existing_options(module):
    mod, _ = module

    async def run():
        flow = mod.Mazda6eConfigFlow.async_get_options_flow(None)
        flow.config_entry = SimpleNamespace(options={"other_option": "keep"})
        form = await flow.async_step_init()
        schema = form["data_schema"]
        assert schema({}) == {
            "full_refresh_interval": 15.0, "full_refresh_interval_charging": 15.0,
            "full_refresh_interval_parked": 15.0,
        }
        for value in (1, 1440):
            user_input = schema({key: value for key in mod.FULL_REFRESH_INTERVAL_KEYS})
            result = await flow.async_step_init(user_input)
            assert result["data"] == {**{key: value for key in mod.FULL_REFRESH_INTERVAL_KEYS}, "other_option": "keep"}
        for value in (0, 1441):
            with pytest.raises(vol.Invalid):
                schema({"full_refresh_interval": value})
        for key in mod.FULL_REFRESH_INTERVAL_KEYS:
            result = await flow.async_step_init(schema({key: 1.5}))
            assert result["errors"] == {"base": "interval_whole_minutes"}
        flow.config_entry.options["full_refresh_interval"] = 5
        schema = (await flow.async_step_init())["data_schema"]
        assert schema({}) == {
            key: 5.0 for key in mod.FULL_REFRESH_INTERVAL_KEYS
        }
        intervals = {
            "full_refresh_interval": 1, "full_refresh_interval_charging": 10,
            "full_refresh_interval_parked": 1440,
        }
        result = await flow.async_step_init(schema(intervals))
        assert result["data"] == {**intervals, "other_option": "keep"}

    asyncio.run(run())


def test_flow_schemas_use_home_assistant_serializer(module):
    mod, _ = module
    assert vol.to_field_list(mod.STEP3_SCHEMA)[0]["name"] == "verification_code"


def test_legacy_home_assistant_uses_voluptuous(module, monkeypatch):
    mod, _ = module
    import voluptuous

    monkeypatch.delattr(sys.modules["homeassistant.data_entry_flow"], "probatio")
    spec = importlib.util.spec_from_file_location("login_test.legacy_config_flow", ROOT / "config_flow.py")
    legacy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(legacy)
    assert legacy.vol is voluptuous
    assert legacy.STEP3_SCHEMA({"verification_code": "123456"}) == {"verification_code": "123456"}


def test_reconfigure_adds_control_pin_and_key(module):
    mod, api = module
    async def run():
        flow = new_flow(mod)
        entry = SimpleNamespace(data={"deviceid": "existing-device"}, options={}, entry_id="entry")
        flow.context = {"entry_id": "entry"}
        flow.hass.config_entries.async_get_entry = Mock(return_value=entry)
        form = await flow.async_step_reconfigure()
        assert form["step_id"] == "reconfigure"
        user_input = form["data_schema"]({
            "email": "test@example.invalid", "password": "secret", "control_pin": "123",
        })
        assert user_input["region"] == "europe"
        assert user_input["full_refresh_interval"] == 15
        invalid = await flow.async_step_reconfigure(user_input)
        assert invalid["errors"] == {"control_pin": "invalid_control_pin"}
        api.login_email_password.return_value["emailVerify"] = False
        result = await flow.async_step_reconfigure(form["data_schema"]({
            "email": "test@example.invalid", "password": "secret", "control_pin": "123456",
        }))
        assert result["reason"] == "reconfigure_successful"
        data = flow.hass.config_entries.async_update_entry.call_args.kwargs["data"]
        assert data["control_pin"] == "123456"
        assert data["control_private_key"]
        assert data["deviceid"] == "existing-device"
        assert flow.hass.config_entries.async_update_entry.call_args.kwargs["options"] == {
            key: 15 for key in mod.FULL_REFRESH_INTERVAL_KEYS
        }
    asyncio.run(run())


def test_reconfigure_retains_and_updates_region_and_interval_after_verification(module):
    mod, api = module

    async def run():
        flow = new_flow(mod)
        entry = SimpleNamespace(
            data={"deviceid": "existing-device", "region": "asia"},
            options={"full_refresh_interval": 5, "other_option": "keep"},
            entry_id="entry",
        )
        flow.context = {"entry_id": "entry"}
        flow.hass.config_entries.async_get_entry = Mock(return_value=entry)
        form = await flow.async_step_reconfigure()
        schema = form["data_schema"]
        credentials = {
            "email": "test@example.invalid", "password": "secret", "control_pin": "123456",
        }
        defaults = schema(credentials)
        assert defaults["region"] == "asia"
        assert all(defaults[key] == 5 for key in mod.FULL_REFRESH_INTERVAL_KEYS)
        with pytest.raises(vol.Invalid):
            schema({})
        for value in (0, 1441):
            with pytest.raises(vol.Invalid):
                schema({**credentials, "full_refresh_interval": value})
        invalid = await flow.async_step_reconfigure(schema({
            **credentials, "region": "europe", "full_refresh_interval": 1.5,
        }))
        assert invalid["errors"] == {"base": "interval_whole_minutes"}
        flow.hass.config_entries.async_update_entry.assert_not_called()
        retry = invalid["data_schema"](credentials)
        assert retry["region"] == "europe"
        assert retry["full_refresh_interval"] == 5

        result = await flow.async_step_reconfigure(schema({
            **credentials, "region": "europe", "full_refresh_interval": 1,
            "full_refresh_interval_charging": 10, "full_refresh_interval_parked": 30,
        }))
        assert result["step_id"] == "verify"
        flow.hass.config_entries.async_update_entry.assert_not_called()
        api.verify_device_code.side_effect = ValueError("invalid code")
        assert (await flow.async_step_verify({"verification_code": "bad"}))["errors"]
        flow.hass.config_entries.async_update_entry.assert_not_called()
        api.verify_device_code.side_effect = None
        result = await flow.async_step_verify({"verification_code": "123456"})
        assert result["reason"] == "reconfigure_successful"
        update = flow.hass.config_entries.async_update_entry.call_args.kwargs
        assert update["data"]["region"] == "europe"
        assert update["options"] == {
            "full_refresh_interval": 1, "full_refresh_interval_charging": 10,
            "full_refresh_interval_parked": 30, "other_option": "keep",
        }
        assert "email" not in update["data"] and "password" not in update["data"]

    asyncio.run(run())


def test_reauth_keeps_identity_and_retry_step(module, caplog):
    mod, api = module
    async def run():
        flow = new_flow(mod)
        entry = SimpleNamespace(data={"deviceid": "existing-device"}, entry_id="entry")
        flow.context = {"entry_id": "entry"}
        flow.hass.config_entries.async_get_entry = Mock(return_value=entry)
        assert (await flow.async_step_reauth())["step_id"] == "reauth_confirm"
        api.login_email_password.side_effect = ValueError("private-detail")
        user_input = {"email": "test@example.invalid", "password": "secret"}
        result = await flow.async_step_reauth_confirm(user_input)
        assert result["step_id"] == "reauth_confirm"
        assert flow.deviceid == "existing-device"
        api.login_email_password.side_effect = None
        api.login_email_password.return_value["emailVerify"] = False
        result = await flow.async_step_reauth_confirm(user_input)
        assert result["reason"] == "reauth_successful"
        assert flow.hass.config_entries.async_update_entry.call_args.kwargs["data"]["deviceid"] == "existing-device"
        api.send_device_login.assert_not_called()
        assert "private-detail" not in caplog.text
    asyncio.run(run())


def test_crypto_unicode_and_chunking(module):
    import hashlib
    crypto = sys.modules["login_test.credential_crypto"]
    assert hashlib.sha256(base64.b64decode(crypto.SERVER_PUBLIC_KEY)).hexdigest() == "41c4d777606e1a1185cb2a7604b161853b45406f912bc78551f9fb9c0eb7f1f4"
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = base64.b64encode(private.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode()
    value = "a" * 244 + "\u00f8" + "\U0001f511" * 70
    encoded = crypto.encrypt_credential(value, public)
    raw = base64.b64decode(encoded)
    assert base64.encodebytes(raw).decode() == encoded
    assert b"".join(private.decrypt(raw[i:i+256], padding.PKCS1v15()) for i in range(0, len(raw), 256)) == value.encode()

    public_b64, private_b64 = crypto.generate_control_key_pair()
    control_public = serialization.load_der_public_key(base64.b64decode(public_b64))
    serial = "0123456789abcdef0123456789abcdef"
    encrypted_serial = base64.encodebytes(
        control_public.encrypt(serial.encode(), padding.PKCS1v15())
    ).decode()
    assert crypto.decrypt_control_serial(encrypted_serial, private_b64) == serial
    signature = crypto.sign_door_control(
        False, "test-token", serial, 123, private_b64,
    )
    control_public.verify(
        base64.b64decode(signature),
        f"open=false&rcToken=test-token&seriralNo={serial}&vehicleId=123".encode(),
        padding.PKCS1v15(), hashes.SHA256(),
    )
