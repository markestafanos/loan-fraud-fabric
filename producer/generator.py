"""
generator.py
------------
Creates loan-application events (JSON with customer /
application / device blocks) and PLANTS known fraud so we can measure detection.
Every planted fraud application is written to data/planted_fraud.csv (the "answer key").
The label is NOT put inside the event - the detection rules never see the answer.
Planted fraud scenarios (about 6% of applications):
  INCOME_MISMATCH   loan asked for is 12-30x the customer's yearly income
  OFFSHORE_DEVICE   application comes from a device located outside Australia
  SYNTHETIC_ID      brand-new identity: account opened days ago, KYC pending, big loan, online
  UNDERAGE          applicant is under 18
  DEVICE_FARM       one device submits applications for 4 different customers in ~2 minutes
  APPLICATION_BURST one customer fires 4-5 applications in ~2 minutes
  STEALTH           fraud that looks normal - no rule should catch it (keeps the test honest)
"""

import csv
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from faker import Faker

from reference_data import STATES, DATA_DIR, make_customer


PRODUCTS = {
    "PERSONAL":  (["Medical", "Debt consolidation", "Travel"], 5000, 50000, 1.0),
    "CAR":       (["New car", "Used car"], 10000, 90000, 1.5),
    "EDUCATION": (["Undergraduate", "Postgraduate", "Diploma"], 5000, 60000, 1.0),
    "BUSINESS":  (["Equipment", "Working capital", "Expansion"], 20000, 500000, 4.0),
    "HOME":      (["Purchase", "Refinance", "Renovation"], 200000, 1500000, 7.0),
}

PRODUCT_WEIGHTS = [30, 25, 10, 10, 25]


SCENARIOS = {
    "INCOME_MISMATCH": 25, "OFFSHORE_DEVICE": 20, "SYNTHETIC_ID": 20, "UNDERAGE": 5,
    "DEVICE_FARM": 15, "APPLICATION_BURST": 10, "STEALTH": 5,
}


OFFSHORE = [(6.52, 3.38), (55.75, 37.62), (-6.21, 106.85), (44.43, 26.10),
            (14.60, 120.98), (-23.55, -46.63), (25.20, 55.27)]


