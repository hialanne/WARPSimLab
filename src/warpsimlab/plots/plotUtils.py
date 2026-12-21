import tkinter as tk
import matplotlib.pyplot as plt

from time import perf_counter


TIME_PLOTTING = False


def show_interactive_plot(root, figsize, draw_plot, *args, **kwargs):
    """Create, draw, display and position a standalone interactive plot."""

    timing = TIME_PLOTTING

    if timing:
        start = perf_counter()

    fig, ax = plt.subplots(figsize=figsize)

    if timing:
        created = perf_counter()
        name = draw_plot.__name__
        stage = "drawing"

        def first_draw(event):
            elapsed = perf_counter() - start
            event.canvas.mpl_disconnect(cid)
            print(f"{name} first draw during {stage}: {elapsed * 1000:.2f} ms from start")

        cid = fig.canvas.mpl_connect("draw_event", first_draw)

    draw_plot(ax, *args, **kwargs)

    if timing:
        drawn = perf_counter()
        stage = "show"

    plt.show(block=False)

    if timing:
        shown = perf_counter()
        stage = "centering"

    center_plot_window_on_main(fig, root)

    if timing:
        end = perf_counter()
        stage = "deferred rendering"

        print(f"{name} (ms):")
        print(f"    Figure creation:    {(created - start) * 1000:9.2f}")
        print(f"    Drawing:            {(drawn - created) * 1000:9.2f}")
        print(f"    Show:               {(shown - drawn) * 1000:9.2f}")
        print(f"    Centering:          {(end - shown) * 1000:9.2f}")
        print(f"    Total plotting:     {(end - start) * 1000:9.2f}")


def center_plot_window_on_main(fig, root):
    """Center a standalone Matplotlib window over the main WARPSimLab window."""

    manager = getattr(fig.canvas, "manager", None)
    window = getattr(manager, "window", None)

    if root is None or window is None:
        return

    try:
        root.update_idletasks()
        window.update_idletasks()

        width = window.winfo_width()
        height = window.winfo_height()

        x = root.winfo_rootx() + (root.winfo_width() - width) // 2
        y = root.winfo_rooty() + (root.winfo_height() - height) // 2

        window.geometry(f'+{x}+{y}')
    except (tk.TclError, AttributeError):
        pass