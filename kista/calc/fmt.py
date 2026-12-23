"""Display helpers shared by reasons and the memo: Rs with lakh/crore grouping, percentages, BS dates."""
from __future__ import annotations

from datetime import date, timedelta

import nepali_datetime

BS_MONTHS_EN = ["Baisakh", "Jestha", "Asar", "Shrawan", "Bhadra", "Ashwin", "Kartik", "Mangsir", "Poush", "Magh", "Falgun", "Chaitra"]


def group_in(n: int) -> str:
    """Indian/Nepali digit grouping: 12,34,56,789."""
    s = str(abs(n))
    if len(s) <= 3:
        out = s
    else:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        out = ",".join(parts) + "," + tail
    return ("-" if n < 0 else "") + out


def npr(x: float | None, words: bool = True) -> str:
    if x is None:
        return "not given"
    s = f"Rs {group_in(round(x))}"
    if words and abs(x) >= 1e7:
        s += f" ({x / 1e7:.2f} crore)"
    elif words and abs(x) >= 1e5:
        s += f" ({x / 1e5:.2f} lakh)"
    return s


def npr_ne(x: float | None) -> str:
    if x is None:
        return "दिइएको छैन"
    s = f"रु {group_in(round(x))}"
    if abs(x) >= 1e7:
        s += f" ({x / 1e7:.2f} करोड)"
    elif abs(x) >= 1e5:
        s += f" ({x / 1e5:.2f} लाख)"
    return s


def pct(x: float | None, d: int = 1) -> str:
    return "not available" if x is None else f"{100 * x:.{d}f}%"


def _bs(d: date):
    """None outside the converter's table (BS 1975-2100, about AD 1918-2044): shown as 'BS not available'."""
    try:
        return nepali_datetime.date.from_datetime_date(d)
    except (OverflowError, ValueError):
        return None


def to_bs(d: date) -> str | None:
    b = _bs(d)
    return b.strftime("%Y-%m-%d") if b else None


def bs_label(d: date) -> str | None:
    b = _bs(d)
    return f"{b.day} {BS_MONTHS_EN[b.month - 1]} {b.year}" if b else None


def both_dates(d: date) -> dict:
    return {"ad": d.isoformat(), "bs": to_bs(d), "bs_label": bs_label(d)}


def bs_quarter_ends(year_bs: int) -> list[date]:
    """Nepal's fiscal quarters end on the last day of Ashwin, Poush, Chaitra and Asar (BS)."""
    out = []
    for y, m in ((year_bs, 6), (year_bs, 9), (year_bs, 12), (year_bs + 1, 3)):
        nxt = nepali_datetime.date(y + (m == 12), 1 if m == 12 else m + 1, 1)
        out.append(nxt.to_datetime_date() - timedelta(days=1))
    return out


def years_between(a: date, b: date) -> float:
    return (b - a).days / 365.25
