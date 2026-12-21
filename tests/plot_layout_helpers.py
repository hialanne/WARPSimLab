"""Rendered-layout checks for plots that use fixed margins instead of automatic layout."""


def text_layout_problems(fig):
    """Describe visible text that is cut off by the canvas and figure-level text that covers axis text."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    problems = []
    for ax in fig.axes:
        axis_text = [ax.title, ax.xaxis.label, ax.yaxis.label]
        for axis in (ax.xaxis, ax.yaxis):
            low, high = sorted(axis.get_view_interval())
            margin = (high - low) * 1e-9
            for tick in axis.get_major_ticks():
                # Matplotlib keeps, but does not draw, ticks beyond the axis limits.
                if low - margin <= tick.get_loc() <= high + margin:
                    axis_text.append(tick.label1)
        for text in [*axis_text, *ax.texts, *fig.texts]:
            box = text.get_window_extent(renderer)
            inside = box.x0 >= 0 and box.y0 >= 0 and box.x1 <= fig.bbox.width and box.y1 <= fig.bbox.height
            if text.get_text().strip() and not inside:
                problems.append(f"clipped: {text.get_text()}")
        for subtitle in fig.texts:
            for text in axis_text:
                if text.get_text().strip() and subtitle.get_window_extent(renderer).overlaps(text.get_window_extent(renderer)):
                    problems.append(f"{subtitle.get_text()} covers {text.get_text()}")
    return problems
