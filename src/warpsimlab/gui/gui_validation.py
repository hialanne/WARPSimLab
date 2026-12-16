# gui_validation.py

import math
import tkinter as tk
import weakref


class TrackedStringVar(tk.StringVar):
    """
    Track pending edits independently of the formatted display value.

    Initial values and formatting performed through set_display_value()
    are clean. Other writes are treated as pending edits.
    """

    def __init__(self, master=None, value=None, name=None):
        super().__init__(master=master, value=value, name=name)

        self.dirty = False
        self._formatting = False
        self._edit_revision = 0

        # Avoid retaining this variable through its own Tcl callback.
        variable_ref = weakref.ref(self)

        def on_write(*_):
            variable = variable_ref()

            if variable is not None and not variable._formatting:
                variable.dirty = True
                variable._edit_revision += 1

        self.trace_add("write", on_write)


    def set_display_value(self, value):
        """
        Update the displayed value without creating a pending edit.
        """
        self._formatting = True

        try:
            self.set(value)
            self.dirty = False
        finally:
            self._formatting = False


    def schedule_display_value(self, widget, value):
        """
        Mark the edit resolved and defer formatting until Tk is idle.
        Preserve any newer edit made before the callback executes.
        """
        revision = self._edit_revision
        self.dirty = False

        def update_display():
            if self._edit_revision == revision:
                self.set_display_value(value)

        widget.winfo_toplevel().after_idle(update_display)


class GUIValidationError(ValueError):
    pass

def mark_validation_failed(widget):
    setattr(widget.winfo_toplevel(), "_warpsimlab_validation_failed", True)

def parse_finite_float(raw_value, *, allow_commas=False, allow_scientific=True,
                       minimum=None, maximum=None, allow_blank=False):
    text = str(raw_value).strip()

    if allow_commas:
        text = text.replace(",", "")

    if text == "":
        if allow_blank:
            return None
        raise GUIValidationError("Value is required.")

    if not allow_scientific and "e" in text.lower():
        raise GUIValidationError("Scientific notation is not allowed.")

    try:
        value = float(text)
    except (TypeError, ValueError) as exc:
        raise GUIValidationError("Must be a valid number.") from exc

    if not math.isfinite(value):
        raise GUIValidationError("Must be a finite number.")

    if minimum is not None and value < minimum:
        raise GUIValidationError(f"Must be at least {minimum}.")

    if maximum is not None and value > maximum:
        raise GUIValidationError(f"Must be no more than {maximum}.")

    return value


def parse_integer(raw_value, *, allow_commas=False, minimum=None, maximum=None, allow_blank=False):
    text = str(raw_value).strip()

    if allow_commas:
        text = text.replace(",", "")

    if text == "":
        if allow_blank:
            return None
        raise GUIValidationError("Value is required.")

    try:
        value = int(text)
    except (TypeError, ValueError) as exc:
        raise GUIValidationError("Must be a valid integer.") from exc

    if minimum is not None and value < minimum:
        raise GUIValidationError(f"Must be at least {minimum}.")

    if maximum is not None and value > maximum:
        raise GUIValidationError(f"Must be no more than {maximum}.")

    return value