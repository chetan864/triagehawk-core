"""SAP intake add-on: SAP Cloud for Customer (Service Cloud) tickets from an OData
ServiceRequestCollection export: {"d": {"results": [...]}}, {"value": [...]} or a list (REQ-015).

    ID (else ObjectID)  -> id          Name + description text -> text
    Customer (else CustomerID) -> customer    CreationDateTime -> date
    ServicePriorityCodeText (else ServicePriorityCode) -> source_priority, shown only (REQ-016)

Description text is read from ServiceRequestDescription or ServiceRequestTextCollection when the
export expanded them ($expand), as {"results": [{"Text": ...}]}.
"""
from __future__ import annotations

from .common import Stats, iso_date, record
from .filters import check_fields

PRIORITY_TEXT = {"1": "Immediate", "2": "Urgent", "3": "Normal", "7": "Low"}


def _rows(data):
    if isinstance(data, list):
        yield from (r for r in data if isinstance(r, dict))
    elif isinstance(data, dict):
        d = data.get("d")
        if isinstance(d, dict):
            if isinstance(d.get("results"), list):
                yield from (r for r in d["results"] if isinstance(r, dict))
            else:
                yield d
        elif isinstance(data.get("value"), list):
            yield from (r for r in data["value"] if isinstance(r, dict))
        elif "ObjectID" in data or "ID" in data:
            yield data


def _texts(row) -> list[str]:
    out = []
    for key in ("ServiceRequestDescription", "ServiceRequestTextCollection"):
        v = row.get(key)
        items = v.get("results", []) if isinstance(v, dict) else v if isinstance(v, list) else []
        out += [str(x.get("Text", "")).strip() for x in items if isinstance(x, dict) and str(x.get("Text", "")).strip()]
    return out


def read(data, cfg: dict, stats: Stats, seen: set) -> list[dict]:
    out = []
    for row in _rows(data):
        ref = str(row.get("ID") or row.get("ObjectID") or "")
        if not ref:
            stats.drop("unreadable")
            continue
        if f"sap:{ref}" in seen:
            stats.drop("duplicate")
            continue
        seen.add(f"sap:{ref}")
        code = str(row.get("ServicePriorityCode", "") or "")
        prio = str(row.get("ServicePriorityCodeText") or PRIORITY_TEXT.get(code, code))
        why = check_fields(cfg, {"customers": [str(row.get("Customer", "")), str(row.get("CustomerID", ""))],
                                 "priorities": [prio, code],
                                 "processing_types": str(row.get("ProcessingTypeCode", ""))})
        if why:
            stats.drop(why)
            continue
        name = str(row.get("Name", "")).strip()
        body = " ".join(_texts(row))
        text = f"{name}. {body}" if name and body else (name or body)
        if not text:
            stats.drop("empty")
            continue
        customer = str(row.get("Customer") or row.get("CustomerID") or "")
        out.append(record("sap", ref, text, customer, iso_date(row.get("CreationDateTime")), prio))
        stats.kept += 1
    return out
