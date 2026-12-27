"""Heuristic scam / fake-posting flags for job ads (issue #7).

These checks are deliberately simple, explainable, offline rules over the ad
text, title and company field. They never delete, hide or reject a role on
their own: the app shows the flag and reason, and the user decides.

A flag is a prompt to check carefully, not proof that a posting is a scam.
Legitimate ads can occasionally trigger a rule (for example a role genuinely
paying well above the usual range); likewise, a scam can avoid every rule here.
Nothing in this module fetches external websites or claims to verify an
employer's registration or web presence.

Patterns covered:
- payment_request: asks for an upfront/registration/training fee, bank
  details, gift cards, crypto or a deposit before work starts.
- off_platform_contact: pushes contact only via WhatsApp/Telegram or a
  personal/free webmail address instead of an employer channel.
- unrealistic_pay: pay far above the usual market for entry-level, admin,
  data-entry or no-experience work, including "$X per day/week" promises.
- vague_company: company is unnamed, a placeholder such as "Confidential",
  or the ad describes an undisclosed client without naming an employer.
- reposted_duplicate: the same ad text appears under two or more different
  company names (detected across a batch of captured ads).
"""
from __future__ import annotations

import re
from typing import Iterable

LABELS = {
    "payment_request": "Payment/bank request",
    "off_platform_contact": "Off-platform contact",
    "unrealistic_pay": "Pay far above market",
    "vague_company": "Vague/unnamed company",
    "reposted_duplicate": "Reposted under other companies",
}

_ENTRY_TITLE_WORDS = re.compile(
    r"\b(?:data entry|entry[- ]level|junior|graduate|trainee|assistant|admin(?:istrator|istration)?|"
    r"support|coordinator|clerk|typist|customer service|call centre|call center|warehouse|"
    r"packer|cleaner|caregiver|no experience)\b",
    re.I,
)
_SENIOR_TITLE_WORDS = re.compile(
    r"\b(?:senior|lead|principal|manager|head|director|chief|architect|consultant|engineer|"
    r"developer|scientist|specialist|analyst)\b",
    re.I,
)

_PAYMENT_PATTERNS = [
    re.compile(
        r"\b(?:registration|application|processing|training|starter[- ]?kit|placement|"
        r"onboarding|administration|admin)\s+fees?\b",
        re.I,
    ),
    re.compile(r"\b(?:upfront|up[- ]front)\s+(?:payment|fee|deposit|cost|money)\b", re.I),
    re.compile(
        r"\b(?:pay|send|transfer)\b.{0,40}\b(?:to (?:start|apply|secure|release|begin)|"
        r"before (?:you )?(?:start|begin|interview|work)|via (?:bank transfer|gift card|crypto|"
        r"bitcoin|western union))\b",
        re.I,
    ),
    re.compile(
        r"\b(?:send|provide|share|supply|give)\b.{0,30}\b(?:bank (?:account )?details|"
        r"bank details|ird number|tax file number|credit card|debit card)\b",
        re.I,
    ),
    re.compile(r"\b(?:gift cards?|western union|moneygram|bitcoin|crypto(?:currency)?|usdt|wire transfer)\b", re.I),
    re.compile(
        r"\b(?:purchase|buy)\b.{0,30}\b(?:equipment|laptop|software|starter kit|tools)\b"
        r".{0,40}\b(?:reimburs\w*|required|yourself|upfront|first)\b",
        re.I,
    ),
    re.compile(r"\bdeposit\b.{0,30}\b(?:required|pay|refundable fee|to secure)\b", re.I),
]
_PAYMENT_NEGATION = re.compile(r"\b(?:no|not|never|without)\s+(?:any\s+)?(?:application |registration |processing )?$", re.I)

_OFF_PLATFORM_PATTERNS = [
    re.compile(r"\b(?:whatsapp|telegram|signal app|wechat)\b", re.I),
    re.compile(
        r"\b[a-z0-9._%+-]+@(?:gmail|yahoo|hotmail|outlook|live|icloud|proton|protonmail|aol)\.[a-z.]{2,}\b",
        re.I,
    ),
    re.compile(
        r"\b(?:contact|text|message|dm|reach|call)\b.{0,30}\b(?:my|our|this)\s+"
        r"(?:mobile|personal (?:email|number|phone)|cell)\b",
        re.I,
    ),
]

