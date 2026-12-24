"""Lego block 2c, regions: which country's customers you serve.

    triagehawk run requests.csv --region IN        # or US, UK, EU, SG, AE, GLOBAL, AUTO

A region changes four things:
  ID numbers   - which national ID and tax formats are masked as personal data (Aadhaar, PAN
                 and GSTIN in India, SSN in the US, National Insurance numbers in the UK, IBANs
                 in Europe, NRIC in Singapore, Emirates ID in the UAE). Emails, phones and card
                 numbers are masked in every region.
  money        - which currency a customer's "value" is in, and the amounts that count as a mid
                 or a large customer. Lakh, crore, k and m are always read ("5 lakh" = 500000).
  dates        - whether 04/05/2026 is 4 May (day first) or 5 April (month first, US).
  regulation   - the local rules and regulators that make a request a compliance need
                 (DPDP and RBI in India, HIPAA and SOC 2 in the US, GDPR and the EU AI Act ...).

GLOBAL (the default) masks every ID format and knows every regulator, so nothing is masked
less than in 0.4. AUTO picks the region from this machine's time zone or language setting; it
reads local settings only and never uses the network. If nothing points to a region it picks
GLOBAL.
"""
from __future__ import annotations

import locale as _locale
import os
import re
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class Region:
    code: str
    name: str
    currency: str          # what a bare customer value is in
    date_order: str        # "dmy" or "mdy"
    value_mid: float       # customer value at or above this: +1 impact
    value_high: float      # at or above this: +2 impact


REGIONS = {
    "IN": Region("IN", "India", "INR", "dmy", 400_000, 4_000_000),
    "US": Region("US", "United States", "USD", "mdy", 5_000, 50_000),
    "UK": Region("UK", "United Kingdom", "GBP", "dmy", 4_000, 40_000),
    "EU": Region("EU", "Euro area", "EUR", "dmy", 4_500, 45_000),
    "SG": Region("SG", "Singapore", "SGD", "dmy", 6_500, 65_000),
    "AE": Region("AE", "United Arab Emirates", "AED", "dmy", 18_000, 180_000),
    "GLOBAL": Region("GLOBAL", "Global (all regions)", "USD", "dmy", 5_000, 50_000),
}
COUNTRIES = ("IN", "US", "UK", "EU", "SG", "AE")
ALIASES = {"GB": "UK", "INDIA": "IN", "USA": "US", "EUROPE": "EU", "EUR": "EU", "SGP": "SG", "UAE": "AE",
           "ARE": "AE", "GENERIC": "GLOBAL", "ALL": "GLOBAL", "WORLD": "GLOBAL", "OTHER": "GLOBAL"}
AUTO = "AUTO"
DEFAULT = "GLOBAL"
CHOICES = (AUTO,) + tuple(REGIONS)


class RegionError(ValueError):
    pass


# ---------------------------------------------------------------- personal data per region
# Order matters: longer formats first, so a GSTIN is masked whole before its PAN inside it,
# and an IBAN before its digits look like a card.

