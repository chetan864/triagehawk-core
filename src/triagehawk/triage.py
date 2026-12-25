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
    same_as: list = field(default_factory=list)   # ids of the same ask (the first SAME_AS_SHOWN of them)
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
    group: str = ""                                # id of the first request in its same-ask group
    group_size: int = 1                           # requests in its same-ask group, itself included
    same_as_more: int = 0                         # same-ask ids left out of same_as (very big groups)
    toil: dict = field(default_factory=dict)      # Google SRE toil signs (lenses.py); a suggestion only
    door: dict = field(default_factory=dict)      # Amazon one-way / two-way door (lenses.py); a suggestion only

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


# "no bug here", "nothing is broken", "doesn't crash any more", "the crash is fixed now": good news, not a fault
_NO = r"(?:no|not|nothing|never|none|without|zero|\w+n['\u2019]?t)"
_FIXED = re.compile(r"[^.,;!?]{0,30}?(?:\b(?:is|was|are|were|has been|have been|been|now|got|stays?) (?:now |all )?(?:fixed|resolved|solved|gone|sorted)\b"
                    r"|\b(?:any ?more|no longer|no more)\b)")
# "we cannot log in", "I could not export the report": something that should work doesn't
_CANT = re.compile(r"\b(?:cannot|can not|can['\u2019]?t|could not|couldn['\u2019]?t|unable to|not able to|won['\u2019]?t)\s+(?:even\s+|now\s+)?"
                   r"(?!find|see how|see why|figure|understand|wait|recommend|thank|afford|decide|tell|say|believe|remember|join|attend|make it|be\b|do without|live)"
                   r"([a-z]+(?: in\b)?)")


def _real_faults(plain: str, phrases) -> list[str]:
    """The fault words that are there and aren't turned round by a "no" just before or a "fixed" just after."""
    from .rules import phrase_rx
    out = []
    for p in hits(plain, phrases):
        own_no = re.search(r"\b" + _NO + r"\b", p.lower()) is not None
        for m in phrase_rx(p).finditer(plain):
            before = re.split(r"[.,;!?]|\bbut\b", plain[max(0, m.start() - 60):m.start()])[-1]
            if not own_no and re.search(r"\b" + _NO + r"\b(?:\W+\w+){0,3}\W*$", before):
                continue
            if _FIXED.match(plain, m.end()) or re.search(r"\bno longer(?:\W+\w+){0,2}\W*$", before):
                continue
            out.append(p)
            break
    return out


GOOD_NEWS = "good news: it says a problem is not there or is fixed"


def _kind(folded: str, rules: dict) -> tuple[str, dict, list[str]]:
    kinds = rules["kinds"]
    plain = _IF_FAILS.sub(" ", folded)
    good_news = False
    order = kind_order(rules)
    best, best_n, best_hits = None, 0, []
    for name in order:
        if name == "bug":
            words = kinds[name].get("phrases", [])
            h = _real_faults(plain, words)
            good_news = not h and bool(hits(plain, words))
            cant = _CANT.search(plain)
            if cant and not h:
                h = [cant.group(0)]
        else:
            h = hits(folded, kinds[name].get("phrases", []))
        if len(h) > best_n:
            best, best_n, best_hits = name, len(h), h
    if best is None:
        return "other", rules["default_kind"], [GOOD_NEWS if good_news else "no problem type matched"]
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
    if GOOD_NEWS in why_k and not (urgent or req.votes or product != "Unsure" and "?" in folded):
        noise = noise or ["good news"]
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


def _edge(ti, tj, a: set, b: set, threshold: float) -> bool:
    """True when two requests are the same ask (the rule TriageHawk has always used)."""
    if not a or not b:
        return False
    if ti.product != tj.product and "Unsure" not in (ti.product, tj.product):
        return False
    same_kind = ti.kind == tj.kind
    if similar(a, b, threshold) and (same_kind or len(a & b) / len(a | b) >= threshold):
        return True
    # same area and same type of request, sharing 3+ specific words: a reworded repeat
    return (same_kind and ti.product == tj.product != "Unsure"
            and len(a & b) >= 3 and len(a & b) / min(len(a), len(b)) >= 0.35)


def _min_shared(n: int, m: int, threshold: float) -> int:
    """Fewest shared words two requests of n <= m words need before any same-ask rule can hold.
    0 when no rule can hold. Uses the same float tests as _edge, so it never rules out a real match."""
    best = 0
    for s in range(1, n + 1):  # Jaccard
        if s / (n + m - s) >= threshold:
            best = s
            break
    for s in range(3, n + 1):  # overlap with the shorter request (the loosest overlap rule)
        if s / n >= 0.35:
            best = s if not best else min(best, s)
            break
    return best


SAME_AS_SHOWN = 50  # ids listed per request; a bigger group gives its size and a count of the rest