def iso(ts):

    return ts.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class EventGenerator:


    def __init__(self, fraud_rate=0.06, seed=7, truth_path=None):

        self.rng = random.Random(seed)
        self.fake = Faker("en_AU")
        Faker.seed(seed)
        self.fraud_rate = fraud_rate
        with open(DATA_DIR / "customers.csv") as f:
            self.customers = list(csv.DictReader(f))
        self.app_seq = 0
        self.new_cust_seq = 900000
        self.pending = []
        self.truth_path = Path(truth_path or DATA_DIR / "planted_fraud.csv")
        if not self.truth_path.exists():
            with open(self.truth_path, "w", newline="") as f:
                csv.writer(f).writerow(["application_id", "scenario", "event_ts"])


    def _next_app_id(self):
        self.app_seq += 1

        return f"APP{datetime.now(timezone.utc):%m%d%H%M}{self.app_seq:06d}"

    def _jitter(self, lat, lon, km=15):

        d = km / 111
        return round(lat + self.rng.uniform(-d, d), 6), round(lon + self.rng.uniform(-d, d), 6)

    def _city_centre(self, cust):

        return STATES[cust["state"]]["cities"][cust["city"]][1]

    def _normal_amount(self, product, income):
        purposes, lo, hi, mult = PRODUCTS[product]
        amount = self.rng.randint(lo, hi)
        cap = int(income * mult)
        if amount > cap:
            amount = max(int(cap * self.rng.uniform(0.6, 1.0)), 1000)
        return round(amount, -2)

    def _event(self, now, cust, product=None, amount=None, channel=None, device=None):


        product = product or self.rng.choices(list(PRODUCTS), PRODUCT_WEIGHTS)[0]
        income = int(cust["annual_income"])
        lat, lon = self._jitter(*self._city_centre(cust))
        device = device or {
            "device_id": cust["home_device_id"], "device_type": cust["home_device_type"],
            "ip_address": cust["home_ip"], "latitude": lat, "longitude": lon,
        }
        channel = channel or self.rng.choices(["MOBILE", "WEB", "BRANCH"], [50, 35, 15])[0]
        return {
            "event_id": f"EVT{self.rng.getrandbits(48):012x}",
            "event_ts": iso(now),

            "customer": {k: cust[k] for k in ["customer_id", "full_name", "date_of_birth", "gender",
                                              "city", "state", "postcode", "employment_type",
                                              "account_open_date", "kyc_status", "customer_status"]}
                        | {"annual_income": income},
            "application": {
                "application_id": self._next_app_id(),
                "channel": channel,
                "loan_product": product,
                "purpose": self.rng.choice(PRODUCTS[product][0]),

                "requested_amount": amount if amount is not None else self._normal_amount(product, income),

                "tenure_months": self.rng.choice([12, 24, 36, 60] if product != "HOME" else [240, 300, 360]),
                "interest_rate": round(self.rng.uniform(5.5, 15.5), 2),
                "branch_cd": self.rng.choice(["001", "034", "098", "076", "089"]),
                "application_status": "SUBMITTED",
            },
            "device": {
                "device_id": device["device_id"],
                "device_type": device["device_type"],
                "os_version": self.rng.choice(["15", "16", "17", "18"]),
                "browser": self.rng.choice(["CHROME", "EDGE", "SAFARI", "FIREFOX"]),
                "ip_address": device["ip_address"],
                "latitude": device["latitude"],
                "longitude": device["longitude"],
            },
        }

    def _new_identity(self, now, age=None, opened_days_ago=None):

        self.new_cust_seq += 1
        c = make_customer(self.new_cust_seq, self.rng, self.fake)
        if age is not None:
            c["date_of_birth"] = (now.date() - timedelta(days=age * 365 + self.rng.randint(10, 300))).isoformat()
        if opened_days_ago is not None:
            c["account_open_date"] = (now.date() - timedelta(days=opened_days_ago)).isoformat()
            c["kyc_status"] = "PENDING"
        return c


    def _plant(self, now, scenario):
        """Returns a list of (due_time, event) for one planted scenario."""
        cust = self.rng.choice(self.customers)
        income = int(cust["annual_income"])
        if scenario == "INCOME_MISMATCH":
            return [(now, self._event(now, cust, "PERSONAL" if self.rng.random() < .5 else "BUSINESS",
                                      amount=round(income * self.rng.uniform(12, 30), -2)))]
        if scenario == "OFFSHORE_DEVICE":
            lat, lon = self._jitter(*self.rng.choice(OFFSHORE), km=30)
            dev = {"device_id": f"DEV{self.rng.getrandbits(40):010x}", "device_type": "WEB",
                   "ip_address": self.fake.ipv4_public(), "latitude": lat, "longitude": lon}
            return [(now, self._event(now, cust, channel="WEB", device=dev))]
        if scenario == "SYNTHETIC_ID":
            ident = self._new_identity(now, opened_days_ago=self.rng.randint(1, 20))
            return [(now, self._event(now, ident, "PERSONAL", amount=self.rng.randrange(60000, 250000, 500),
                                      channel=self.rng.choice(["WEB", "MOBILE"])))]
        if scenario == "UNDERAGE":
            ident = self._new_identity(now, age=self.rng.randint(15, 17))
            return [(now, self._event(now, ident, "CAR", channel="MOBILE"))]
        if scenario == "DEVICE_FARM":
            lat, lon = self._jitter(*self._city_centre(cust))
            dev = {"device_id": f"DEV{self.rng.getrandbits(40):010x}", "device_type": "ANDROID",
                   "ip_address": self.fake.ipv4_public(), "latitude": lat, "longitude": lon}
            victims = self.rng.sample(self.customers, 4)
            out, t = [], now
            for v in victims:
                out.append((t, self._event(t, v, "PERSONAL", channel="MOBILE", device=dev)))
                t += timedelta(seconds=self.rng.randint(15, 40))
            return out
        if scenario == "APPLICATION_BURST":
            out, t = [], now
            for _ in range(self.rng.randint(4, 5)):
                out.append((t, self._event(t, cust, "PERSONAL", channel="WEB")))
                t += timedelta(seconds=self.rng.randint(10, 30))
            return out

        return [(now, self._event(now, cust, "PERSONAL", amount=round(income * 0.9, -2)))]


    def tick(self, now=None):
        """Call once per send slot. Returns a list of (event, scenario_or_None) due now."""
        now = now or datetime.now(timezone.utc)

        if self.rng.random() < self.fraud_rate:
            scenario = self.rng.choices(list(SCENARIOS), list(SCENARIOS.values()))[0]
            for due, ev in self._plant(now, scenario):
                self.pending.append((due, ev, scenario))
        else:
            self.pending.append((now, self._event(now, self.rng.choice(self.customers)), None))
        due_now = [p for p in self.pending if p[0] <= now]
        self.pending = [p for p in self.pending if p[0] > now]
        out = []
        for _, ev, scenario in due_now:
            ev["event_ts"] = iso(now)
            out.append((ev, scenario))
            if scenario:
                with open(self.truth_path, "a", newline="") as f:
                    csv.writer(f).writerow([ev["application"]["application_id"], scenario, ev["event_ts"]])
        return out
