"""General navigation checks, independent of any particular installed app."""

import asyncio
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

from sayclick.instant import match
from sayclick.live.agent import LiveAgent
from sayclick.live.resolve import match_ax, navigation_controls


def control(role, title, x=10, y=10, **extra):
    return dict(role=role, title=title, x=x, y=y, w=60, h=20, **extra)


def test_general_navigation_intents():
    assert match('open "Visual Studio Code"').text == "Visual Studio Code"
    assert match("launch Calculator").text == "Calculator"
    assert match('open "~/Documents/Project Alpha"').text == "~/Documents/Project Alpha"
    assert match("go to https://example.org").text == "https://example.org"
    assert match("open File menu") is None
    assert match("open Downloads window") is None
    assert match("open Settings and enable dark mode") is None


def test_roles_and_control_names_across_apps():
    radio = control("AXRadioButton", "Dark")
    tab = control("AXTabButton", "Dark", x=100)
    assert match_ax("Dark tab", [radio, tab])[0] == tab
    assert match_ax("Dark tab", [radio]) is None
    assert match_ax("Dark radio button", [radio, tab])[0] == radio
    menu = control("AXMenuItem", "Export")
    button = control("AXButton", "Export", x=100)
    assert match_ax("Export menu item", [menu, button])[0] == menu
    assert (
        match_ax("Volume slider", [control("AXSlider", "Volume"), control("AXButton", "Volume")])[0]["role"]
        == "AXSlider"
    )
    assert match_ax("Search field", [control("AXTextField", "Password", value="Search")]) is None
    unnamed = control("AXButton", "", help="Show sidebar")
    assert match_ax("Show sidebar button", [unnamed])[0] == unnamed
    exact = control("AXButton", "Export")
    other = control("AXButton", "Export settings", x=100)
    assert match_ax("Export button", [exact, other])[0] == exact


def test_inventory_is_bounded_and_never_returns_field_values():
    controls = [
        control("AXTextField", "Name", value="private value"),
        control("AXSecureTextField", "secret label", value="secret value"),
        control("AXButton", "Offscreen", x=999),
        control("AXButton", "Disabled", enabled=False),
        control("AXButton", "Save", layer="sheet"),
    ]
    items = navigation_controls(controls, 400, 300)
    assert items[0]["name"] == "Save"
    assert {v["name"] for v in items} == {"Save", "Name", ""}
    assert "private value" not in repr(items) and "secret" not in repr(items)
    assert len(navigation_controls([control("AXButton", str(i)) for i in range(100)], 400, 300)) == 40


def test_inspect_reports_shared_scope_and_invalidates_changed_app():
    async def run():
        frame = NS(width=400, height=300)
        session = NS(
            ring=NS(newest=lambda: frame), target_app="Notes", state={"frontmost_app": "Other app"}, mode="background"
        )
        agent = NS(
            s=session,
            act_lock=asyncio.Lock(),
            _target_frame_usable=lambda f: True,
            _ref_context=lambda f: (session.target_app,),
            resolver=NS(ax_query=AsyncMock(return_value=[control("AXButton", "New Note")])),
        )
        result = await LiveAgent.tool_inspect(agent)
        assert result["app"] == "Notes" and result["scope"] == "shared app only"
        assert result["controls"][0]["name"] == "New Note"

        async def switch():
            session.target_app = "Calendar"
            return [control("AXButton", "New Note")]

        agent.resolver.ax_query = switch
        assert not (await LiveAgent.tool_inspect(agent))["ok"]

    asyncio.run(run())
