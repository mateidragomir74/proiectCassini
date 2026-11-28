"""IMO ship numbers: seven digits, the last one a check digit.

The check digit is the last digit of 7*d1 + 6*d2 + 5*d3 + 4*d4 + 3*d5 + 2*d6.
Synthetic vessels get numbers that deliberately FAIL this check, so they can never be
mistaken for (or collide with) a real ship.
"""
from __future__ import annotations


def check_digit(first_six: str) -> int:
    return sum(int(d) * w for d, w in zip(first_six, range(7, 1, -1))) % 10


def is_valid(imo: str | int) -> bool:
    s = str(imo).removeprefix("IMO").strip()
    return len(s) == 7 and s.isdigit() and check_digit(s[:6]) == int(s[6])


def synthetic(n: int) -> str:
    """A 7-digit number starting with 9, unique per n, whose last digit is NOT the check digit."""
    first_six = f"9{n:05d}"
    return first_six + str((check_digit(first_six) + 1) % 10)
