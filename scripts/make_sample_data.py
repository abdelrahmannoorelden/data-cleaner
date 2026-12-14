"""Create the deliberately messy demo files in sample_data/.

Run:  python scripts/make_sample_data.py
"""

from __future__ import annotations

import csv
import random
from datetime import date, datetime, timedelta
from pathlib import Path

import openpyxl

OUT = Path(__file__).resolve().parent.parent / "sample_data"
FIRST = ["Omar", "Sara", "Youssef", "Mona", "Ahmed", "Laila", "John", "Emma", "Lukas", "Hana",
         "Karim", "Nour", "David", "Sophie", "Ali", "Mariam", "James", "Lea", "Hassan", "Amira"]  # fmt: skip
LAST = ["Hassan", "Mahmoud", "Smith", "Ibrahim", "Müller", "Adel", "Brown", "Fathy", "Schmidt",
        "Nabil", "Taylor", "Kamal", "Wagner", "Saleh", "Jones"]  # fmt: skip


def customers(rng: random.Random) -> None:
    header = ["Customer ID", "Full Name", "Email", "Country", "Signup Date", "Age",
              "Annual Income", "Plan", "Source", "Notes"]  # fmt: skip
    countries = ["Egypt"] * 6 + ["USA"] * 4 + ["Germany"] * 3 + ["UK"] * 2
    country_variants = {"Egypt": ["egypt", "EGYPT", "Egypt "], "USA": ["usa", "U.S.A.", "Usa"],
                        "Germany": ["germany"], "UK": ["uk"]}  # fmt: skip
    plans = ["Basic", "Basic", "Pro", "Pro", "Enterprise"]
    plan_variants = {"Basic": ["basic"], "Pro": ["pro", "PRO"], "Enterprise": ["enterprise"]}
    rows = []
    for i in range(1, 121):
        first, last = rng.choice(FIRST), rng.choice(LAST)
        name = f"{first} {last}"
        if rng.random() < 0.08:
            name = f" {name}  " if rng.random() < 0.5 else f"{first}  {last}"
        email = f"{first}.{last}{i}@example.com".lower()
        if rng.random() < 0.03:
            email = ""
        country = rng.choice(countries)
        if rng.random() < 0.15:
            country = rng.choice(country_variants[country])
        signup = date(2023, 1, 1) + timedelta(days=rng.randint(0, 700))
        r = rng.random()
        if r < 0.70:
            signup_text = signup.isoformat()
        elif r < 0.88:
            signup_text = signup.strftime("%d/%m/%Y")
        else:
            signup_text = signup.strftime("%b %d, %Y")
        age = str(rng.randint(18, 70))
        r = rng.random()
        if r < 0.04:
            age = ""
        elif r < 0.07:
            age = "N/A"
        elif r < 0.09:
            age = "unknown"
        income = rng.randint(18, 160) * 1000
        r = rng.random()
        if r < 0.06:
            income_text = ""
        elif r < 0.22:
            income_text = f"${income:,}"
        else:
            income_text = str(income)
        plan = rng.choice(plans)
        if rng.random() < 0.12:
            plan = rng.choice(plan_variants[plan])
        notes = (
            rng.choice(["VIP", "Asked for invoice", "Referred by a friend"])
            if rng.random() < 0.15
            else ""
        )
        rows.append(
            [f"C{i:04d}", name, email, country, signup_text, age, income_text, plan, "web", notes]
        )

    rows[10][5] = "250"  # typo outliers
    rows[47][5] = "199"
    rows[63][6] = "9500000"
    for src in (5, 22, 40, 88):  # exact duplicates
        rows.insert(rng.randint(0, len(rows)), list(rows[src]))
    rows.insert(30, [""] * len(header))  # completely empty row

    path = OUT / "messy_customers.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
        # A broken row: a comma inside the name was not quoted, so it has 11 values.
        f.write("C9999,Smith, John,john.smith@example.com,UK,2024-02-11,41,61000,Pro,web,\n")
    print(f"wrote {path}")


def sales(rng: random.Random) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sales"
    ws.append(["Order ID", "Order Date", "Product", "Quantity", "Unit Price", "Region",
               "Sales Rep", "Region"])  # fmt: skip
    products = {
        "Laptop": 899.0,
        "Monitor": 189.5,
        "Keyboard": 39.99,
        "Mouse": 19.99,
        "Headset": 74.5,
    }
    reps = ["Nour", "Karim", "Emma", "Lukas"]
    regions = ["North", "South", "East", "West"]
    for i in range(1, 81):
        product = rng.choice(list(products))
        price: object = products[product]
        shown_product = product
        if rng.random() < 0.15:
            shown_product = rng.choice([product.lower(), product.upper()])
        when = datetime(2024, 1, 1) + timedelta(days=rng.randint(0, 300))
        order_date: object = when
        if rng.random() < 0.15:
            order_date = when.strftime("%m/%d/%Y")  # typed as text, US style
        qty: object = rng.randint(1, 12)
        if i in (14, 52):
            qty = "two"
        if rng.random() < 0.12:
            price = f"${price:,.2f}"
        region = rng.choice(regions)
        shown_region = region if rng.random() > 0.15 else rng.choice([f" {region}", f"{region} "])
        rep = rng.choice(reps) if rng.random() > 0.1 else None
        ws.append(
            [1000 + i, order_date, shown_product, qty, price, shown_region, rep, shown_region]
        )
    ws.append([1005, ws["B6"].value, ws["C6"].value, ws["D6"].value, ws["E6"].value,
               ws["F6"].value, ws["G6"].value, ws["H6"].value])  # fmt: skip
    for cell in ws["B"][1:]:
        if isinstance(cell.value, datetime):
            cell.number_format = "yyyy-mm-dd"

    info = wb.create_sheet("Info")
    info.append(["This sheet is not cleaned. It shows that other sheets are kept as they are."])
    path = OUT / "messy_sales.xlsx"
    wb.save(path)
    print(f"wrote {path}")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    customers(random.Random(42))
    sales(random.Random(7))
