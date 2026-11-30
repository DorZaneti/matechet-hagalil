"""Daily schedule check: is each open order going to meet the date Rina approved?

For every open order it estimates a finish date from the production stages of its slowest line,
then sets "לוח זמנים" in monday:
  בזמן             - estimated finish is on or before the approved date
  בסיכון           - estimated finish is after the approved date, or a line is stuck in a stage
  מתעכבת           - the approved date has passed and the order is not delivered
  אין תאריך מאושר  - Rina has not approved a date yet (the estimate is still written, to help her set one)

Pure logic (assess) is separate from monday I/O (run), so it is tested without the network.
Run: python -m agent.schedule [--dry-run]   or POST /jobs/schedule on the agent server.
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .config import (BOARDS, COLS, NO_PAINT, SCHEDULE_ACTIVE, STAGE_DAYS, STAGE_FLOW, STAGE_NEXT_AFTER, TIMEZONE,
                     WORKDAYS)

ON_TIME, AT_RISK, LATE, NO_DATE = "בזמן", "בסיכון", "מתעכבת", "אין תאריך מאושר"
DONE_STAGES = {"נשלח"}


@dataclass
class Line:
    name: str
    stage: str | None
    stage_at: date | None
    qty: float | None = None
    delivered: float | None = None
    color: str | None = None
    paint_eta: date | None = None
    paint_back: date | None = None

    @property
    def done(self) -> bool:
        return self.stage in DONE_STAGES or (self.qty is not None and self.delivered is not None
                                             and self.delivered >= self.qty)


@dataclass
class Order:
    id: str
    number: str
    status: str | None
    received: date | None
    approved: date | None
    lines: list[Line]
    current: dict = field(default_factory=dict)  # what monday shows now, to skip writes that change nothing


@dataclass
class Assessment:
    label: str
    eta: date | None
    reasons: list[str]


# ---------- working days (Sunday to Thursday) ----------

def add_workdays(d: date, n: int) -> date:
    while d.weekday() not in WORKDAYS:
        d += timedelta(days=1)
    while n > 0:
        d += timedelta(days=1)
        if d.weekday() in WORKDAYS:
            n -= 1
    return d


def workdays_between(a: date, b: date) -> int:
    """Working days from a to b (0 if b is not after a)."""
    n, d = 0, a
    while d < b:
        d += timedelta(days=1)
        if d.weekday() in WORKDAYS:
            n += 1
    return n


def _fmt(d: date) -> str:
    return d.strftime("%d/%m")


# ---------- the logic ----------

def _remaining_stages(stage: str, painted: bool) -> list[str]:
    nxt = STAGE_NEXT_AFTER.get(stage)
    if nxt:
        rest = STAGE_FLOW[STAGE_FLOW.index(nxt):]
    elif stage in STAGE_FLOW:
        rest = STAGE_FLOW[STAGE_FLOW.index(stage) + 1:]
    else:
        rest = []
    return [s for s in rest if painted or s != "בצבע"]


def line_remaining(line: Line, today: date, fallback_start: date | None) -> tuple[int, str | None]:
    """Working days until this line is ready to ship, and why it is stuck (None if it isn't)."""
    if line.done:
        return 0, None
    stage = line.stage or "ממתין"
    painted = (line.color or "") not in NO_PAINT
    later = sum(STAGE_DAYS[s] for s in _remaining_stages(stage, painted))

    if stage == "בצבע" and line.paint_eta and not line.paint_back:
        if line.paint_eta < today:
            return 1 + later, f"{line.name}: היה אמור לחזור מצבע ב-{_fmt(line.paint_eta)}"
        return workdays_between(today, line.paint_eta) + later, None

    norm = STAGE_DAYS.get(stage)
    if norm is None:
        return later, None
    # Without a stage-entry date we can't tell how long it has been there. Waiting lines started when the order came in;
    # for any other stage assume the usual time is still ahead, rather than raise a false "stuck" alarm.
    start = line.stage_at or (fallback_start if stage == "ממתין" else None)
    if start is None:
        return norm + later, None
    elapsed = workdays_between(start, today)
    if elapsed > norm:
        return 1 + later, f"{line.name}: {elapsed} ימי עבודה בשלב {stage} (בדרך כלל {norm})"
    return max(norm - elapsed, 1 if stage != "מוכן" else 0) + later, None


def assess(order: Order, today: date) -> Assessment | None:
    """None = not an order this check is about (draft, quote, cancelled, delivered)."""
    if order.status not in SCHEDULE_ACTIVE or not order.lines or all(l.done for l in order.lines):
        return None
    worst, reasons = 0, []
    for line in order.lines:
        days, stuck = line_remaining(line, today, order.received)
        worst = max(worst, days)
        if stuck:
            reasons.append(stuck)
    eta = add_workdays(today, worst)

    if order.approved is None:
        return Assessment(NO_DATE, eta, [f"צפי סיום {_fmt(eta)}, אפשר לאשר לקבלן"] + reasons)
    if order.approved < today:
        return Assessment(LATE, eta, [f"התאריך המאושר {_fmt(order.approved)} עבר"] + reasons)
    if eta > order.approved:
        return Assessment(AT_RISK, eta, [f"צפי סיום {_fmt(eta)} אחרי המאושר {_fmt(order.approved)}"] + reasons)
    if reasons:
        return Assessment(AT_RISK, eta, reasons)
    return Assessment(ON_TIME, eta, [])


# ---------- monday I/O ----------

def _d(t: str | None) -> date | None:
    try:
        return date.fromisoformat(t[:10]) if t else None
    except ValueError:
        return None


def _n(t: str | None) -> float | None:
    try:
        return float(t) if t not in (None, "") else None
    except ValueError:
        return None


def load_orders(m) -> list[Order]:
    o, l = COLS["orders"], COLS["lines"]
    ocols = [o["number"], o["status"], o["received"], o["approved"], o["schedule"], o["eta"], o["schedule_why"]]
    lcols = [l["stage"], l["stage_at"], l["qty"], l["delivered"], l["color"], l["paint_eta"], l["paint_back"]]
    data = m.q("query ($b: [ID!]) { boards(ids: $b) { items_page(limit: 500) { items { id name "
               "column_values(ids: %s) { id text } subitems { name column_values(ids: %s) { id text } } } } } }"
               % (json.dumps(ocols), json.dumps(lcols)), {"b": [BOARDS["orders"]]})
    out = []
    for it in data["boards"][0]["items_page"]["items"]:
        cv = {c["id"]: c["text"] for c in it["column_values"]}
        lines = []
        for s in it.get("subitems") or []:
            sv = {c["id"]: c["text"] for c in s["column_values"]}
            lines.append(Line(s["name"], sv.get(l["stage"]) or None, _d(sv.get(l["stage_at"])), _n(sv.get(l["qty"])),
                              _n(sv.get(l["delivered"])), sv.get(l["color"]) or None, _d(sv.get(l["paint_eta"])),
                              _d(sv.get(l["paint_back"]))))
        out.append(Order(it["id"], cv.get(o["number"]) or it["name"], cv.get(o["status"]) or None,
                         _d(cv.get(o["received"])), _d(cv.get(o["approved"])), lines,
                         {"label": cv.get(o["schedule"]) or "", "eta": cv.get(o["eta"]) or "",
                          "why": cv.get(o["schedule_why"]) or ""}))
    return out


def run(m, today: date | None = None, dry_run: bool = False) -> list[dict]:
    today = today or datetime.now(ZoneInfo(TIMEZONE)).date()
    o = COLS["orders"]
    report = []
    for order in load_orders(m):
        a = assess(order, today)
        if a is None:
            continue
        why = " · ".join(a.reasons)
        new = {"label": a.label, "eta": a.eta.isoformat() if a.eta else "", "why": why}
        changed = new != order.current
        report.append({"order": order.number, **new, "changed": changed})
        if changed and not dry_run:
            vals = {o["schedule"]: {"label": a.label}, o["eta"]: {"date": new["eta"]} if a.eta else None,
                    o["schedule_why"]: why}
            m.q("mutation ($b: ID!, $i: ID!, $v: JSON!) { change_multiple_column_values(board_id: $b, item_id: $i, "
                "column_values: $v) { id } }",
                {"b": BOARDS["orders"], "i": order.id, "v": json.dumps(vals, ensure_ascii=False)})
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description="Daily schedule check")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--today", help="YYYY-MM-DD, for testing")
    args = ap.parse_args()
    from .monday import Monday
    rep = run(Monday(), date.fromisoformat(args.today) if args.today else None, args.dry_run)
    for r in rep:
        print(f"{r['order']:>6}  {r['label']:<16} {r['eta']}  {'*' if r['changed'] else ' '}  {r['why']}")


if __name__ == "__main__":
    main()
