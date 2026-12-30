#!/usr/bin/env python3
"""
Synthetic CDR + financial data generator (DUMMY DATA ONLY).

Every person, number, account and amount is randomly generated. Any resemblance
to real people or real records is coincidental.

Outputs (default folder: synthetic_data/)
  data/   files you UPLOAD to the system
  eval/   the answer key + messy-data log. NEVER load these into the app;
          they are only used by the evaluation script to score the system.

Usage:  python generate_data.py --seed 42
Needs:  pandas
"""
import argparse
import json
import random
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

CITIES = {
    "Lagos": (6.5244, 3.3792), "Abuja": (9.0765, 7.3986), "Kano": (12.0022, 8.5920),
    "Kaduna": (10.5105, 7.4165), "Port Harcourt": (4.8156, 7.0498), "Ibadan": (7.3775, 3.9470),
    "Maiduguri": (11.8333, 13.1500), "Potiskum": (11.7130, 11.0790), "Jos": (9.8965, 8.8583),
    "Seme Border": (6.4167, 2.8833), "Idiroko Border": (6.7167, 2.9667), "Onitsha": (6.1498, 6.7880),
}
ROUTES = [("Lagos", "Kano"), ("Seme Border", "Lagos"), ("Port Harcourt", "Abuja"),
          ("Idiroko Border", "Ibadan"), ("Maiduguri", "Kaduna"), ("Onitsha", "Lagos")]
FIRST = ["Musa", "Ibrahim", "Chinedu", "Emeka", "Adebayo", "Tunde", "Aisha", "Fatima", "Ngozi", "Chioma",
         "Yusuf", "Abubakar", "Bola", "Funke", "Sani", "Hauwa", "Ifeanyi", "Obinna", "Kemi", "Danladi"]
LAST = ["Bello", "Okafor", "Adeyemi", "Suleiman", "Eze", "Balogun", "Yakubu", "Nwosu", "Lawal", "Okonkwo",
        "Garba", "Ogunleye", "Umar", "Chukwu", "Danjuma", "Afolabi", "Mohammed", "Onyeka", "Abdullahi", "Salami"]
BANKS = ["Access Bank", "GTBank", "First Bank", "UBA", "Zenith Bank", "Fidelity Bank",
         "Sterling Bank", "Opay", "Palmpay", "Moniepoint"]
PREFIXES = ["803", "806", "810", "813", "816", "703", "706", "708", "805", "807", "811", "901", "902", "812"]
CHANNELS = ["Bank transfer", "Mobile money", "POS", "USSD"]
NARRATIONS = ["rent", "school fees", "goods", "transfer", "gift", "supplies", "fuel", "family support", ""]
HOUR_WEIGHTS = [1, 1, 1, 1, 1, 2, 4, 6, 8, 9, 9, 9, 8, 8, 8, 8, 9, 10, 10, 9, 7, 5, 3, 2]
REPORT_THRESHOLD = 5_000_000  # illustrative figure used only for the structuring scenario


def digits(n):
    return "".join(random.choice("0123456789") for _ in range(n))


def name_variant(name):
    f, l = name.split(" ", 1)
    return random.choice([f"{l} {f}", f"{f[0]}. {l}", f"{f} {l[:-1]}", f"{f.upper()} {l.upper()}"])


