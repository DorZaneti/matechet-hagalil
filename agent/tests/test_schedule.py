"""Schedule check: pure logic, no network. 2026-11-30 is a Monday."""
from datetime import date

from agent.schedule import (AT_RISK, LATE, NO_DATE, ON_TIME, Line, Order, add_workdays, assess, line_remaining,
                            workdays_between)

MON = date(2026, 11, 30)


def order(lines, approved=None, status="פתוחה", received=MON):
    return Order("1", "1060", status, received, approved, lines)


def test_workdays_skip_friday_saturday():
    assert add_workdays(date(2026, 12, 3), 1) == date(2026, 12, 6)   # Thursday + 1 = Sunday
    assert workdays_between(date(2026, 12, 3), date(2026, 12, 6)) == 1


def test_fresh_order_estimate_and_on_time():
    # waiting 2 + cut 1 + bend 1 + weld 2 + paint 5 + pack 1 + ready 1 = 13 working days
    o = order([Line("מעקה", "ממתין", MON, 10, 0, "RAL 9005")], approved=add_workdays(MON, 15))
    a = assess(o, MON)
    assert a.label == ON_TIME and a.eta == add_workdays(MON, 13)


def test_unpainted_line_skips_paint():
    days, _ = line_remaining(Line("מסגרת", "ממתין", MON, 1, 0, "ללא צבע"), MON, None)
    assert days == 8


def test_estimate_after_approved_is_at_risk():
    o = order([Line("שער", "ריתוך", MON, 1, 0, "RAL 7016")], approved=add_workdays(MON, 3))
    a = assess(o, MON)
    assert a.label == AT_RISK and "אחרי המאושר" in a.reasons[0]


def test_stuck_in_paint_is_at_risk_even_if_date_is_far():
    sent = date(2026, 11, 15)   # 11 working days ago, norm is 5
    o = order([Line("מעקה", "בצבע", sent, 40, 0, "RAL 9005")], approved=add_workdays(MON, 30))
    a = assess(o, MON)
    assert a.label == AT_RISK and "בצבע" in a.reasons[0]


def test_paint_eta_overrides_the_norm():
    l = Line("מעקה", "בצבע", MON, 40, 0, "RAL 9005", paint_eta=add_workdays(MON, 2))
    assert line_remaining(l, MON, None) == (2 + 2, None)   # 2 days at paint, then pack + ready
    late = Line("מעקה", "בצבע", MON, 40, 0, "RAL 9005", paint_eta=date(2026, 11, 26))
    assert "לחזור מצבע" in line_remaining(late, MON, None)[1]


def test_past_approved_date_is_late():
    a = assess(order([Line("מעקה", "אריזה", MON, 1, 0, "RAL 9005")], approved=date(2026, 11, 26)), MON)
    assert a.label == LATE


def test_slowest_line_sets_the_estimate_and_delivered_lines_are_ignored():
    o = order([Line("מעקה", "נשלח", MON, 25, 25), Line("שער", "מוכן", MON, 1, 0),
               Line("מעקה", "חיתוך", MON, 15, 0, "RAL 9005")], approved=add_workdays(MON, 20))
    assert assess(o, MON).eta == add_workdays(MON, 1 + 1 + 2 + 5 + 1 + 1)


def test_no_approved_date_still_gives_an_estimate():
    a = assess(order([Line("מעקה", "ממתין", MON, 1, 0)]), MON)
    assert a.label == NO_DATE and a.eta and "אפשר לאשר" in a.reasons[0]


def test_inactive_orders_are_skipped():
    assert assess(order([Line("מעקה", "ממתין", MON)], status="בוטלה"), MON) is None
    assert assess(order([Line("מעקה", "נשלח", MON)]), MON) is None


def test_no_stage_date_is_not_a_false_alarm():
    old = date(2026, 11, 3)
    assert line_remaining(Line("שער", "ריתוך", None, 1, 0, "RAL 9005"), MON, old) == (2 + 5 + 1 + 1, None)
    days, stuck = line_remaining(Line("שער", "ממתין", None, 1, 0, "RAL 9005"), MON, old)
    assert stuck and "בשלב ממתין" in stuck   # waiting since the order came in is a real signal