_VAGUE_COMPANY_WORDS = re.compile(
    r"^(?:|unknown|n/?a|none|not specified|confidential(?: company| employer| client)?|"
    r"private(?: company)?|our client|undisclosed|unnamed)$",
    re.I,
)
_CONFIDENTIAL_TEXT = re.compile(
    r"\b(?:confidential (?:company|employer|client)|undisclosed (?:company|employer|client)|"
    r"company name withheld|our client is a (?:leading|well[- ]known|global|reputable))\b",
    re.I,
)


def _negated(text: str, start: int) -> bool:
    prefix = text[max(0, start - 30):start]
    return bool(_PAYMENT_NEGATION.search(prefix))


def _flag(code: str, reason: str, severity: str = "high") -> dict:
    return {"code": code, "label": LABELS.get(code, code), "reason": reason, "severity": severity}


def _money_amounts(text: str, unit_pattern: str) -> list[int]:
    amounts = []
    pat = re.compile(r"\$\s*([\d][\d,]*(?:\.\d+)?)\s*(?:" + unit_pattern + r")", re.I)
    for m in pat.finditer(text or ""):
        raw = m.group(1).replace(",", "")
        try:
            value = float(raw)
        except ValueError:
            continue
        amounts.append(int(value) if value.is_integer() else value)  # type: ignore[arg-type]
    return amounts  # type: ignore[return-value]


def detect_scam_flags(
    jd_text: str = "",
    title: str = "",
    company: str = "",
    location: str = "",
    source: str = "",
    salary_info: dict | None = None,
    url: str = "",
) -> dict:
    """Return heuristic flags for one job ad.

    Output: {"flags": [{code, label, reason, severity}], "reasons": [str],
             "labels": [str], "has_flags": bool, "note": str}
    """
    text = str(jd_text or "")
    t = text.lower()
    title_s = str(title or "")
    company_s = str(company or "").strip()
    flags: list[dict] = []

    # 1. Payment / bank-detail request
    for pat in _PAYMENT_PATTERNS:
        for m in pat.finditer(text):
            if _negated(text, m.start()):
                continue
            snippet = m.group(0).strip().rstrip(".,;:")
            flags.append(_flag("payment_request", f"Asks for payment/bank details before work starts (\"{snippet}\")"))
            break
        if any(f["code"] == "payment_request" for f in flags):
            break

    # 2. Off-platform contact only / personal webmail
    if _OFF_PLATFORM_PATTERNS[0].search(text):
        flags.append(_flag("off_platform_contact", "Mentions WhatsApp/Telegram/WeChat for contact instead of an employer channel"))
    else:
        m = _OFF_PLATFORM_PATTERNS[1].search(text)
        if m:
            flags.append(_flag("off_platform_contact", f"Uses a personal/free webmail contact ({m.group(0)})"))
        elif _OFF_PLATFORM_PATTERNS[2].search(text):
            flags.append(_flag("off_platform_contact", "Asks for contact on a personal mobile/number outside the employer's process"))

    # 3. Pay far above market for the role type
    entry_role = bool(_ENTRY_TITLE_WORDS.search(title_s)) or not title_s
    senior_role = bool(_SENIOR_TITLE_WORDS.search(title_s)) and not entry_role
    no_experience = bool(re.search(r"\bno (?:prior )?experience\b|\bno experience needed\b", t))
    unrealistic_reason = ""

    # Explicit day/week/month promises (common in fake ads)
    for amount in _money_amounts(text, r"(?:/|\s*per\s+)(?:day|daily)"):
        if amount >= 250 and (entry_role or no_experience or "work from home" in t):
            unrealistic_reason = f"Advertises about ${amount} per day for this type of role"
            break
    if not unrealistic_reason:
        for amount in _money_amounts(text, r"(?:/|\s*per\s+)(?:week|weekly)"):
            if amount >= 1500 and (entry_role or no_experience or "work from home" in t):
                unrealistic_reason = f"Advertises about ${amount} per week for this type of role"
                break
    if not unrealistic_reason:
        hourly = [float(a) for a in _money_amounts(text, r"(?:/|\s*per\s*)(?:hour|hr)")]
        if hourly and max(hourly) >= 120 and (entry_role or no_experience) and not senior_role:
            unrealistic_reason = f"Advertises ${max(hourly):g} per hour for this type of role"
    if not unrealistic_reason and not senior_role:
        annual_candidates = []
        if isinstance(salary_info, dict):
            for key in ("jd_low", "jd_high"):
                v = salary_info.get(key)
                try:
                    if v is not None:
                        annual_candidates.append(float(v))
                except (TypeError, ValueError):
                    pass
        # Only explicit annual numbers in text; a bare "$350" is not treated as annual.
        explicit_annual = re.findall(
            r"\$\s*([\d][\d,]{4,})(?:\s*(?:-|to)\s*\$?\s*[\d,]+)?\s*(?:per\s+(?:year|annum)|/\s*year|p\.?a\.?)",
            text,
            re.I,
        )
        for raw in explicit_annual:
            try:
                annual_candidates.append(float(raw.replace(",", "")))
            except ValueError:
                pass
        if annual_candidates and max(annual_candidates) >= 200_000 and (entry_role or no_experience):
            unrealistic_reason = f"Advertises ${max(annual_candidates):,.0f} per year for an entry-level title"
    if unrealistic_reason:
        flags.append(_flag("unrealistic_pay", unrealistic_reason))

    # 4. Vague / unnamed company
    if _VAGUE_COMPANY_WORDS.match(company_s):
        if _CONFIDENTIAL_TEXT.search(text) or not company_s:
            detail = "Company is unnamed or marked confidential"
        else:
            detail = "Company field is missing or a placeholder"
        flags.append(_flag("vague_company", f"{detail}; no verifiable employer name in the listing", severity="medium"))
    elif _CONFIDENTIAL_TEXT.search(text) and not company_s:
        flags.append(_flag("vague_company", "Ad describes an undisclosed client without naming the employer", severity="medium"))

    # De-duplicate by code keeping the first reason
    seen = set()
    unique_flags = []
    for f in flags:
        if f["code"] in seen:
            continue
        seen.add(f["code"])
        unique_flags.append(f)

    return {
        "flags": unique_flags,
        "reasons": [f["reason"] for f in unique_flags],
        "labels": [f["label"] for f in unique_flags],
        "has_flags": bool(unique_flags),
        "note": "Heuristic rules only; a flag is a prompt to verify, not proof of fraud. Never auto-deletes.",
    }