class Gen:
    def __init__(self, start, days):
        self.start, self.days = start, days
        self.cdr, self.txn, self.accounts = [], [], []
        self.used = set()
        self.key = {"networks": [], "scenarios": []}

    # ---------- helpers ----------
    def uniq(self, fn):
        while True:
            v = fn()
            if v not in self.used:
                self.used.add(v)
                return v

    def new_ids(self, t, imei=None):
        return {"from": t,
                "msisdn": self.uniq(lambda: "234" + random.choice(PREFIXES) + digits(7)),
                "imsi": self.uniq(lambda: "62120" + digits(10)),
                "imei": imei or self.uniq(lambda: digits(15))}

    def ident_at(self, p, t):
        for e in reversed(p["ids"]):
            if e["from"] <= t:
                return e
        return p["ids"][0]

    def rand_time(self):
        d = random.randrange(self.days)
        h = random.choices(range(24), HOUR_WEIGHTS)[0]
        return self.start + timedelta(days=d, hours=h, minutes=random.randrange(60), seconds=random.randrange(60))

    def make_acct(self, pid, holder, bank=None):
        a = {"pid": pid, "account_number": self.uniq(lambda: digits(10)),
             "bank": bank or random.choice(BANKS), "holder_name": holder}
        self.accounts.append(a)
        return a

    def acct(self, p, p2=0.0):
        return p["acct2"] if p.get("acct2") and random.random() < p2 else p["acct"]

    # ---------- reference data ----------
    def make_sites(self):
        self.sites, self.sites_by_city = [], {}
        for city, (lat, lon) in CITIES.items():
            ids = []
            for i in range(1, 5):
                sid = f"{city[:3].upper()}-{i:02d}"
                self.sites.append({"site_id": sid, "latitude": round(lat + random.uniform(-0.05, 0.05), 5),
                                   "longitude": round(lon + random.uniform(-0.05, 0.05), 5), "area": city})
                ids.append(sid)
            self.sites_by_city[city] = ids

    def make_people(self, n):
        self.people = []
        for i in range(n):
            city = random.choice(list(CITIES))
            name = f"{random.choice(FIRST)} {random.choice(LAST)}"
            pid = f"P{i:04d}"
            p = {"pid": pid, "name": name, "city": city, "cities": [city], "role": None, "net": None,
                 "ids": [self.new_ids(self.start)], "acct": self.make_acct(pid, name)}
            self.people.append(p)
        for p in self.people:
            same = [q for q in self.people if q["city"] == p["city"] and q is not p]
            others = [q for q in self.people if q is not p]
            p["circle"] = random.sample(same, min(len(same), random.randint(4, 9))) + random.sample(others, 2)

    # ---------- record builders ----------
    def call(self, a, b, t, rtype=None):
        ea, eb = self.ident_at(a, t), self.ident_at(b, t)
        rtype = rtype or ("SMS" if random.random() < 0.15 else "VOICE")
        dur = 0 if rtype == "SMS" else max(5, int(random.lognormvariate(4.6, 0.9)))
        city = random.choice(a["cities"]) if len(a["cities"]) > 1 or random.random() > 0.05 else random.choice(list(CITIES))
        self.cdr.append({"a_number": ea["msisdn"], "b_number": eb["msisdn"], "start_time": t,
                         "duration_sec": dur, "record_type": rtype, "imei": ea["imei"], "imsi": ea["imsi"],
                         "cell_site_id": random.choice(self.sites_by_city[city])})

    def pay(self, sender, benef, amount, t, channel=None, narration=None):
        row = {"sender_account": sender["account_number"], "beneficiary_account": benef["account_number"],
               "amount_ngn": round(amount, -2), "txn_time": t,
               "channel": channel or random.choice(CHANNELS),
               "narration": random.choice(NARRATIONS) if narration is None else narration}
        self.txn.append(row)
        return {k: str(v) for k, v in row.items()}

    # ---------- background noise ----------
    def background(self, n_calls, n_txns):
        for _ in range(n_calls):
            a = random.choice(self.people)
            self.call(a, random.choice(a["circle"]), self.rand_time())
        for _ in range(n_txns):
            a = random.choice(self.people)
            b = random.choice(a["circle"]) if random.random() < 0.7 else random.choice(self.people)
            self.pay(self.acct(a), self.acct(b), random.lognormvariate(9.6, 1.2), self.rand_time())

    # ---------- planted networks and scenarios ----------
    def plant(self, n_networks=6):
        pool = [p for p in self.people]
        random.shuffle(pool)
        nets = {}
        for k in range(n_networks):
            nid, route = f"N{k + 1}", ROUTES[k % len(ROUTES)]
            roles = ["boss"] + ["handler"] * 2 + ["courier"] * 5 + ["financier"]
            members = []
            for r in roles:
                p = pool.pop()
                p.update(role=r, net=nid, cities=list(route),
                         city=route[0] if r in ("boss", "financier") else random.choice(route))
                if random.random() < 0.5:  # second account, different bank, spelling variant
                    banks = [b for b in BANKS if b != p["acct"]["bank"]]
                    p["acct2"] = self.make_acct(p["pid"], name_variant(p["name"]), random.choice(banks))
                members.append(p)
            nets[nid] = {"boss": members[0], "handlers": members[1:3], "couriers": members[3:8], "financier": members[8]}
            self.key["networks"].append({
                "network_id": nid, "members": [{"pid": m["pid"], "role": m["role"], "name": m["name"]} for m in members]})

        # identity changes must exist BEFORE any call is generated, so calls follow the right number
        for nid in ("N1", "N3"):
            self.sim_swap(nid, nets[nid]["couriers"][0])
        for nid in ("N2", "N4"):
            self.reused_number(nid, nets[nid]["couriers"][0])
        self.nets = nets

    def activity(self):
        """Network calls/payments and the financial scenarios (run after identities are final)."""
        nets = self.nets
        for nid, n in nets.items():
            self.network_activity(nid, n)
        for nid, n in nets.items():
            self.fund_trail(nid, n)
        for nid in ("N1", "N4"):
            self.fund_trail(nid, nets[nid])
        for nid in ("N1", "N3", "N5", "N6"):
            self.burst_then_transfer(nid, nets[nid])
        for nid in ("N2", "N5"):
            self.structuring(nid, nets[nid])

    def network_activity(self, nid, n):
        edges = [(n["boss"], h, random.randint(80, 140)) for h in n["handlers"]]
        edges += [(n["handlers"][0 if i < 3 else 1], c, random.randint(40, 90)) for i, c in enumerate(n["couriers"])]
        edges += [(n["boss"], n["financier"], random.randint(15, 30))]
        for a, b, cnt in edges:
            for _ in range(cnt):
                x, y = (a, b) if random.random() < 0.5 else (b, a)
                self.call(x, y, self.rand_time())
        for h in n["handlers"]:  # regular smaller flows
            for _ in range(random.randint(2, 3)):
                self.pay(self.acct(n["financier"], 0.3), self.acct(h, 0.3), random.randint(40, 120) * 5000,
                         self.rand_time(), narration="")
        for i, c in enumerate(n["couriers"]):
            for _ in range(random.randint(6, 10)):
                self.pay(self.acct(n["handlers"][0 if i < 3 else 1]), self.acct(c), random.randint(6, 24) * 5000,
                         self.rand_time(), narration="")

    def sim_swap(self, nid, p):
        d = self.start + timedelta(days=random.randint(30, 60))
        old = self.ident_at(p, d)
        new = self.new_ids(d, imei=old["imei"])  # same handset, new SIM and number
        new["reg_name"] = name_variant(p["name"])
        p["ids"].append(new)
        self.key["scenarios"].append({"type": "SIM_SWAP", "network": nid, "pid": p["pid"], "swap_time": str(d),
                                      "old_msisdn": old["msisdn"], "new_msisdn": new["msisdn"], "shared_imei": old["imei"]})

    def reused_number(self, nid, m):
        x = random.choice([p for p in self.people if p["net"] is None])
        d = self.start + timedelta(days=random.randint(45, 70))
        x_old, m_old = self.ident_at(x, d), self.ident_at(m, d)
        x_new = self.new_ids(d, imei=x_old["imei"])
        x["ids"].append(x_new)  # innocent subscriber moves to a new number
        m["ids"].append({"from": d, "msisdn": x_old["msisdn"], "imsi": self.uniq(lambda: "62120" + digits(10)),
                         "imei": m_old["imei"]})  # network member takes over the old number
        self.key["scenarios"].append({"type": "REUSED_NUMBER", "network": nid, "msisdn": x_old["msisdn"],
                                      "previous_subscriber": x["pid"], "new_subscriber": m["pid"], "change_time": str(d),
                                      "previous_subscriber_new_msisdn": x_new["msisdn"],
                                      "new_subscriber_old_msisdn": m_old["msisdn"]})

    def fund_trail(self, nid, n):
        mules = random.sample([p for p in self.people if p["net"] is None], 2)
        path = [n["financier"], n["handlers"][0], n["couriers"][0], *mules]
        t, amt, hops = self.start + timedelta(days=random.randint(5, 80), hours=random.randint(8, 16)), random.randint(2000, 8000) * 1000, []
        for a, b in zip(path, path[1:]):
            hops.append(self.pay(self.acct(a, 0.3), self.acct(b, 0.3), amt, t, "Bank transfer", "payment"))
            t += timedelta(hours=random.randint(1, 36))
            amt *= random.uniform(0.98, 0.995)
        self.key["scenarios"].append({"type": "MULTI_HOP_TRAIL", "network": nid, "hops": hops})

    def burst_then_transfer(self, nid, n):
        t = self.start + timedelta(days=random.randint(20, 80), hours=random.randint(14, 20))
        count = random.randint(25, 45)
        for _ in range(count):
            x, y = random.sample([n["boss"], n["handlers"][0]], 2)
            self.call(x, y, t - timedelta(minutes=random.randint(5, 24 * 60)), "VOICE")
        row = self.pay(self.acct(n["boss"]), self.acct(n["handlers"][0]), random.randint(6000, 15000) * 1000,
                       t, "Bank transfer", "")
        self.key["scenarios"].append({"type": "CALL_BURST_BEFORE_TRANSFER", "network": nid, "calls_in_24h": count,
                                      "transfer": row, "burst_end": str(t),
                                      "numbers": [self.ident_at(n["boss"], t)["msisdn"],
                                                  self.ident_at(n["handlers"][0], t)["msisdn"]]})

    def structuring(self, nid, n):
        t = self.start + timedelta(days=random.randint(10, 75), hours=9)
        rows = []
        for _ in range(random.randint(5, 7)):
            amt = random.uniform(0.92, 0.998) * REPORT_THRESHOLD
            rows.append(self.pay(self.acct(n["couriers"][1]), self.acct(n["financier"]), amt,
                                 t + timedelta(hours=random.randint(0, 72)), "Cash deposit", ""))
        self.key["scenarios"].append({"type": "STRUCTURING", "network": nid, "illustrative_threshold": REPORT_THRESHOLD,
                                      "deposits": rows})

    def finalize_key(self):
        """Ground truth: every case where one person moved to a different number (same handset)."""
        ch = []
        for p in self.people:
            for old, new in zip(p["ids"], p["ids"][1:]):
                if old["msisdn"] != new["msisdn"]:
                    ch.append({"pid": p["pid"], "old_msisdn": old["msisdn"], "new_msisdn": new["msisdn"],
                               "imei": old["imei"], "time": str(new["from"])})
        self.key["identity_changes"] = ch
        self.key["people"] = [{"pid": p["pid"], "city": p["city"], "cities": p["cities"], "role": p["role"],
                               "msisdns": [e["msisdn"] for e in p["ids"]]} for p in self.people]
        by_pid = {p["pid"]: p for p in self.people}
        accts = {}
        for a in self.accounts:
            accts.setdefault(a["pid"], []).append(a["account_number"])
        for net in self.key["networks"]:
            for m in net["members"]:
                p = by_pid[m["pid"]]
                m["msisdns"] = [e["msisdn"] for e in p["ids"]]
                m["accounts"] = accts.get(m["pid"], [])

    # ---------- reference tables ----------
    def registrations(self):
        rows = []
        for p in self.people:
            for i, e in enumerate(p["ids"]):
                nxt = p["ids"][i + 1]["from"] if i + 1 < len(p["ids"]) else None
                rows.append({"msisdn": e["msisdn"], "subscriber_name": e.get("reg_name", p["name"]),
                             "valid_from": e["from"].strftime("%Y-%m-%d"),
                             "valid_to": nxt.strftime("%Y-%m-%d") if nxt else ""})
        return pd.DataFrame(rows)