_COMMON = [
    ("email", r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
]
# Health data (PHI), masked in every region. A group named k is kept, so "MRN: 1234567" becomes
# "MRN: [mrn masked]". Most need a label word next to them, so ordinary product words stay.
_TITLE = r"(?:(?i:mr|mrs|ms|miss|dr)\.?\s+)"
_NAME = r"[A-Z][a-z]+(?:[ '-][A-Z][a-z]+){0,2}"
PHI = [
    ("mrn", r"(?P<k>\b(?i:mrn|medical record(?: number| no\.?| #)?|patient id|hospital (?:no|number)|uhid|ip no\.?)"
            r"\s*[:#]?\s*)(?=[A-Za-z0-9-]*\d)[A-Za-z0-9-]{4,}"),
    ("dob", r"(?P<k>\b(?i:dob|d\.o\.b\.?|date of birth|born on)\s*[:-]?\s*)\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}"),
    ("health_id", r"(?P<k>\b(?i:nhs(?: number| no\.?)?|abha(?: number| id| no\.?)?|member id|insurance id|"
                  r"policy (?:no\.?|number)|medicare (?:no\.?|number)|medicaid id)\s*[:#]?\s*)"
                  r"(?=[A-Za-z0-9 -]*\d)[A-Za-z0-9][A-Za-z0-9 -]{3,18}[A-Za-z0-9]"),
    ("patient_name", r"(?P<k>\b(?i:patient(?: name)?|pt\.?)(?:\s*[:-]\s*|\s+(?i:named|called)\s+|\s+(?=" + _TITLE + r")|\s+(?=[A-Z][a-z]+\s+[A-Z][a-z]+\b(?!\s+(?:page|screen|app|form|module|report)))(?!Portal|Record|Management|Data|Intake|Billing))"
                     + _TITLE + r"?)" + _NAME),
    ("diagnosis", r"(?P<k>\b(?:(?i:diagnosed with|suffering from|treated for|medical history of|past history of)\s+|"
                  r"(?i:dx|icd(?:-?10)?(?: code)?)\s*[:-]?\s*|(?i:diagnosis)\s*[:-]\s*))"
                  r"[A-Za-z0-9][A-Za-z0-9' .-]{1,40}?(?=\s*(?:[,;:\n!?]|\.(?:\s|$)|\band\b|\bbut\b|$))"),
]
PHI_KINDS = {k for k, _ in PHI}
_IDS = {
    "EU": [("iban", r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,4})?\b")],
    "UK": [("iban", r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,4})?\b"),
           ("nino", r"\b[A-CEGHJ-PR-TW-Z]{2} ?\d{2} ?\d{2} ?\d{2} ?[A-D]\b")],
    "IN": [("gstin", r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b"),
           ("upi", r"\b[A-Za-z0-9._-]{2,}@(?:ok[a-z]+|ybl|ibl|axl|upi|paytm|apl|yapl|icici|sbi|hdfcbank|axisbank|kotak)\b")],
    "AE": [("emirates_id", r"\b784[ -]?\d{4}[ -]?\d{7}[ -]?\d\b")],
    "SG": [("nric", r"\b[STFGM]\d{7}[A-Z]\b")],
}
_CARD = ("card", r"\b(?:\d[ -]?){13,19}\b")
_LATE_IDS = {
    "IN": [("aadhaar", r"\b\d{4}[ -]?\d{4}[ -]?\d{4}\b"), ("pan", r"\b[A-Z]{5}\d{4}[A-Z]\b")],
    "US": [("ssn", r"\b\d{3}-\d{2}-\d{4}\b")],
}
_PHONE = ("phone", r"(?<![\w])(?:\+?\d{1,3}[ -]?)?(?:\(?\d{2,5}\)?[ -]?)?\d{3,5}[ -]?\d{4,5}(?![\w])")

_PII_CACHE: dict[str, list] = {}


def pii_patterns(region=None) -> list[tuple[str, re.Pattern]]:
    """The personal-data patterns for a region, in the order they are applied."""
    code = get(region).code
    if code not in _PII_CACHE:
        codes = COUNTRIES if code == "GLOBAL" else (code,)
        pats, seen = list(_COMMON) + list(PHI), set()
        for c in codes:
            for kind, p in _IDS.get(c, []):
                if kind not in seen:
                    seen.add(kind)
                    pats.append((kind, p))
        pats.append(_CARD)
        for c in codes:
            for kind, p in _LATE_IDS.get(c, []):
                if kind not in seen:
                    seen.add(kind)
                    pats.append((kind, p))
        pats.append(_PHONE)
        _PII_CACHE[code] = [(k, re.compile(p)) for k, p in pats]
    return _PII_CACHE[code]


# ---------------------------------------------------------------- regulation per region

REGULATION = {
    "IN": ["dpdp", "dpdp act", "cert-in", "irdai", "pfrda", "uidai", "meity"],
    "US": ["hipaa", "ccpa", "cpra", "soc 2", "soc2", "glba", "finra", "occ", "ffiec", "sec filing", "pci dss"],
    "UK": ["fca", "uk gdpr", "ico", "pra", "consumer duty"],
    "EU": ["gdpr", "eu ai act", "ai act", "dora", "nis2", "eba", "psd2"],
    "SG": ["mas", "pdpa", "mas trm", "trm guidelines"],
    "AE": ["cbuae", "pdpl", "dfsa", "adgm", "vara"],
}


def regulation(region=None) -> list[str]:
    code = get(region).code
    codes = COUNTRIES if code == "GLOBAL" else (code,)
    out: list[str] = []
    for c in codes:
        out += [p for p in REGULATION[c] if p not in out]
    return out


# ---------------------------------------------------------------- money

_AMOUNT = re.compile(r"(\d+(?:[.,]\d+)*)\s*(lakhs?|lacs?|crores?|cr|k|m|mn|million|thousand)?\b", re.I)
_MULT = {"lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "crore": 1e7, "crores": 1e7, "cr": 1e7,
         "k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6}


def parse_amount(value: str, region=None) -> float | None:
    """A customer value as a number: "5 lakh", "₹4,00,000", "$50k", "1.2 crore". None if not a number."""
    v = (value or "").strip()
    m = _AMOUNT.search(v)
    if not m:
        return None
    num, unit = m.group(1), (m.group(2) or "").lower()
    if get(region).code == "EU" and re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", num):
        num = num.replace(".", "").replace(",", ".")      # 45.000,50
    elif re.fullmatch(r"\d+,\d{1,2}", num) and get(region).code == "EU":
        num = num.replace(",", ".")
    else:
        num = num.replace(",", "")
    try:
        amount = float(num)
    except ValueError:
        return None
    return amount * _MULT.get(unit, 1)


# ---------------------------------------------------------------- picking a region

_TZ = {
    "IN": ("asia/kolkata", "asia/calcutta"),
    "US": ("america/new_york", "america/chicago", "america/denver", "america/los_angeles", "america/phoenix",
           "america/anchorage", "pacific/honolulu", "us/"),
    "UK": ("europe/london", "gb"),
    "EU": ("europe/berlin", "europe/paris", "europe/madrid", "europe/rome", "europe/amsterdam", "europe/brussels",
           "europe/vienna", "europe/dublin", "europe/lisbon", "europe/helsinki", "europe/athens", "europe/warsaw",
           "europe/prague", "europe/stockholm", "europe/copenhagen", "europe/luxembourg", "europe/tallinn",
           "europe/riga", "europe/vilnius", "europe/bratislava", "europe/ljubljana", "europe/zagreb"),
    "SG": ("asia/singapore", "singapore"),
    "AE": ("asia/dubai",),
}
_TZ_ABBR = {"IST": "IN", "EST": "US", "EDT": "US", "CST": "US", "CDT": "US", "MST": "US", "MDT": "US",
            "PST": "US", "PDT": "US", "BST": "UK", "GMT": "UK", "CET": "EU", "CEST": "EU", "SGT": "SG", "GST": "AE"}
_LANG = {"en_in": "IN", "hi_in": "IN", "en_us": "US", "en_gb": "UK", "en_sg": "SG", "en_ae": "AE", "ar_ae": "AE",
         "de_de": "EU", "fr_fr": "EU", "es_es": "EU", "it_it": "EU", "nl_nl": "EU", "en_ie": "EU"}


def _zone_name() -> str:
    tz = os.environ.get("TZ", "")
    if tz:
        return tz
    try:
        link = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in link:
            return link.split("zoneinfo/", 1)[1]
    except OSError:
        pass
    return ""


def detect() -> tuple[str, str]:
    """(region code, why) from this machine's settings, without the network."""
    zone = _zone_name().lower()
    for code, names in _TZ.items():
        if zone and any(zone == n or (n.endswith("/") and zone.startswith(n)) for n in names):
            return code, f"time zone {zone}"
    abbr = (time.tzname[0] or "").upper() if time.tzname else ""
    if abbr in _TZ_ABBR:
        return _TZ_ABBR[abbr], f"time zone {abbr}"
    lang = (os.environ.get("LC_ALL") or os.environ.get("LANG") or "").split(".")[0].lower()
    if not lang:
        try:
            lang = (_locale.getlocale()[0] or "").lower()
        except (ValueError, TypeError):
            lang = ""
    if lang in _LANG:
        return _LANG[lang], f"language setting {lang}"
    return "GLOBAL", "nothing on this machine pointed to one region"


def resolve(code) -> tuple[Region, str]:
    """(region, why) for a code, an alias, AUTO or None (the default)."""
    if isinstance(code, Region):
        return code, "given"
    c = str(code or DEFAULT).strip().upper()
    c = ALIASES.get(c, c)
    if c == AUTO:
        found, why = detect()
        return REGIONS[found], f"picked automatically ({why})"
    if c not in REGIONS:
        raise RegionError(f"unknown region {code!r}; choose one of {', '.join(CHOICES)}")
    return REGIONS[c], "default" if code in (None, "") else "chosen"


def get(code=None) -> Region:
    return resolve(code)[0]
