"""Pure space-fee arithmetic. Integer cents only. No I/O, no model calls."""

QUOTABLE = {"change_menu", "conditional"}


class QuoteUnavailable(Exception):
    """The check does not support an estimate (blocked, verify or missing fee)."""


class InvalidInput(ValueError):
    """A count or contribution is not a whole, allowed value."""


def _whole(name, value, minimum=0):
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidInput(f"{name} must be a whole number.")
    if value < minimum:
        raise InvalidInput(f"{name} must be at least {minimum}.")
    return value


def quote(check, inputs):
    """check: stored decision (status, addon_rule, fee_cents, addon).
    inputs: main_count, main_cents, addon_count, addon_cents."""
    if check.get("status") not in QUOTABLE or check.get("fee_cents") is None:
        raise QuoteUnavailable("This check does not support an estimate.")

    n = _whole("main_count", inputs.get("main_count"))
    m = _whole("main_cents", inputs.get("main_cents"), minimum=1)
    count = _whole("addon_count", inputs.get("addon_count"))
    cents = _whole("addon_cents", inputs.get("addon_cents"))

    if check.get("addon"):
        if cents <= 0:
            raise InvalidInput("Enter a positive amount left per add-on.")
    elif count or cents:
        raise InvalidInput("No add-on was checked, so its count and cents must be 0.")

    fee = _whole("fee_cents", check["fee_cents"])
    a = count * cents
    b = a if check.get("addon_rule") == "allowed" else 0
    needed = (max(0, fee - b) + m - 1) // m
    return {
        "planned_cents": n * m + a - fee,
        "adjusted_cents": n * m + b - fee,
        "removed_cents": a - b,
        "needed_main": needed,
        "extra_main": max(0, needed - n),
    }


def dollars_to_cents(text):
    """Exact parse of a dollar string such as '5', '$5.00' or '1,250.5'."""
    s = str(text).strip().replace("$", "").replace(",", "")
    if not s or s.startswith("-"):
        raise InvalidInput("Enter a nonnegative dollar amount.")
    whole, _, frac = s.partition(".")
    if not whole:
        whole = "0"
    if not whole.isdigit() or (frac and not frac.isdigit()) or len(frac) > 2:
        raise InvalidInput("Enter dollars with at most two decimal places.")
    return int(whole) * 100 + int((frac + "00")[:2])
