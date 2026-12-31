"""Regression coverage for opening the integration's Configure form."""

import runpy
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from test_review_regressions import COMPONENT, load_definitions


class ConfigFlowStub:
    def __init_subclass__(cls, *, domain):
        super().__init_subclass__()


class OptionsFlowStub:
    @property
    def config_entry(self):
        return self._entry

    def async_show_form(self, **form):
        return form


class OptionsFlowTests(unittest.IsolatedAsyncioTestCase):
    async def test_configure_opens_with_saved_options(self):
        schema = Mock(side_effect=lambda fields: fields)
        optional = Mock(side_effect=lambda field, *, default: field)
        namespace = load_definitions(
            "config_flow.py",
            {"SolarInverterConfigFlow", "SolarInverterOptionsFlow"},
            {
                **runpy.run_path(str(COMPONENT / "const.py")),
                "config_entries": SimpleNamespace(
                    ConfigFlow=ConfigFlowStub,
                    OptionsFlow=OptionsFlowStub,
                ),
                "vol": SimpleNamespace(
                    All=Mock(), Coerce=Mock(), Optional=optional,
                    Range=Mock(), Schema=schema,
                ),
            },
        )
        entry = SimpleNamespace(options={"scan_interval": 25, "export_limit_watts": 750})
        flow = namespace["SolarInverterConfigFlow"].async_get_options_flow(entry)
        # Home Assistant attaches the config entry after constructing the flow.
        flow._entry = entry

        form = await flow.async_step_init()

        self.assertEqual(form["step_id"], "init")
        self.assertIn("export_limit_watts", form["data_schema"])
        optional.assert_any_call("scan_interval", default=25)
        optional.assert_any_call("export_limit_watts", default=750)
