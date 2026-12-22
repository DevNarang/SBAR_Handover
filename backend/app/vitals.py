"""How vitals are labelled and shown to staff.

Temperature is stored in °C (existing records and the risk thresholds use it)
and shown in °F everywhere a person reads or types it.
"""

VITAL_FIELDS = [
    ("temp", "Temp", "°F"),
    ("bp_systolic", "BP Systolic", "mmHg"),
    ("bp_diastolic", "BP Diastolic", "mmHg"),
    ("pr", "Pulse Rate", "beats/min"),
    ("rr", "Resp. Rate", "breaths/min"),
    ("spo2", "SpO₂", "%"),
    ("o2_support", "O₂ Support", ""),
]

# A °F reading sent as °C (or the reverse) falls outside this range.
TEMP_C_MIN = 25.0
TEMP_C_MAX = 45.0
O2_SUPPORT_MAX_LENGTH = 120


def c_to_f(celsius: float) -> float:
    return round(celsius * 9 / 5 + 32, 1)


def display_vitals(vitals: dict | None) -> dict[str, str]:
    """Label -> value with unit, in form order. Unrecorded vitals show as a dash."""
    vitals = vitals or {}
    shown = {}
    for key, label, unit in VITAL_FIELDS:
        value = vitals.get(key)
        if value in (None, ""):
            shown[label] = "—"
            continue
        if key == "temp":
            value = c_to_f(value)
        shown[label] = f"{value} {unit}".strip()
    return shown


def check_vitals(vitals: dict | None) -> dict | None:
    if not vitals:
        return vitals
    temp = vitals.get("temp")
    if temp is not None:
        if isinstance(temp, bool) or not isinstance(temp, (int, float)):
            raise ValueError("temp must be a number in °C")
        if not TEMP_C_MIN <= temp <= TEMP_C_MAX:
            raise ValueError(f"temp must be in °C, between {TEMP_C_MIN:g} and {TEMP_C_MAX:g}")
    support = vitals.get("o2_support")
    if support is not None:
        if not isinstance(support, str):
            raise ValueError("o2_support must be text")
        support = support.strip()
        if len(support) > O2_SUPPORT_MAX_LENGTH:
            raise ValueError(f"o2_support must be {O2_SUPPORT_MAX_LENGTH} characters or fewer")
        vitals = {**vitals, "o2_support": support or None}
    return vitals
