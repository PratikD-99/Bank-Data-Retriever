"""Pure functions that compare the system's rows with the gold rows."""


def _decimals(x) -> int:
    text = repr(float(x))
    if "e" in text.lower():
        return 15
    return len(text.split(".")[1].rstrip("0")) if "." in text else 0


def values_equal(system, gold) -> bool:
    """
    Compare one system value with one gold value.
    - Numbers match if they agree to 2 decimals, or if the system value is the gold value
      rounded to fewer decimals (11.1 for 11.1437). Counts must match exactly.
    - Text ignores case and surrounding spaces. None only equals None.
    """
    if system is None or gold is None:
        return system is None and gold is None
    if isinstance(system, (int, float)) and isinstance(gold, (int, float)):
        if abs(system - gold) <= 0.01:
            return True
        return abs(round(gold, _decimals(system)) - system) < 1e-9
    return str(system).strip().lower() == str(gold).strip().lower()


def row_contains(system_row, gold_row) -> bool:
    """Every value of gold_row appears in system_row (each cell used once, extra cells allowed)."""
    unused = list(range(len(system_row)))
    for g in gold_row:
        for j in unused:
            if values_equal(system_row[j], g):
                unused.remove(j)
                break
        else:
            return False
    return True


def match_rows(system_rows, gold_rows) -> bool:
    """Same number of rows; each gold row matches its own system row. Order and extra columns ignored."""
    if len(system_rows) != len(gold_rows):
        return False
    unused = list(range(len(system_rows)))
    for g in gold_rows:
        for j in unused:
            if row_contains(system_rows[j], g):
                unused.remove(j)
                break
        else:
            return False
    return True


def match_first_row(system_rows, gold_rows) -> bool:
    return bool(system_rows) and bool(gold_rows) and row_contains(system_rows[0], gold_rows[0])


def match_contains_value(system_rows, gold_rows) -> bool:
    if not gold_rows:
        return False
    cells = [c for row in system_rows for c in row]
    return all(any(values_equal(c, g) for c in cells) for g in gold_rows[0])


MATCHERS = {"rows": match_rows, "first_row": match_first_row, "contains_value": match_contains_value}


def rows_match(mode: str, system_rows, gold_rows) -> bool:
    return MATCHERS[mode](system_rows, gold_rows)


def describe_rows(rows, n: int = 3) -> str:
    extra = f" ... ({len(rows)} rows)" if len(rows) > n else ""
    return f"{rows[:n]}{extra}"
