"""Every tool this repo adds names its group in Talk's tools menu."""

from __future__ import annotations

from background import plugin


def test_every_tool_pronis_adds_says_where_the_tools_menu_files_it() -> None:
    """A tool without `group` falls back to its category, a word for the engine ("system")."""
    from openjarvis.tools._stubs import BaseTool

    from background import bluetooth_tool, myst, setup_log_tool

    tools = {cls for module in (plugin, myst, bluetooth_tool, setup_log_tool) for cls in vars(module).values()
             if isinstance(cls, type) and issubclass(cls, BaseTool) and cls.__module__ == module.__name__
             and "tool_id" in vars(cls)}
    assert len(tools) >= 14
    assert {cls.tool_id for cls in tools if not cls.group} == set()