# ---------- messy-file generation ----------
def fmt_phone(n):
    local = n[3:]
    return random.choice([f"+{n}", n, f"0{local}", local, f"0{local[:3]} {local[3:6]} {local[6:]}",
                          f"+234-{local[:3]}-{local[3:6]}-{local[6:]}"])


def fmt_dt(t):
    return random.choice([t.strftime("%Y-%m-%d %H:%M:%S"), t.strftime("%d/%m/%Y %H:%M"),
                          t.strftime("%d-%b-%Y %I:%M %p")])


def fmt_amount(a):
    if a == "":
        return ""
    return random.choice([f"{a:,.2f}", f"\u20a6{a:,.0f}", f"NGN {a:.0f}", f"{a:.2f}"])


def add_noise(m, seed, blank_col, blank_frac):
    """Blank a few values in a required column, then append exact duplicates and shuffle."""
    bad = m.sample(frac=blank_frac, random_state=seed).index
    m.loc[bad, blank_col] = ""
    dups = m.sample(frac=0.03, random_state=seed + 1)
    out = pd.concat([m, dups]).sample(frac=1, random_state=seed + 2).reset_index(drop=True)
    return out, len(dups), len(bad)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--people", type=int, default=300)
    ap.add_argument("--calls", type=int, default=9000)
    ap.add_argument("--txns", type=int, default=2500)
    ap.add_argument("--days", type=int, default=90)
    ap.add_argument("--start", default="2026-09-01")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="synthetic_data")
    a = ap.parse_args()
    random.seed(a.seed)

    g = Gen(datetime.strptime(a.start, "%Y-%m-%d"), a.days)
    g.make_sites()
    g.make_people(a.people)
    g.plant()
    g.background(a.calls, a.txns)
    g.activity()
    g.finalize_key()

    cdr = pd.DataFrame(g.cdr).sort_values("start_time").reset_index(drop=True)
    txn = pd.DataFrame(g.txn).sort_values("txn_time").reset_index(drop=True)
    acc = pd.DataFrame(g.accounts)[["account_number", "bank", "holder_name"]]
    key_accounts = pd.DataFrame(g.accounts)  # includes pid, for the answer key only

    data, ev = Path(a.out) / "data", Path(a.out) / "eval"
    data.mkdir(parents=True, exist_ok=True)
    ev.mkdir(parents=True, exist_ok=True)

    # clean files (ISO timestamps)
    cdr_out, txn_out = cdr.copy(), txn.copy()
    cdr_out["start_time"] = cdr_out["start_time"].dt.strftime("%Y-%m-%d %H:%M:%S")
    txn_out["txn_time"] = txn_out["txn_time"].dt.strftime("%Y-%m-%d %H:%M:%S")
    cdr_out.to_csv(data / "cdr_clean.csv", index=False)
    txn_out.to_csv(data / "transactions_clean.csv", index=False)
    pd.DataFrame(g.sites).to_csv(data / "cell_sites.csv", index=False)
    acc.to_csv(data / "accounts.csv", index=False)
    g.registrations().to_csv(data / "subscriber_registrations.csv", index=False)

    # messy CDR
    m = cdr.copy().astype(object)
    m["a_number"] = cdr["a_number"].map(fmt_phone)
    m["b_number"] = cdr["b_number"].map(fmt_phone)
    m["start_time"] = cdr["start_time"].map(fmt_dt)
    m.loc[m.sample(frac=0.02, random_state=a.seed).index, "imei"] = ""
    m, cdr_dups, cdr_bad = add_noise(m, a.seed, "b_number", 0.003)
    m.to_csv(data / "cdr_messy.csv", index=False, encoding="utf-8")
    m.drop(columns=["start_time"]).to_csv(data / "cdr_missing_column.csv", index=False)

    # messy transactions
    t = txn.copy().astype(object)
    t["txn_time"] = txn["txn_time"].map(fmt_dt)
    t["amount_ngn"] = txn["amount_ngn"].map(fmt_amount)
    for col in ("sender_account", "beneficiary_account"):  # spreadsheet-style loss of leading zeros
        t[col] = t[col].map(lambda s: s.lstrip("0") if random.random() < 0.05 else s)
    t, txn_dups, txn_bad = add_noise(t, a.seed + 10, "amount_ngn", 0.003)
    t.to_csv(data / "transactions_messy.csv", index=False, encoding="utf-8")

    # KYC-style links (account <-> current phone number) for about half of the people.
    # Uses its own random stream so every other file stays identical for a given seed.
    rng = random.Random(a.seed + 7)
    kyc = [{"account_number": p["acct"]["account_number"], "msisdn": p["ids"][-1]["msisdn"], "source": "KYC"}
           for p in g.people if rng.random() < 0.5]
    pd.DataFrame(kyc).to_csv(data / "kyc_links.csv", index=False)

    # evaluation-only files
    g.key["accounts_by_person"] = key_accounts.to_dict("records")
    (ev / "answer_key.json").write_text(json.dumps(g.key, indent=2, default=str))
    (ev / "messy_log.json").write_text(json.dumps({
        "cdr_messy": {"source_rows": len(cdr), "duplicate_rows_added": cdr_dups, "rows_with_blank_b_number": cdr_bad},
        "transactions_messy": {"source_rows": len(txn), "duplicate_rows_added": txn_dups, "rows_with_blank_amount": txn_bad},
        "cdr_missing_column": "start_time column removed: validation must reject",
        "notes": "Phone formats, date formats, amount formats and lost leading zeros are mixed on purpose."}, indent=2))

    kinds = {}
    for s in g.key["scenarios"]:
        kinds[s["type"]] = kinds.get(s["type"], 0) + 1
    print(f"CDR rows: {len(cdr)} | transactions: {len(txn)} | people: {len(g.people)} | accounts: {len(acc)}")
    print(f"Planted networks: {len(g.key['networks'])} | scenarios: {kinds}")
    print(f"Messy CDR duplicates: {cdr_dups}, blank B-number: {cdr_bad} | "
          f"messy txn duplicates: {txn_dups}, blank amount: {txn_bad}")
    print(f"Files written to {Path(a.out).resolve()}")


if __name__ == "__main__":
    main()
