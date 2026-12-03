"""Sums sales per region from a CSV file and prints a small report."""

import csv
import sys
from collections import defaultdict


def total_by_region(path):
    totals = defaultdict(float)
    with open(path, newline="") as file:
        for row in csv.DictReader(file):
            totals[row["region"]] += float(row["amount"])
    return totals


def print_report(totals):
    print("Sales by region")
    for region, amount in sorted(totals.items()):
        print(f"  {region:<10} {amount:>10.2f}")
    print(f"  {'total':<10} {sum(totals.values()):>10.2f}")


if __name__ == "__main__":
    print_report(total_by_region(sys.argv[1]))
