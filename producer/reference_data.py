"""
reference_data.py
-----------------
Builds the two "reference" files the project needs BEFORE streaming starts:

  data/customers.csv      -> the pool of existing bank customers the producer picks from
  data/credit_bureau.csv  -> one credit-bureau record per customer
                             (Equifax / Experian / illion)

Run once:   python producer/reference_data.py --customers 20000
A fixed seed gives the same customers every run, so the stream and the bureau file always match.
"""
import argparse
import csv
import random
from datetime import date, timedelta
from pathlib import Path

from faker import Faker


DATA_DIR = Path(__file__).resolve().parent.parent / "data"


STATES = {
    "NSW": {"weight": 32, "cities": {"Sydney": (["2000", "2150", "2170", "2765"], (-33.87, 151.21)),
                                      "Newcastle": (["2300", "2289"], (-32.93, 151.78)),
                                      "Wollongong": (["2500"], (-34.42, 150.89))}},
    "VIC": {"weight": 26, "cities": {"Melbourne": (["3000", "3121", "3168"], (-37.81, 144.96)),
                                      "Geelong": (["3220"], (-38.15, 144.36)),
                                      "Ballarat": (["3350"], (-37.56, 143.85))}},
    "QLD": {"weight": 20, "cities": {"Brisbane": (["4000", "4101"], (-27.47, 153.03)),
                                      "Gold Coast": (["4217"], (-28.02, 153.40)),
                                      "Townsville": (["4810"], (-19.26, 146.82))}},
    "WA":  {"weight": 10, "cities": {"Perth": (["6000", "6050"], (-31.95, 115.86)),
                                      "Bunbury": (["6230"], (-33.33, 115.64))}},
    "SA":  {"weight": 7,  "cities": {"Adelaide": (["5000", "5067"], (-34.93, 138.60))}},
    "TAS": {"weight": 2,  "cities": {"Hobart": (["7000"], (-42.88, 147.33)),
                                      "Launceston": (["7250"], (-41.44, 147.14))}},
    "ACT": {"weight": 2,  "cities": {"Canberra": (["2600", "2612"], (-35.28, 149.13))}},
    "NT":  {"weight": 1,  "cities": {"Darwin": (["0800", "0810"], (-12.46, 130.84))}},
}


CUSTOMER_FIELDS = ["customer_id", "full_name", "date_of_birth", "gender", "city", "state",
                   "postcode", "employment_type", "annual_income", "account_open_date",
                   "kyc_status", "customer_status", "home_device_id", "home_device_type", "home_ip"]


def pick_location(rng):

    state = rng.choices(list(STATES), weights=[s["weight"] for s in STATES.values()])[0]
    city = rng.choice(list(STATES[state]["cities"]))
    postcodes, centre = STATES[state]["cities"][city]
    return state, city, rng.choice(postcodes), centre


def make_customer(i, rng, fake):

    state, city, postcode, _ = pick_location(rng)
    age = rng.randint(21, 75)
    dob = date.today() - timedelta(days=age * 365 + rng.randint(0, 364))
    return {
        "customer_id": f"CUST{i:05d}",
        "full_name": fake.name(),
        "date_of_birth": dob.isoformat(),
        "gender": rng.choice(["M", "F"]),
        "city": city,
        "state": state,
        "postcode": postcode,
        "employment_type": rng.choices(["SALARIED", "SELF_EMPLOYED", "CONTRACT"], [70, 20, 10])[0],
        "annual_income": rng.randrange(45000, 220001, 500),
        "account_open_date": (date(2005, 1, 1) + timedelta(days=rng.randint(0, 7300))).isoformat(),
        "kyc_status": rng.choices(["VERIFIED", "PENDING"], [92, 8])[0],
        "customer_status": rng.choices(["ACTIVE", "INACTIVE"], [90, 10])[0],
        "home_device_id": f"DEV{rng.getrandbits(40):010x}",
        "home_device_type": rng.choice(["ANDROID", "IOS", "WEB"]),
        "home_ip": fake.ipv4_public(),
    }


def make_bureau_row(cust, rng, report_date):

    score = int(min(900, max(350, rng.gauss(700, 90))))
    return {
        "CUSTOMER_ID": cust["customer_id"],
        "CREDIT_SCORE": score,
        "TOTAL_ACCOUNTS": rng.randint(1, 10),
        "ACTIVE_LOANS": rng.randint(0, 5),
        "PAST_DEFAULTS": rng.choices([0, 1, 2, 3], [80, 12, 6, 2])[0],
        "ENQUIRIES_LAST_6M": rng.randint(0, 9),
        "BUREAU_SOURCE": rng.choice(["EQUIFAX", "EXPERIAN", "ILLION"]),
        "REPORT_DATE": report_date.isoformat(),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--customers", type=int, default=20000)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    rng = random.Random(args.seed)
    fake = Faker("en_AU")
    Faker.seed(args.seed)

    DATA_DIR.mkdir(exist_ok=True)

    customers = [make_customer(i, rng, fake) for i in range(1, args.customers + 1)]

    with open(DATA_DIR / "customers.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CUSTOMER_FIELDS)
        w.writeheader()
        w.writerows(customers)

    today = date.today()
    with open(DATA_DIR / "credit_bureau.csv", "w", newline="") as f:
        rows = [make_bureau_row(c, rng, today) for c in customers]
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    print(f"Wrote {len(customers):,} customers and {len(rows):,} bureau rows to {DATA_DIR}")


if __name__ == "__main__":
    main()
