"""The Tools fold's extension buttons say what they open in plain words
(workspace sweep, pass 2): Database -> Browse, Usage -> Pacing, Workflow ->
Where time goes. The command ids and tooltips stay as they were."""

from backend.web.addons.dbclient import DbClientAddon
from backend.web.addons.optimizer import OptimizerAddon
from backend.web.addons.workflow import WorkflowAddon


def _button(addon_cls):
    spec = addon_cls().extension()
    assert len(spec.buttons) == 1
    return spec.bar_label, spec.buttons[0]


def test_tools_buttons_use_plain_words():
    words = {
        bar: (b.label, b.command)
        for bar, b in map(_button, (DbClientAddon, OptimizerAddon, WorkflowAddon))
    }
    assert words == {
        "Database": ("Browse", "dbclient.explorer"),
        "Usage": ("Pacing", "optimizer.open"),
        "Workflow": ("Where time goes", "workflow.open"),
    }


def test_every_button_keeps_a_tooltip():
    for cls in (DbClientAddon, OptimizerAddon, WorkflowAddon):
        _, b = _button(cls)
        assert b.title and len(b.title) > 10
