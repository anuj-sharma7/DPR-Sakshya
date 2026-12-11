"""Chainage parsing, unit conversion, number formatting, and context-aware synonym normalisation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class ChainageResult:
    """Result of parsing a chainage string."""

    metres: Optional[float]
    formatted: Optional[str]
    is_valid: bool
    is_anomalous: bool = False
    anomaly_reason: str = ""
    raw_text: str = ""


_CHAINAGE_PLUS_RE = re.compile(
    r"^\s*(?:ch\.?|km\.?|chainage)?\s*[:\-]?\s*(-?\d+)\s*\+\s*(\d+(?:\.\d+)?)\s*(?:km)?\s*$",
    re.IGNORECASE,
)
_CHAINAGE_DEC_RE = re.compile(
    r"^\s*(?:ch\.?|km\.?|chainage)\s*[:\-]?\s*(-?\d+)\.(\d{1,3})\s*(?:km)?\s*$",
    re.IGNORECASE,
)
_PLAIN_DEC_KM_RE = re.compile(r"^\s*(-?\d+)\.(\d{3})\s*$")
_PLAIN_INT_M_RE = re.compile(r"^\s*(\d{4,7})\s*$")


def format_chainage(metres: float) -> str:
    """Format metres back into canonical km+m notation (e.g. 120620 -> '120+620')."""
    sign = "-" if metres < 0 else ""
    abs_m = abs(metres)
    km = int(abs_m // 1000)
    rem = abs_m - km * 1000
    if abs(rem - round(rem)) < 1e-6:
        return f"{sign}{km}+{int(round(rem)):03d}"
    return f"{sign}{km}+{rem:06.2f}"


def parse_chainage(raw: str | int | float | None, allow_plain_decimal: bool = True) -> ChainageResult:
    """Parse chainage formats: 120+620, 120.620, km 120.620, Ch. 120+620.

    Flags malformed chainage notation (e.g. metres >= 1000 in km+m format,
    double plus, or unparseable text) with is_anomalous=True.
    """
    if raw is None:
        return ChainageResult(None, None, False, False, "Empty chainage", "")

    text = str(raw).strip()
    if not text or text in {"-", "—", "NA", "N/A", "nil", "Nil"}:
        return ChainageResult(None, None, False, False, "Blank chainage", text)

    # Remove Indian commas if any
    cleaned = text.replace(",", "")

    # Check for obvious malformed double-plus or wrong separator like 120++620 or 120+620m
    if "++" in cleaned or "+-" in cleaned:
        return ChainageResult(
            None, None, False, True, f"Malformed chainage separator in '{text}'", text
        )

    m_plus = _CHAINAGE_PLUS_RE.match(cleaned)
    if m_plus:
        km = int(m_plus.group(1))
        m_part = float(m_plus.group(2))
        anomalous = False
        reason = ""
        if m_part >= 1000:
            anomalous = True
            reason = f"Metres part >= 1000 in '{text}' (expected 000-999)"
        elif len(m_plus.group(2).split(".")[0]) != 3:
            anomalous = True
            reason = f"Non-3-digit metres part in '{text}' (expected km+mmm)"
        sign = -1 if km < 0 else 1
        total_m = sign * (abs(km) * 1000.0 + m_part)
        return ChainageResult(
            metres=total_m,
            formatted=format_chainage(total_m),
            is_valid=True,
            is_anomalous=anomalous,
            anomaly_reason=reason,
            raw_text=text,
        )

    m_dec = _CHAINAGE_DEC_RE.match(cleaned)
    if m_dec:
        km = int(m_dec.group(1))
        frac_str = m_dec.group(2).ljust(3, "0")
        m_part = int(frac_str)
        sign = -1 if km < 0 else 1
        total_m = sign * (abs(km) * 1000.0 + m_part)
        return ChainageResult(
            metres=total_m,
            formatted=format_chainage(total_m),
            is_valid=True,
            is_anomalous=False,
            raw_text=text,
        )

    if allow_plain_decimal:
        m_plain = _PLAIN_DEC_KM_RE.match(cleaned)
        if m_plain:
            km = int(m_plain.group(1))
            m_part = int(m_plain.group(2))
            sign = -1 if km < 0 else 1
            total_m = sign * (abs(km) * 1000.0 + m_part)
            return ChainageResult(
                metres=total_m,
                formatted=format_chainage(total_m),
                is_valid=True,
                is_anomalous=False,
                raw_text=text,
            )

    return ChainageResult(
        None,
        None,
        False,
        True,
        f"Unrecognised chainage format '{text}'",
        text,
    )


def segment_span(from_m: float, to_m: float) -> float:
    """Return segment span (To - From) in metres."""
    return to_m - from_m


def parse_indian_number(raw: str | int | float | None) -> Optional[float]:
    """Parse a number possibly formatted with Indian commas (e.g. '1,25,000.50')."""
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    text = str(raw).strip()
    if not text:
        return None
    cleaned = text.replace(",", "").replace(" ", "")
    m = re.match(r"^(-?\d+(?:\.\d+)?)$", cleaned)
    if m:
        return float(m.group(1))
    return None


@dataclass(frozen=True)
class UnitValue:
    """Numeric value normalised to base unit with original unit metadata."""

    value_in_base: Optional[float]
    base_unit: str
    original_unit: str
    raw_text: str


_LENGTH_UNIT_RE = re.compile(
    r"^\s*(-?\d[\d,]*(?:\.\d+)?)\s*(mm|cm|m|mtr|mtrs|meter|meters|metre|metres|km|kms|kilometer|kilometers)?\s*$",
    re.IGNORECASE,
)


def parse_length_to_metres(
    raw: str | int | float | None, default_unit: str = "m"
) -> UnitValue:
    """Parse a length/dimension string and convert to metres."""
    if raw is None:
        return UnitValue(None, "m", "", "")
    if isinstance(raw, (int, float)):
        val = float(raw)
        factor = _unit_to_metres_factor(default_unit)
        return UnitValue(val * factor, "m", default_unit, str(raw))

    text = str(raw).strip()
    if not text or text in {"-", "—", "NA", "N/A"}:
        return UnitValue(None, "m", "", text)

    m = _LENGTH_UNIT_RE.match(text)
    if not m:
        return UnitValue(None, "m", "", text)

    num = parse_indian_number(m.group(1))
    if num is None:
        return UnitValue(None, "m", "", text)

    unit_raw = (m.group(2) or default_unit).lower()
    norm_unit = _normalise_unit_token(unit_raw)
    factor = _unit_to_metres_factor(norm_unit)
    return UnitValue(num * factor, "m", norm_unit, text)


def parse_thickness_to_mm(
    raw: str | int | float | None, default_unit: str = "mm"
) -> UnitValue:
    """Parse a pavement thickness string and convert to millimetres."""
    uv = parse_length_to_metres(raw, default_unit=default_unit)
    if uv.value_in_base is None:
        return UnitValue(None, "mm", uv.original_unit, uv.raw_text)
    return UnitValue(uv.value_in_base * 1000.0, "mm", uv.original_unit, uv.raw_text)


def _normalise_unit_token(unit: str) -> str:
    u = unit.lower().strip()
    if u in {"mm"}:
        return "mm"
    if u in {"cm"}:
        return "cm"
    if u in {"m", "mtr", "mtrs", "meter", "meters", "metre", "metres"}:
        return "m"
    if u in {"km", "kms", "kilometer", "kilometers", "kilometre", "kilometres"}:
        return "km"
    return u


def _unit_to_metres_factor(unit: str) -> float:
    u = _normalise_unit_token(unit)
    return {
        "mm": 0.001,
        "cm": 0.01,
        "m": 1.0,
        "km": 1000.0,
    }.get(u, 1.0)


_STRUCTURE_SYNONYMS: dict[str, str] = {
    "box culvert": "Box Culvert",
    "bc": "Box Culvert",
    "box-culvert": "Box Culvert",
    "pipe culvert": "Pipe Culvert",
    "hpc": "Pipe Culvert",
    "pc": "Pipe Culvert",
    "hume pipe culvert": "Pipe Culvert",
    "slab culvert": "Slab Culvert",
    "sc": "Slab Culvert",
    "minor bridge": "Minor Bridge",
    "mnb": "Minor Bridge",
    "major bridge": "Major Bridge",
    "mjb": "Major Bridge",
    "vehicular underpass": "Vehicular Underpass",
    "vup": "Vehicular Underpass",
    "light vehicular underpass": "Light Vehicular Underpass",
    "lvup": "Light Vehicular Underpass",
    "small vehicular underpass": "Small Vehicular Underpass",
    "svup": "Small Vehicular Underpass",
    "pedestrian underpass": "Pedestrian Underpass",
    "pup": "Pedestrian Underpass",
    "cattle underpass": "Cattle Underpass",
    "cup": "Cattle Underpass",
    "road over bridge": "Road Over Bridge",
    "rob": "Road Over Bridge",
    "rail over bridge": "Road Over Bridge",
    "flyover": "Flyover",
    "fo": "Flyover",
    "bus shelter": "Bus Shelter",
    "bus bay": "Bus Shelter",
    "bus bay & shelter": "Bus Shelter",
}

_PAVEMENT_SYNONYMS: dict[str, str] = {
    "bc": "Bituminous Concrete",
    "bituminous concrete": "Bituminous Concrete",
    "dbm": "Dense Bituminous Macadam",
    "dense bituminous macadam": "Dense Bituminous Macadam",
    "wmm": "Wet Mix Macadam",
    "wet mix macadam": "Wet Mix Macadam",
    "gsb": "Granular Sub-Base",
    "granular sub-base": "Granular Sub-Base",
    "granular subbase": "Granular Sub-Base",
    "sma": "Stone Matrix Asphalt",
    "stone matrix asphalt": "Stone Matrix Asphalt",
    "pqc": "Pavement Quality Concrete",
    "pavement quality concrete": "Pavement Quality Concrete",
    "dlc": "Dry Lean Concrete",
    "dry lean concrete": "Dry Lean Concrete",
}


def normalise_term(raw: str | None, context: str = "structure") -> str:
    """Normalise structure or pavement terminology with explicit context.

    Important: 'BC' means 'Box Culvert' in structure context and
    'Bituminous Concrete' in pavement context. Never resolve blindly.
    """
    if not raw:
        return ""
    cleaned = re.sub(r"\s+", " ", str(raw).strip())
    key = cleaned.lower()
    if context == "pavement":
        return _PAVEMENT_SYNONYMS.get(key, cleaned)
    if context == "structure":
        return _STRUCTURE_SYNONYMS.get(key, cleaned)
    return cleaned
