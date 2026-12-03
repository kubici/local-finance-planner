"""Pure monthly budget calculation. No storage, network, clock or LLM calls."""
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
import re


class EngineError(ValueError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def month(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-01", value):
        raise EngineError("INVALID_MONTH", "Month must be YYYY-MM-01")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise EngineError("INVALID_MONTH", str(exc)) from exc
    return value


def months(start, until):
    month(start)
    month(until)
    if until <= start:
        raise EngineError("INVALID_HORIZON", "End must follow start; end is exclusive")
    current = start
    result = []
    while current < until:
        result.append(current)
        year, mon = int(current[:4]), int(current[5:7])
        current = f"{year + (mon == 12):04d}-{mon % 12 + 1:02d}-01"
    return result


def money(value):
    # Inputs are nonnegative decimal strings with at most two decimal places.
    if not isinstance(value, str) or not re.fullmatch(r"\d+(\.\d{1,2})?", value):
        raise EngineError("INVALID_AMOUNT", "Use a nonnegative decimal string, at most 2 decimals")
    return Fraction(value)


def rounded_integer(value):
    sign = -1 if value < 0 else 1
    numerator, denominator = abs(value).numerator, value.denominator
    return sign * ((2 * numerator + denominator) // (2 * denominator))


def display(value):
    cents = rounded_integer(value * 100)
    return f"{'-' if cents < 0 else ''}{abs(cents)//100}.{abs(cents)%100:02d}"


def amount_result(value):
    if value is None:
        return None
    return {"exact": f"{value.numerator}/{value.denominator}", "display_eur": display(value)}


def income_ratio(person_a, person_b):
    if person_a is None or person_b is None:
        return None, "incomplete", "MISSING_RATIO_INCOME"
    if person_a < 0 or person_b < 0:
        raise EngineError("INVALID_INCOME", "Ratio income must be nonnegative")
    if person_a + person_b == 0:
        return (Fraction(1, 2), Fraction(1, 2)), "provisional_fallback", "ZERO_RATIO_INCOME"
    share = Fraction(rounded_integer(person_a / (person_a + person_b) * 20), 20)
    return (share, 1 - share), "complete", None


def split(value, allocation, ratio):
    if allocation == "person_a":
        return value, Fraction(0)
    if allocation == "person_b":
        return Fraction(0), value
    if allocation == "equal":
        return value / 2, value / 2
    if allocation == "income_ratio":
        return (None, None) if ratio is None else (value * ratio[0], value * ratio[1])
    raise EngineError("INVALID_ALLOCATION", allocation)


def balanced_display(person_a, person_b):
    """Person B rounded HALF_UP; Person A gets rounded household minus Person B."""
    if person_a is None or person_b is None:
        return None
    total_cents = rounded_integer((person_a + person_b) * 100)
    person_b_cents = rounded_integer(person_b * 100)
    return {"household": display(Fraction(total_cents, 100)),
            "person_a": display(Fraction(total_cents - person_b_cents, 100)),
            "person_b": display(Fraction(person_b_cents, 100))}


@dataclass(frozen=True)
class State:
    id: int
    position_id: str
    from_month: str
    to_month: str | None
    amount: str
    amount_basis: str
    allocation: str
    account_id: str
    included: bool
    certainty: str
    ratio_role: bool
    explicit_fields: frozenset


@dataclass(frozen=True)
class Position:
    id: str
    name: str
    kind: str
    revision: int
    states: tuple
    overrides: dict


def calculate(positions, start, until, data_revision):
    output = []
    for current in months(start, until):
        effective = []
        for position in positions:
            active = [s for s in position.states if s.from_month <= current and
                      (s.to_month is None or current < s.to_month)]
            if len(active) > 1:
                raise EngineError("INVALID_INTERVAL", position.id)
            if not active or not active[0].included:
                continue
            state = active[0]
            regular = money(state.amount) / (12 if state.amount_basis == "annual" else 1)
            override = position.overrides.get(current)
            value = money(override) if override is not None else regular
            effective.append((position, state, regular, value, override))
        ratio_income = {"person_a": None, "person_b": None}
        for position, state, _, value, _ in effective:
            if position.kind == "income" and state.ratio_role:
                person = state.allocation
                ratio_income[person] = (ratio_income[person] or Fraction(0)) + value
        ratio, ratio_status, ratio_issue = income_ratio(ratio_income["person_a"], ratio_income["person_b"])
        issues = []
        if ratio_issue:
            issues.append({"code": ratio_issue, "severity": "error",
                           "message": "50/50 is provisional" if ratio_issue == "ZERO_RATIO_INCOME"
                           else "Missing monthly ratio income is not zero"})
        totals = {scope: {kind: Fraction(0) for kind in ("income", "expense", "savings", "variable", "asset_release")}
                  for scope in ("household", "person_a", "person_b")}
        trace = []
        for position, state, regular, value, override in effective:
            person_a, person_b = split(value, state.allocation, ratio)
            kind = position.kind
            totals["household"][kind] += value
            for person, contribution in (("person_a", person_a), ("person_b", person_b)):
                previous = totals[person][kind]
                totals[person][kind] = None if previous is None or contribution is None else previous + contribution
            trace.append({"position_id": position.id, "name": position.name, "kind": kind,
                          "state_id": state.id, "position_revision": position.revision,
                          "regular_monthly": amount_result(regular), "effective_monthly": amount_result(value),
                          "override": override, "account_id": state.account_id,
                          "allocation": state.allocation, "certainty": state.certainty,
                          "shares": {"person_a": amount_result(person_a), "person_b": amount_result(person_b)}})
        for scope in totals:
            values = totals[scope]
            values["remaining"] = (None if any(v is None for v in values.values()) else
                                   values["income"] + values["asset_release"] - values["expense"] - values["savings"] - values["variable"])
        output.append({"month": current, "ratio_status": ratio_status,
                       "ratio": None if ratio is None else {"person_a": str(ratio[0]), "person_b": str(ratio[1])},
                       "completeness": "incomplete" if ratio_status == "incomplete" else ratio_status,
                       "totals": {scope: {kind: amount_result(value) for kind, value in values.items()}
                                  for scope, values in totals.items()},
                       "expense_allocation_display_eur": balanced_display(totals["person_a"]["expense"], totals["person_b"]["expense"]),
                       "issues": issues, "trace": trace})
    return {"metric": "monthly_budget", "currency": "EUR", "data_revision": data_revision,
            "horizon": {"start": start, "until_exclusive": until}, "months": output,
            "limitations": ["Not a bank cash forecast", "No annual payment dates or account balances calculated",
                            "Expense split display is not yet a per-account transfer instruction"]}
