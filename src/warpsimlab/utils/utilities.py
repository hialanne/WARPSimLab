# utilities.py

# utilities.py

def parse_money_strict(value, field_name="value"):
    """
    Convert a string or StringVar to a float.
    Works with plain strings, numbers, or Tkinter StringVar.
    Raises ValueError if conversion fails.
    """
    # If value is a StringVar, get the string
    if hasattr(value, "get"):
        text = value.get()
    else:
        text = str(value)  # convert plain value to string

    text = text.replace(",", "").strip()

    if text == "":
        raise ValueError(f"{field_name} cannot be empty")

    try:
        return float(text)
    except ValueError:
        raise ValueError(f"Invalid {field_name}: '{text}'")


def select_summary_years(results, husband, wife, sim_config):
    """Select operating years and headings for both summaries."""
    last = len(results["year"]) - 1
    terminal = results["terminal_year"] >= 0
    if terminal and last > 0:
        last -= 1

    # Retirement begins when all surviving household members have retired.
    retirement = last + 1
    for year in range(1, last + 1):
        if results["husband_alive"][year] and husband.age + year < husband.retire_age:
            continue
        if sim_config.second_person_enabled and results["wife_alive"][year]:
            if wife.age + year < wife.retire_age:
                continue
        retirement = year
        break

    compare = 2 < retirement < last - 1
    if compare:
        indices = [1, retirement - 1, retirement + 1, last]
    elif last <= 4:
        indices = range(1, last + 1)
    else:
        indices = [1, round(last / 3), round(2 * last / 3), last]

    headings = {}
    for index in indices:
        if index == 1:
            label = "Start\nSimulation"
        elif index == last:
            label = "End\nSimulation"
            if terminal:
                label = "Last\nOperating Year"
        elif not compare:
            label = f"Simulation\nYear {index}"
        elif index < retirement:
            label = "Year Before\nRetirement"
        else:
            label = "Year After\nRetirement"
        headings[index] = label

    return last, retirement, compare, headings