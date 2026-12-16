from unittest.mock import Mock

import tkinter as tk

from src.warpsimlab.gui.gui_editors import PortfolioSimulatorGUI_EditorsMixin
from src.warpsimlab.gui.gui_guidedTutorial import GuidedTutorialController


class TutorialParent(PortfolioSimulatorGUI_EditorsMixin):
    """Use the production editor-clearing mechanism with a controllable commit result."""

    def __init__(self, root):
        self.root = root
        self.edit_frame_container = tk.Frame(root)
        self.edit_tutorial = Mock()
        self.prepare_calls = []
        self.prepare_result = True

    def prepare_gui_action(self, leaving_editor=False):
        self.prepare_calls.append(leaving_editor)
        return self.prepare_result


def _screen(parent, editors):
    """Build a step screen that opens a financial editor in the editor area."""
    def show():
        if not parent._clear_editor_frame():
            return
        editors.append(tk.Frame(parent.edit_frame_container))
    return Mock(side_effect=show)


def test_tutorial_navigation_validation_toggle_and_exit(tk_root):
    parent = TutorialParent(tk_root)
    controller = GuidedTutorialController(parent)
    first_editors, second_editors = [], []
    first, second = _screen(parent, first_editors), _screen(parent, second_editors)
    allowed = [False]
    steps = [{"title": "First", "text": "First instructions", "screen_callback": first,
              "can_advance": lambda: allowed[0], "validation_message": "Review inputs"},
             {"title": "Second", "text": "Second instructions", "screen_callback": second}]
    controller.start("Empty", [])
    assert controller.active is False
    controller.start("Guide", steps)
    assert controller.active
    assert controller.steps is not steps
    assert controller.instruction_panel.winfo_exists()
    first.assert_called_once()
    assert parent.prepare_calls == []

    controller.previous_step()
    assert controller.current_step_index == 0
    assert parent.prepare_calls == []

    # Pending edits are committed before the step requirement is checked; an unmet requirement keeps the editor.
    controller.next_step()
    assert parent.prepare_calls == [True]
    assert controller.current_step_index == 0
    assert controller.validation_message == "Review inputs"
    assert first_editors[0].winfo_exists()
    first.assert_called_once()

    allowed[0] = True
    controller.refresh_current_step()
    assert controller.validation_message == ""
    assert first.call_count == 2
    controller.next_step()
    assert controller.current_step_index == 1
    second.assert_called_once()

    # Leaving the editor area once does not repeat validation when the step screen opens its editor.
    assert parent.prepare_calls == [True, True, True]

    # Hiding and showing instructions preserves the underlying financial editor.
    editor = second_editors[0]
    controller.toggle_instructions()
    assert controller.instruction_panel is None
    assert controller.control_bar.winfo_exists()
    assert editor.winfo_exists()
    controller.toggle_instructions()
    assert controller.instruction_panel.winfo_exists()
    assert editor.winfo_exists()
    second.assert_called_once()

    # Failed validation preserves the current editor and tutorial position.
    parent.prepare_result = False
    controller.previous_step()
    controller.next_step()
    controller.exit_tutorial()
    assert controller.active
    assert controller.current_step_index == 1
    assert editor.winfo_exists()
    second.assert_called_once()
    parent.edit_tutorial.assert_not_called()
    parent.prepare_result = True

    controller.previous_step()
    assert controller.current_step_index == 0
    assert not editor.winfo_exists()
    controller.next_step()
    controller.next_step()
    assert controller.active is False
    assert controller.steps == []
    parent.edit_tutorial.assert_called_once()
    calls = first.call_count + second.call_count
    prepare_count = len(parent.prepare_calls)
    controller.next_step()
    controller.previous_step()
    controller.refresh_current_step()
    controller.toggle_instructions()
    assert first.call_count + second.call_count == calls
    assert len(parent.prepare_calls) == prepare_count
