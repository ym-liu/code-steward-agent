"""Formatting helpers shared by the reports."""


def money(amount):
    return f"{amount:,.2f} $"


def percent(part, whole):
    return f"{100 * part / whole:.1f} %" if whole else "n/a"