def normalized_ad_text(text: str) -> str:
    """Stable text for duplicate detection: lowercase, letters/digits only."""
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()


def detect_repost_flags(entries: Iterable[dict], min_chars: int = 80) -> dict[str, list[dict]]:
    """Flag identical ad text posted under different company names.

    ``entries`` is an iterable of dicts with optional keys: key (unique id/url),
    company, text. Returns {key: [flag dict]} using the same flag shape as
    detect_scam_flags. Only exact normalized matches (case/punctuation spacing
    ignored) are used, so legitimate similar roles are unlikely to trigger.
    """
    items = []
    for i, entry in enumerate(entries or []):
        if not isinstance(entry, dict):
            continue
        key = str(entry.get("key") or entry.get("url") or i)
        company = re.sub(r"\s+", " ", str(entry.get("company") or "").strip().lower())
        norm = normalized_ad_text(entry.get("text", ""))
        if not norm or len(norm) < min_chars:
            continue
        items.append((key, company, norm))

    groups: dict[str, list[tuple[str, str]]] = {}
    for key, company, norm in items:
        groups.setdefault(norm, []).append((key, company))

    out: dict[str, list[dict]] = {}
    for norm, members in groups.items():
        companies = {c for _, c in members if c}
        # Need at least two distinct named companies; unnamed entries are
        # covered by vague_company instead.
        if len(companies) < 2:
            continue
        for key, _company in members:
            out.setdefault(key, []).append(
                _flag(
                    "reposted_duplicate",
                    f"Identical ad text appears under {len(companies)} different company names in captured ads",
                    severity="medium",
                )
            )
    return out


def merge_repost_flags(base_flags: list[dict], repost_flags: list[dict]) -> list[dict]:
    seen = {f.get("code") for f in base_flags}
    merged = list(base_flags)
    for f in repost_flags or []:
        if f.get("code") not in seen:
            merged.append(f)
            seen.add(f.get("code"))
    return merged


def flags_summary(flags: list[dict]) -> dict:
    return {
        "flags": flags,
        "reasons": [f.get("reason", "") for f in flags],
        "labels": [f.get("label", f.get("code", "")) for f in flags],
        "has_flags": bool(flags),
    }