def group_same_asks(items: list[Triaged], threshold: float) -> None:
    """Union requests whose words overlap enough. Each gets demand = size of its group.

    Scales to large files: instead of comparing every pair, each request is indexed by its rarest
    words (prefix filtering), so only requests that could pass a same-ask rule are compared.
    The groups are exactly the ones a full pairwise comparison gives."""
    all_words = [_words(t.text) for t in items]
    n_all = len(items)
    # Requests with the same words, area and type always join each other and match the same
    # requests, so each such set is compared once, through its first request.
    first_of: dict = {}
    rep = list(range(n_all))
    for i, w in enumerate(all_words):
        if w:
            sig = (frozenset(w), items[i].product, items[i].kind)
            rep[i] = first_of.setdefault(sig, i)
    uniq = [i for i in range(n_all) if rep[i] == i]
    words = [all_words[i] for i in uniq]
    sub_items = [items[i] for i in uniq]
    n_items = len(uniq)
    parent = list(range(n_items))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    df: dict[str, int] = {}
    for w in words:
        for x in w:
            df[x] = df.get(x, 0) + 1
    # rarest words first; a pair that can match must share a word in both prefixes
    toks = [sorted(w, key=lambda x: (df[x], x)) for w in words]
    sizes = sorted({len(w) for w in words if w})
    need_cache: dict[tuple[int, int], int] = {}

    def need(n, m):
        k = (n, m)
        if k not in need_cache:
            need_cache[k] = _min_shared(n, m, threshold)
        return need_cache[k]

    def probe_need(m):  # loosest need against any shorter-or-equal request
        vals = [need(n, m) for n in sizes if n <= m and need(n, m)]
        return min(vals) if vals else 0

    probe_cache: dict[int, int] = {}
    # word -> size of the indexed request -> requests; a word at position p of a request of size m
    # can only lead to a partner of size n when p is inside the prefix that size pair needs
    index: dict[str, dict[int, list[int]]] = {}
    order = sorted((i for i in range(n_items) if words[i]), key=lambda i: (len(words[i]), i))
    for i in order:
        m = len(words[i])
        if m not in probe_cache:
            probe_cache[m] = probe_need(m)
        pn = probe_cache[m]
        if pn:
            seen: set[int] = set()
            ri = find(i)
            for p, x in enumerate(toks[i][:m - pn + 1]):
                for n, lst in index.get(x, {}).items():
                    L = need(n, m)
                    if not L or p > m - L:
                        continue
                    for j in lst:
                        if j in seen:
                            continue
                        seen.add(j)
                        rj = find(j)
                        if rj == ri:
                            continue  # already in one group: another link changes nothing
                        lo, hi = (j, i) if j < i else (i, j)
                        if _edge(sub_items[lo], sub_items[hi], words[lo], words[hi], threshold):
                            parent[rj] = ri
        inn = need(m, m)
        if inn:
            for x in toks[i][:m - inn + 1]:
                index.setdefault(x, {}).setdefault(m, []).append(i)

    pos = {u: k for k, u in enumerate(uniq)}
    root_of = [find(pos[rep[i]]) for i in range(n_all)]
    groups: dict[int, list[int]] = {}
    for i in range(n_all):
        groups.setdefault(root_of[i], []).append(i)
    for members in groups.values():
        customers = {(items[i].customer or items[i].id).lower() for i in members}
        ids = [items[j].id for j in members]
        for i in members:
            me = items[i].id
            others = [x for x in ids[:SAME_AS_SHOWN + 1] if x != me][:SAME_AS_SHOWN]
            items[i].same_as = others
            items[i].same_as_more = len(ids) - 1 - len(others)
            items[i].group = ids[0]
            items[i].group_size = len(ids)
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
    from . import lenses
    for t in items:
        score(t, rules)
        if t.route not in ("review", "skip"):
            lenses.apply(t)
    return rank(items)


def rank(items: list[Triaged]) -> list[Triaged]:
    items.sort(key=lambda t: (t.route == "review", t.route == "skip", -t.score, -t.impact, -t.demand, t.id))
    for i, t in enumerate(items, 1):
        t.rank = i
    return items


def group_key(t) -> str:
    """One value per same-ask group: its first request's id (the request's own id when ungrouped)."""
    return t.group or t.id


def by_hawk(items: list[Triaged]) -> dict[str, list[Triaged]]:
    """Creative work people build or decide, per Hawk or area: the candidates for each."""
    out: dict[str, list[Triaged]] = {}
    seen: set[str] = set()
    for t in items:
        if t.route not in ("engineers", "experts") or group_key(t) in seen:
            continue
        seen.add(group_key(t))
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
        "unique_asks": len({group_key(t) for t in items}),
        "toil": sum(1 for t in items if (t.toil or {}).get("verdict") == "toil"),
        "one_way_doors": sum(1 for t in items if (t.door or {}).get("door") == "one-way"),
    }
