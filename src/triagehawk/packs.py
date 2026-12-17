"""Lego block 2b, packs: ready-made rules for a kind of team, merged on top of the defaults.

  triagehawk run requests.csv --pack research

"research" is for research and STEM teams (biotech, pharma, robotics, engineering, architecture,
lab operations). It swaps the Hawk names for research areas, adds request types such as
experiment, equipment, protocol, safety and regulatory, and gives each one a KPI that fits.

In safety and regulated work, people make the decision: those requests go to a qualified person
(route "experts"), never to automation or an AI, and their KPI is marked as a suggestion.
"""
from __future__ import annotations

RESEARCH = {
    "area_label": "Area",
    "products": {
        "Biotech and pharma": ["assay", "assays", "cell line", "cell culture", "culture", "plasmid", "sequencing",
                               "pcr", "qpcr", "elisa", "hplc", "mass spec", "batch record", "clinical trial",
                               "formulation", "stability study", "compound", "compounds", "dosage", "drug",
                               "protein", "antibody", "reagent", "reagents", "fermentation", "bioreactor"],
        "Robotics": ["robot", "robots", "robotic", "actuator", "gripper", "servo", "lidar", "slam", "ros", "ros2",
                     "motion planning", "end effector", "cobot", "firmware", "encoder", "path planning", "drone"],
        "Engineering": ["cad", "fea", "cfd", "simulation", "tolerance", "tolerances", "prototype", "test rig",
                        "pcb", "manufacturing", "fixture", "material", "materials", "fatigue", "load test", "cnc",
                        "weld", "welding", "solidworks", "matlab"],
        "Architecture": ["bim", "revit", "drawing", "drawings", "floor plan", "rfi", "rfis", "facade",
                         "structural", "building code", "site visit", "clash detection", "render", "renders",
                         "autocad", "permit drawings", "zoning"],
        "Lab operations": ["instrument", "instruments", "equipment", "freezer", "centrifuge", "fume hood",
                           "booking", "consumables", "inventory", "lims", "eln", "lab notebook", "sample tracking",
                           "lab manager"],
    },
    "kinds_order": ["safety", "regulatory", "compliance", "experiment", "equipment", "protocol", "design",
                    "data", "bug", "performance", "cost", "integration", "how_to", "feature"],
    "kinds": {
        "safety": {"label": "Safety risk",
                   "phrases": ["hazard", "hazardous", "near miss", "injury", "injured", "spill", "exposure",
                               "biosafety", "bsl-2", "bsl-3", "ppe", "collision", "e-stop", "emergency stop",
                               "fire", "toxic", "unsafe", "sds", "msds", "radiation", "pinch point", "fall risk"],
                   "kpi": "Safety incidents and near misses per month, target 0",
                   "impact": 6, "effort": 3, "expert": True},
        "regulatory": {"label": "Regulated or quality need",
                       "phrases": ["gmp", "glp", "gcp", "fda", "ema", "cdsco", "21 cfr", "part 11", "iso 13485",
                                   "iso 9001", "ich", "deviation", "deviations", "capa", "validation",
                                   "validated", "audit trail", "inspection", "inspector", "building code",
                                   "permit", "certification", "ce mark", "irb", "ethics committee"],
                       "kpi": "Open deviations, CAPAs and audit findings",
                       "impact": 5, "effort": 3, "expert": True},
        "experiment": {"label": "Experiment or test problem",
                       "phrases": ["experiment", "experiments", "assay", "trial", "trials", "yield", "results",
                                   "reproduce", "replicate", "replicates", "variability", "batch", "batches",
                                   "sample", "samples", "failed run", "test run", "contamination", "contaminated"],
                       "kpi": "Time to result and success rate per experiment",
                       "impact": 3, "effort": 3},
        "equipment": {"label": "Equipment or instrument problem",
                      "phrases": ["instrument", "equipment", "machine", "downtime", "calibration", "calibrate",
                                  "sensor", "breakdown", "broke down", "maintenance", "booking", "queue",
                                  "waiting list", "out of service"],
                      "kpi": "Equipment uptime %, and hours waiting for equipment",
                      "impact": 3, "effort": 3},
        "protocol": {"label": "Protocol or procedure gap",
                     "phrases": ["sop", "sops", "protocol", "protocols", "procedure", "checklist", "method",
                                 "handover", "hand-off", "template", "work instruction", "training"],
                     "kpi": "Protocol deviations and rework per month",
                     "impact": 3, "effort": 3},
        "design": {"label": "Design change or rework",
                   "phrases": ["design", "redesign", "revision", "revisions", "rework", "clash", "change order",
                               "change orders", "tolerance", "drawing", "rfi", "spec", "specification"],
                   "kpi": "Design rework hours and change orders per project",
                   "impact": 3, "effort": 3},
        "data": {"label": "Data or traceability gap",
                 "phrases": ["dataset", "data management", "metadata", "traceability", "reproducibility",
                             "lims", "eln", "lab notebook", "version control", "lost data", "spreadsheet",
                             "spreadsheets", "file naming"],
                 "kpi": "Hours to find or reproduce a result",
                 "impact": 3, "effort": 3},
    },
    "urgency": ["urgent", "asap", "blocked", "blocking", "deadline", "submission", "grant deadline",
                "inspection next", "audit next", "patient", "patients", "production", "line down",
                "every day", "daily", "losing samples", "wasted", "escalate"],
    "tiers": {"student": 0, "postdoc": 1, "pi": 2, "lab head": 2, "partner": 2, "client": 1, "sponsor": 2},
}

