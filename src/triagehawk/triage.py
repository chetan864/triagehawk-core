"""Lego blocks 3 to 6: problem and KPI, sort (routine or creative), same-ask grouping, priority.

    request -> problem + KPI -> lane (routine / creative) -> route -> impact / effort -> priority

Rules only. The request text is read as data: nothing in it can change a rule, a lane or a
priority, so an injection inside a customer mail cannot move it up the list.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from . import guard
from .intake import Request
from .rules import expert_kinds, hits, kind_order

ROUTES = {
    "automate": "Automate: a script or a self-serve page",
    "ai": "AI drafts the answer, a person checks it",
    "engineers": "Engineers build or fix it",
    "users": "Talk to users first, the problem is not clear yet",
    "experts": "A qualified person decides: safety or regulated work",
    "review": "Held for a person: the request looks like an attack",
    "skip": "Not a request: a thank-you, auto-reply, forward or offer; nothing to build",
}

# Questions to ask before building, for asks whose problem is not clear yet ("understand the why first")
QUESTIONS = {
    "default": ["What were you trying to do when this came up?", "How do you handle it today, and what does that cost you?",
                "How will we know it is fixed: which number should move?"],
    "feature": ["What problem would this feature solve for you?", "How often does that problem come up?",
                "What do you do today instead?"],
    "integration": ["Which tool, and what should move between them?", "Who uses the result on the other side?",
                    "How often would it run?"],
    "experiment": ["Which step fails or varies most?", "How many runs or samples does it affect each month?",
                   "What result would count as success?"],
    "equipment": ["Which instrument, and how many hours a week is it down or booked out?",
                  "Who waits on it, and what does waiting delay?", "Is there a maintenance or calibration record?"],
    "protocol": ["Which step is unclear or skipped?", "How many deviations or redos has it caused?",
                 "Who owns the protocol today?"],
    "design": ["Which drawing or part keeps changing?", "How many hours of rework has it taken?",
               "What decision upstream would stop the changes?"],
    "data": ["Which result could not be found or repeated?", "Where does the data live today?",
             "How long does finding it take?"],
}


@dataclass
class Triaged:
    id: str
    source: str
    customer: str
    text: str
    product: str              # a Hawk name, or "Unsure"
    kind: str                 # compliance | bug | ... | other
    kind_label: str
    problem: str
    kpi: str
    baseline: str             # a number found in the request, e.g. "3 hours", or ""
    lane: str                 # routine | creative | held (security)
    route: str                # automate | ai | engineers | users
    impact: int               # 1..10
    effort: int               # 1, 3 or 8
    score: float              # impact / effort * 10
    label: str                # P1 | P2 | P3
    confidence: str           # high | low
    reasons: list = field(default_factory=list)
    security: list = field(default_factory=list)
    same_as: list = field(default_factory=list)   # ids of the same ask
    demand: int = 1                               # how many requests make the same ask
    ai: dict = field(default_factory=dict)        # what the opt-in AI assist suggested
    rank: int = 0
    base_impact: int = 1                          # impact before the same-ask bonus
    date: str = ""                                # when it came in, as given in the file
    severity: int = 1                             # 1 (cosmetic) to 5 (safety, legal, security)
    reach: str = "some"                           # some | many (says all users, or many votes)
    votes: int = 0
    goals: list = field(default_factory=list)     # names of your goals this request serves
    at_risk: bool = False                         # the customer may leave
    decision: str = ""                            # your own call from the file, never changed
    questions: list = field(default_factory=list) # what to ask before building
    expert: bool = False                          # a qualified person decides; the KPI is a suggestion
    paying: bool = False                          # the file gives a paid tier or a value for this customer
    row: int = 0                                  # its place in the file's requests (1 = first)
    line: int = 0                                 # the line in the file where it ends, 0 when not known
    hidden: int = 0                               # invisible characters removed by the cleaner
    pii: dict = field(default_factory=dict)       # kinds of personal data found, e.g. {"email": 1}
    trail: list = field(default_factory=list)     # source line -> each stage -> rank (report.build_trail)
    text_sha256: str = ""                         # SHA-256 of the cleaned request text, before any masking
    source_priority: str = ""                     # the source system's own priority (Jira, SAP); shown only
    ai_priority: dict = field(default_factory=dict)  # the opt-in AI priority add-on's suggestion or setting

    def to_dict(self):
        return asdict(self)


# ---------------------------------------------------------------- block 3: problem and KPI

_NUM = re.compile(
    r"(?<![\w.])(\$|₹|rs\.?\s?|usd\s?|inr\s?)?(\d+(?:[.,]\d+)?)\s?"
    r"(%|percent|hours?|hrs?|minutes?|mins?|seconds?|secs?|days?|weeks?|times|failures?|errors?|runs?|"
    r"jobs?|tickets?|customers?|users?|lakh|crore|k\b|dollars?|rupees?)", re.I)


def baseline(text: str) -> str:
    m = _NUM.search(text or "")
    return m.group(0).strip() if m else ""


def _first_sentence(text: str, limit: int = 140) -> str:
    t = re.sub(r"\s+", " ", text or "").strip()
    m = re.match(r"(.+?[.!?])(\s|$)", t)
    s = m.group(1) if m and len(m.group(1)) >= 12 else t
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def _product(folded: str, req: Request, rules: dict) -> tuple[str, list[str]]:
    products = rules["products"]
    if req.product:
        for name in products:
            if name.lower() == req.product.lower():
                return name, [f"product given in the file: {name}"]
        return req.product, [f"product given in the file: {req.product}"]
    excl = rules.get("product_exclude", {})
    scored = sorted(((0 if hits(folded, excl.get(name, [])) else len(hits(folded, p)), name)
                     for name, p in products.items()), reverse=True)
    if not scored or scored[0][0] == 0:
        return "Unsure", ["no Hawk named or matched"]
    if len(scored) > 1 and scored[0][0] == scored[1][0]:
        return "Unsure", [f"matches {scored[0][1]} and {scored[1][1]} equally"]
    name = scored[0][1]
    return name, [f"Hawk: {name} (" + ", ".join(hits(folded, products[name])[:3]) + ")"]


# "alert me when a job fails" asks for something on failure; it does not report a failure
_IF_FAILS = re.compile(r"\b(?:when|whenever|if|once|after)\b[^.,;!?]{0,40}?\b(?:fails|failed|failing|failure|failures|breaks|errors?)\b")


def _kind(folded: str, rules: dict) -> tuple[str, dict, list[str]]:
    kinds = rules["kinds"]
    plain = _IF_FAILS.sub(" ", folded)
    order = kind_order(rules)
    best, best_n, best_hits = None, 0, []
    for name in order:
        h = hits(plain if name == "bug" else folded, kinds[name].get("phrases", []))
        if len(h) > best_n:
            best, best_n, best_hits = name, len(h), h
    if best is None:
        return "other", rules["default_kind"], ["no problem type matched"]
    return best, kinds[best], [f"type: {kinds[best].get('label', best)} (" + ", ".join(best_hits[:3]) + ")"]


# ---------------------------------------------------------------- block 4: sort

def _lane(folded: str, kind: str, rules: dict, confidence: str) -> tuple[str, str, list[str]]:
    if kind in expert_kinds(rules):
        label = rules["kinds"][kind].get("label", kind)
        return "creative", "experts", [f"creative: {label.lower()}, so a qualified person decides"]
    auto = hits(folded, rules["routine"]["automate"])
    ai = hits(folded, rules["routine"]["ai"])
    users = hits(folded, rules["creative"]["users"])
    if len(users) >= 2:
        return "creative", "users", [f"creative: problem not clear yet ({', '.join(users[:2])})"]
    if kind in ("how_to",) or (kind == "other" and (auto or ai)):
        if auto:
            return "routine", "automate", [f"routine: same steps every time ({', '.join(auto[:2])})"]
        return "routine", "ai", ["routine: the docs answer it, so an AI can draft the reply"]
    if users or confidence == "low":
        why = f"creative: problem not clear yet ({', '.join(users[:2])})" if users else \
            "creative: rules could not tell the product or the problem"
        return "creative", "users", [why]
    return "creative", "engineers", ["creative: needs someone to build or fix it"]


# ---------------------------------------------------------------- block 6: priority

def _value_bonus(value: str, rules: dict) -> tuple[int, str]:
    from . import regions
    v = (value or "").strip().lower()
    if not v:
        return 0, ""
    if v in rules["tiers"]:
        b = int(rules["tiers"][v])
        return b, f"customer tier {v}: +{b}" if b else ""
    amount = regions.parse_amount(v, rules.get("region"))
    if not amount or amount <= 0:
        return 0, ""
    r = regions.get(rules.get("region"))
    b = 2 if amount >= r.value_high else 1 if amount >= r.value_mid else 0
    return b, f"customer value {value} ({r.currency}): +{b}" if b else ""


def _effort(req: Request, base: int, folded: str, rules: dict) -> tuple[int, str]:
    e = (req.effort or "").strip().upper()
    if e in ("S", "M", "L"):
        return {"S": 1, "M": 3, "L": 8}[e], f"effort {e} from the file"
    if e.isdigit() and 1 <= int(e) <= 8:
        n = int(e)
        return (1 if n <= 1 else 3 if n <= 3 else 8), f"effort {n} from the file"
    small = hits(folded, rules["small"])
    steps = [1, 3, 8]
    base = min(steps, key=lambda s: abs(s - base))
    if small and base > 1:
        return steps[steps.index(base) - 1], f"smaller effort ({small[0]})"
    return base, ""


def _paying(value: str) -> bool:
    v = (value or "").strip().lower()
    if not v or v in ("free", "trial", "student", "none", "0"):
        return False
    num = re.sub(r"[^\d.]", "", v)
    if num and not re.search(r"[a-z]", v.replace("rs", "").replace("usd", "").replace("inr", "").replace("k", "")):
        try:
            return float(num) > 0
        except ValueError:
            return False
    return True


def _severity(kind: str, urgent: list, findings, rules: dict) -> int:
    """1-5 scale as product teams use it: 5 safety, legal or security; 4 broken and blocking; 1 cosmetic."""
    if kind in expert_kinds(rules) or kind == "compliance" or guard.is_blocking(findings):
        return 5
    blocking = {"blocked", "blocking", "outage", "down", "production", "prod", "line down"}
    if kind == "bug":
        return 4 if blocking & set(urgent) else 3
    if kind in ("performance", "cost", "experiment", "equipment", "protocol", "design", "data", "integration"):
        return 3 if urgent else 2
    return 1


def _goals(folded: str, rules: dict) -> tuple[list[str], int]:
    names, bonus = [], 0.0
    for g in rules.get("goals", []):
        if hits(folded, g.get("phrases", [])):
            names.append(str(g["name"]))
            bonus += float(g.get("weight", 1))
    return names, int(min(3, round(bonus)))


def _reach(folded: str, votes: int, rules: dict) -> tuple[str, int, str]:
    many = hits(folded, rules.get("reach", []))
    vb = 2 if votes >= 50 else 1 if votes >= 10 else 0
    if many and not vb:
        vb = 1
    if not vb:
        return "some", 0, ""
    why = f"reach: many people ({many[0]})" if many else f"reach: {votes} votes"
    if many and votes >= 10:
        why += f", {votes} votes"
    return "many", vb, f"{why}: +{vb}"


def label_for(score: float, rules: dict, impact: int = 10) -> str:
    lab = rules["labels"]
    if score >= lab.get("P1", 20) and impact >= lab.get("P1_min_impact", 4):
        return "P1"
    return "P2" if score >= lab.get("P2", 8) else "P3"


def triage_one(req: Request, rules: dict) -> Triaged:
    cleaned, hidden = guard.clean(req.text)
    folded = guard.fold(cleaned)
    findings = guard.scan_input(req.text)
    product, why_p = _product(folded, req, rules)
    kind, kinfo, why_k = _kind(folded, rules)
    confidence = "high" if product != "Unsure" and kind != "other" else "low"
    lane, route, why_l = _lane(folded, kind, rules, confidence)
    if lane == "routine" and route == "automate":
        effort_base = 1
    else:
        effort_base = int(kinfo.get("effort", 3))
    effort, why_e = _effort(req, effort_base, folded, rules)
    urgent = hits(folded, rules["urgency"])
    vb, why_v = _value_bonus(req.value, rules)
    goal_names, gb = _goals(folded, rules)
    reach, rb, why_r = _reach(folded, req.votes, rules)
    risk = 1 if req.at_risk else 0
    impact = int(kinfo.get("impact", 1)) + min(4, len(urgent)) + vb + gb + rb + risk
    reasons = why_p + why_k + why_l
    if urgent:
        reasons.append(f"urgency +{min(4, len(urgent))} ({', '.join(urgent[:3])})")
    if why_v:
        reasons.append(why_v)
    if goal_names:
        reasons.append(f"fits your goal {', '.join(goal_names)}: +{gb}")
    if why_r:
        reasons.append(why_r)
    if risk:
        reasons.append("customer may leave: +1")
    if why_e:
        reasons.append(why_e)
    noise = hits(folded, rules.get("not_a_request", []))
    if noise and kind == "other" and not guard.is_blocking(findings):
        lane, route, impact = "none", "skip", 1
        reasons = why_p + why_k + [f"not a request: nothing to build ({', '.join(noise[:2])})"]
    if guard.is_blocking(findings):
        lane, route = "held", "review"
        reasons.append("security: request tries to give orders to an AI; held for a person, never sent to AI, "
                       "kept at P3")
    elif findings:
        reasons.append("security: request contains injection-like text; ranked by rules only, never sent to AI")
    area = rules.get("area_label", "Hawk")
    where = product if product != "Unsure" else f"an {area.lower()}" if area[:1] in "AEIOU" else f"a {area}"
    expert = kind in expert_kinds(rules)
    kpi = kinfo.get("kpi", "Customers affected")
    if expert:
        kpi = f"{kpi} (suggested; a qualified person confirms)"
    t = Triaged(
        id=req.id, source=req.source, customer=req.customer, text=cleaned,
        product=product, kind=kind, kind_label=kinfo.get("label", kind),
        problem=f"{kinfo.get('label', kind)} in {where}: {_first_sentence(cleaned)}",
        kpi=kpi, baseline=baseline(cleaned),
        lane=lane, route=route, impact=max(1, min(10, impact)), base_impact=max(1, min(10, impact)), effort=effort,
        score=0.0, label="P3", confidence=confidence, reasons=reasons,
        security=[f.to_dict() for f in findings], date=req.date,
        severity=_severity(kind, urgent, findings, rules), reach=reach, votes=req.votes, goals=goal_names,
        at_risk=req.at_risk, decision=req.decision, expert=expert, paying=_paying(req.value),
        row=req.row, line=req.line, hidden=hidden, pii=guard.find_pii(cleaned, rules.get("region")),
        source_priority=str(req.extra.get("source_priority", ""))[:40],
    )
    if route == "skip":
        t.problem, t.kpi = f"Not a request: {_first_sentence(cleaned)}", "None: nothing to build"
    if route == "users":
        t.questions = list(QUESTIONS.get(kind, QUESTIONS["default"]))
    return t


# ---------------------------------------------------------------- block 5: same ask

_STOP = set("""a an and are as at be been but by can could do does for from had has have i if in into is it its
me my no not of on or our please so that the their them then there these they this to too us was we were what
when where which who why will with would you your hi hello thanks thank regards dear team just also very really
get got any some more""".split())


def _stem(w: str) -> str:
    """Tiny plural fold so 'assays' matches 'assay' and 'batches' matches 'batch'."""
    if len(w) > 4 and w.endswith("es") and w[-3] in "sxzh":
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def _words(text: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"[a-z0-9]+", guard.fold(text)) if w not in _STOP and len(w) > 2}


def similar(a: set[str], b: set[str], threshold: float) -> bool:
    """Same ask when the words overlap enough (Jaccard), or when a short ask shares at least
    3 words that make up most of it (overlap), as with differently worded repeat asks."""
    shared = len(a & b)
    if not shared:
        return False
    if shared / len(a | b) >= threshold:
        return True
    small = min(len(a), len(b))
    return (shared >= 3 and shared / small >= 0.6) or (shared >= 4 and shared / small >= 0.4)


def group_same_asks(items: list[Triaged], threshold: float) -> None:
    """Union requests whose words overlap enough. Each gets demand = size of its group."""
    words = [_words(t.text) for t in items]
    parent = list(range(len(items)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a, b = words[i], words[j]
            if not a or not b:
                continue
            if items[i].product != items[j].product and "Unsure" not in (items[i].product, items[j].product):
                continue
            same_kind = items[i].kind == items[j].kind
            if similar(a, b, threshold) and (same_kind or len(a & b) / len(a | b) >= threshold):
                parent[find(j)] = find(i)
            elif (same_kind and items[i].product == items[j].product != "Unsure"
                  and len(a & b) >= 3 and len(a & b) / min(len(a), len(b)) >= 0.35):
                # same area and same type of request, sharing 3+ specific words: a reworded repeat
                parent[find(j)] = find(i)
    groups: dict[int, list[int]] = {}
    for i in range(len(items)):
        groups.setdefault(find(i), []).append(i)
    for members in groups.values():
        customers = {(items[i].customer or items[i].id).lower() for i in members}
        for i in members:
            items[i].same_as = [items[j].id for j in members if j != i]
            items[i].demand = len(customers)


def score(t: Triaged, rules: dict) -> None:
    bonus = min(3, t.demand - 1)
    if bonus and not any(r.startswith("asked by") for r in t.reasons):
        t.reasons.append(f"asked by {t.demand} customers: +{bonus}")
    t.impact = max(1, min(10, t.base_impact + bonus))
    t.score = round(t.impact / t.effort * 10, 1)
    t.label = "P3" if t.route == "review" else label_for(t.score, rules, t.impact)


def triage_all(requests: list[Request], rules: dict) -> list[Triaged]:
    items = [triage_one(r, rules) for r in requests]
    group_same_asks(items, float(rules.get("same_ask", 0.45)))
    for t in items:
        score(t, rules)
    return rank(items)


def rank(items: list[Triaged]) -> list[Triaged]:
    items.sort(key=lambda t: (t.route == "review", t.route == "skip", -t.score, -t.impact, -t.demand, t.id))
    for i, t in enumerate(items, 1):
        t.rank = i
    return items


def by_hawk(items: list[Triaged]) -> dict[str, list[Triaged]]:
    """Creative work people build or decide, per Hawk or area: the candidates for each."""
    out: dict[str, list[Triaged]] = {}
    seen: set[str] = set()
    for t in items:
        if t.route not in ("engineers", "experts") or t.id in seen:
            continue
        seen.update(t.same_as)
        out.setdefault(t.product, []).append(t)
    return out


def summary(items: list[Triaged]) -> dict:
    lanes = {"routine": 0, "creative": 0, "held": 0}
    routes = {k: 0 for k in ROUTES}
    labels = {"P1": 0, "P2": 0, "P3": 0}
    for t in items:
        lanes[t.lane] = lanes.get(t.lane, 0) + 1
        routes[t.route] = routes.get(t.route, 0) + 1
        labels[t.label] = labels.get(t.label, 0) + 1
    return {
        "requests": len(items), "lanes": lanes, "routes": routes, "labels": labels,
        "flagged": sum(1 for t in items if t.security),
        "low_confidence": sum(1 for t in items if t.confidence == "low"),
        "experts": sum(1 for t in items if t.route == "experts"),
        "unique_asks": len({min([t.id] + t.same_as) for t in items}),
    }