# KPIs a team may not track yet, matched by the words in a request or a cluster of requests.
# Each says which problem it measures, so a new KPI comes with a reason.
KPI_LIBRARY = [
    {"phrases": ["yield", "wasted", "waste", "scrap", "lost batch"], "kpi": "Yield % per batch or run",
     "solves": "wasted material and money"},
    {"phrases": ["slow", "waiting", "weeks", "takes days", "turnaround", "backlog", "queue"],
     "kpi": "Time to result (request to answer)", "solves": "slow cycles that delay decisions"},
    {"phrases": ["fails", "failed", "failure", "failures", "contamination", "broken", "error"],
     "kpi": "Failure rate per 100 runs", "solves": "reliability: runs or tests that have to be repeated"},
    {"phrases": ["reproduce", "replicate", "variability", "inconsistent"],
     "kpi": "Share of results reproduced on the first try", "solves": "results nobody can trust or repeat"},
    {"phrases": ["downtime", "breakdown", "out of service", "calibration", "maintenance"],
     "kpi": "Equipment uptime % and mean time between failures", "solves": "equipment bottlenecks"},
    {"phrases": ["rework", "redo", "revision", "change order", "clash"],
     "kpi": "Rework hours per project", "solves": "work done twice because of late changes"},
    {"phrases": ["deviation", "capa", "audit", "inspection", "finding", "compliance", "evidence"],
     "kpi": "Open deviations and audit findings", "solves": "compliance risk before an inspection"},
    {"phrases": ["hazard", "near miss", "injury", "spill", "unsafe", "collision"],
     "kpi": "Near misses reported per month (more reports, fewer incidents)", "solves": "safety risk"},
    {"phrases": ["manual", "by hand", "excel", "spreadsheet", "copy paste", "copy-paste"],
     "kpi": "Hours of manual work per month", "solves": "repetitive work a tool could do"},
    {"phrases": ["cost", "expensive", "bill", "budget", "spend"],
     "kpi": "Cost per experiment, run or project", "solves": "money spent without a clear return"},
    {"phrases": ["find", "search", "lost", "where is", "traceability"],
     "kpi": "Minutes to find a past result or file", "solves": "knowledge that gets lost"},
]

PACKS = {"research": RESEARCH}
