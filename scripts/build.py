import json, csv, sys, datetime, collections, os

d = json.load(open(sys.argv[1]))
OUT = sys.argv[2]
os.makedirs(OUT, exist_ok=True)
W = {t: a.lower() for t, a in d["wallets"].items()}
C = d["contracts"]

from classify import classify

# Each contract gets a base name (its role) and a plain-language description from its interface.
BASE, DESC, ROLE = {}, {}, {}
for a, c in C.items():
    if c.get("is_contract"):
        BASE[a], ROLE[a], DESC[a] = classify(a, c)
for a, c in C.items():  # a proxy takes its implementation's name
    impl = (c.get("impl") or "").lower()
    if impl in BASE:
        BASE[a] = BASE[impl] + " (proxy)"; ROLE[a] = "Proxy"
        DESC[a] = "Upgradeable proxy: users call this address, and it forwards every call to the " + BASE[impl] + " implementation."
# Number redeployments: same team + same base name -> v1, v2, ... in deploy order
LABEL = {}
groups = collections.defaultdict(list)
for a, c in sorted(C.items(), key=lambda x: x[1].get("deploy_ts") or 0):
    if a in BASE and c.get("deployed_by"):
        groups[(c["deployed_by"], BASE[a])].append(a)
for (team, base), al in groups.items():
    for i, a in enumerate(al):
        LABEL[a] = (f"{base} v{i+1}" if len(al) > 1 else base, ROLE[a])
for a in BASE:
    LABEL.setdefault(a, (BASE[a], ROLE[a]))
INFER = {  # selector -> (display name, what it appears to do)
    "0x20bb2437": ("fn 0x20bb2437(bytes32,address)", "Registers a bytes32 id against an address"),
    "0xf3d197fc": ("fn 0xf3d197fc(…)", "Creates a financing request: amount, dates, terms hash, 60-day term"),
    "0xb58495b9": ("fn 0xb58495b9(…)", "Admin configuration call"),
    "0xacf104de": ("fn 0xacf104de(…)", "Admin configuration call"),
    "0xc4a2bfc6": ("fn 0xc4a2bfc6(uint,uint,uint)", "Sets agent mandate: mode, spend limit, expiry"),
    "0xfa3e21bb": ("fn 0xfa3e21bb(…)", "Mandate setup call"),
    "0x833d5d6c": ("fn 0x833d5d6c(bytes32,uint)", "Sets a parameter for an asset class, in basis points"),
    "0x7c974cd8": ("fn 0x7c974cd8(bytes32,address,…)", "Registers an asset: symbol, token address, asset class"),
    "0xbf4d7a0b": ("fn 0xbf4d7a0b(…)", "Posts a valuation for an asset: amount, bps parameters, hash"),
    "0x7f39de93": ("fn 0x7f39de93(…)", "Opens a loan for a borrower and mints tLOAN"),
    "0x12574f1f": ("fn 0x12574f1f(…)", "Settles a batch of token transfers"),
    "0xec3c849d": ("fn 0xec3c849d(uint,uint,uint)", "Closes a loan (emits LoanClosed)"),
}
def label(a):
    if not a: return ""
    a = a.lower()
    for t, w in W.items():
        if a == w: return f"Team {t} wallet"
    if a == "0x" + "0"*40: return "0x0 (mint/burn)"
    if a in LABEL: return LABEL[a][0]
    c = C.get(a)
    if c and c.get("name"):
        return f"{c['name']} ({c.get('symbol')})" if c.get("symbol") else c["name"]
    if c and not c["is_contract"]: return "EOA " + a[:6] + "…" + a[-4:]
    return a[:6] + "…" + a[-4:]

def iso(ts): return datetime.datetime.fromtimestamp(int(ts), datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

def fmt(v, ty=""):
    if isinstance(v, list): return "[" + ", ".join(fmt(x, ty.rstrip("[]")) for x in v[:6]) + (", …" if len(v) > 6 else "") + "]"
    s = str(v)
    if ty == "address" or (s.startswith("0x") and len(s) == 42): return label(s)
    if ty.startswith("bytes32") and s.startswith("0x"):
        b = bytes.fromhex(s[2:]).rstrip(b"\0")
        if b and all(32 <= c < 127 for c in b): return '"' + b.decode() + '"'
        return s[:10] + "…"
    if s.isdigit():
        n = int(s)
        if n >= 10**15: return f"{n/1e18:,.4g}e18" if n / 1e18 < 1e6 else f"{n/1e18:,.0f}e18"
        if 1.7e9 < n < 1.9e9: return iso(n)[:16].replace("T", " ")
        return f"{n:,}"
    return s if len(s) < 40 else s[:38] + "…"

def heuristic(inp):
    words = [inp[i:i + 64] for i in range(10, len(inp), 64)][:8]
    out = []
    for w in words:
        n = int(w, 16)
        if w[:24] == "0" * 24 and n > 2**100: out.append(label("0x" + w[24:]))
        elif n < 2**64: out.append(fmt(str(n)))
        elif n > 10**15 and n < 10**40: out.append(fmt(str(n)))
        else:
            b = bytes.fromhex(w).rstrip(b"\0")
            out.append('"' + b.decode() + '"' if b and all(32 <= c < 127 for c in b) else w[:8] + "…")
    return ", ".join(out)

raw = json.load(open(sys.argv[3]))
inputs = {x["hash"]: x["input"] for T in raw["txs"].values() for x in T["txlist"]}
evs_by_tx = collections.defaultdict(collections.Counter)
for e in d["events"]:
    evs_by_tx[e["hash"]][(e["decoded"]["sig"] or "event " + e["decoded"]["topic0"][:10]).split("(")[0]] += 1

rows = []
for t in sorted(d["txs"], key=lambda x: int(x["timeStamp"])):
    c = t["call"]; sel = (inputs.get(t["hash"]) or "")[:10]
    if t["kind"] == "deploy":
        fn, sig, args, dec = "deploy contract", "constructor", label(t["contractAddress"]), "deployment"
    elif t["kind"] == "transfer":
        fn, sig, args, dec = "ETH transfer", "", "", "native transfer"
    elif c.get("sig"):
        fn = c["sig"].split("(")[0]; sig = c["sig"]
        args = ", ".join(f"{a['name']}={fmt(a['value'], a['type'])}" for a in c["args"])
        dec = "signature match"
    else:
        fn, what = INFER.get(sel, (f"fn {sel}", "Unverified function"))
        sig = what; args = heuristic(inputs.get(t["hash"], "")); dec = "inferred from calldata + events"
    fee = int(t["gasUsed"]) * int(t["gasPrice"]) / 1e18
    rows.append({"team": "Team " + t["team"], "time": iso(t["timeStamp"]), "direction": "outgoing" if t["dir"] == "out" else "incoming",
                 "kind": t["kind"], "target": label(t["contractAddress"] if t["kind"] == "deploy" else (t["to"] if t["dir"] == "out" else t["from"])),
                 "function": fn, "signature": sig, "arguments": args,
                 "events": "; ".join(f"{k}×{v}" if v > 1 else k for k, v in evs_by_tx[t["hash"]].items()),
                 "value_eth": round(int(t["value"]) / 1e18, 6), "gas_used": int(t["gasUsed"]), "fee_eth": round(fee, 8),
                 "status": "failed" if t["isError"] == "1" else "success", "decoding": dec, "hash": t["hash"]})
with open(f"{OUT}/transactions.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

def std(c):
    fns = {f["sig"].split("(")[0] for f in c["functions"] if f["sig"]}
    if "safeBatchTransferFrom" in fns: return "ERC-1155"
    if "ownerOf" in fns: return "ERC-721"
    if {"transfer", "balanceOf", "decimals"} <= fns: return "ERC-20"
    if c["code_size"] and c["code_size"] < 200: return "Proxy"
    return "Custom"
crow = []
for a, c in C.items():
    if not c["is_contract"]: continue
    team = c["deployed_by"]
    calls = sum(1 for r in d["txs"] if (r["to"] or "").lower() == a)
    crow.append({"team": f"Team {team}" if team else "External", "address": a, "name": label(a),
                 "group": BASE.get(a, label(a)), "role": ROLE.get(a, "") or std(c), "description": DESC.get(a, ""), "standard": std(c),
                 "deployed": iso(c["deploy_ts"]) if c["deploy_ts"] else "", "bytecode_bytes": c["code_size"],
                 "functions_found": len(c["functions"]), "functions_decoded": sum(1 for f in c["functions"] if f["sig"]),
                 "calls_from_team": calls, "events_emitted": c["n_logs"],
                 "function_list": ", ".join(sorted({f["sig"].split("(")[0] for f in c["functions"] if f["sig"]})),
                 "event_list": ", ".join(sorted({e["sig"].split("(")[0] for e in c["events"]})),
                 "total_supply": f"{int(c['totalSupply'])/10**int(c.get('decimals') or 0):,.2f}" if c.get("totalSupply") else ""})
crow.sort(key=lambda r: (r["team"], r["deployed"]))
with open(f"{OUT}/contracts.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(crow[0])); w.writeheader(); w.writerows(crow)

erow = []
team_of = {a: c["deployed_by"] for a, c in C.items()}
for e in sorted(d["events"], key=lambda x: x["ts"]):
    sig = e["decoded"]["sig"]
    erow.append({"team": f"Team {team_of.get(e['address'])}" if team_of.get(e["address"]) else "External", "time": iso(e["ts"]),
                 "contract": label(e["address"]), "event": sig.split("(")[0] if sig else "event " + e["decoded"]["topic0"][:10],
                 "decoded": "yes" if sig else "no",
                 "details": ", ".join(fmt(a["value"], a["type"]) for a in e["decoded"]["args"])[:160] if sig else "", "hash": e["hash"]})
with open(f"{OUT}/events.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(erow[0])); w.writeheader(); w.writerows(erow)

trow = []
for x in sorted(d["tokens"], key=lambda x: int(x["timeStamp"])):
    dec = int(x["decimals"] or 0) if x["std"] == "ERC-20" else 0
    amt = int(x["value"] or 1) / 10**dec if x["value"] else 1
    trow.append({"team": "Team " + x["team"], "time": iso(x["timeStamp"]), "standard": x["std"], "token": label(x["contract"]) if x["contract"] in LABEL else f"{x['name']} ({x['symbol']})",
                 "from": label(x["from"]), "to": label(x["to"]), "amount": round(amt, 6), "token_id": x["tokenID"] or "", "hash": x["hash"]})
with open(f"{OUT}/token_transfers.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(trow[0])); w.writeheader(); w.writerows(trow)

print(len(rows), len(crow), len(erow), len(trow))
print(collections.Counter(r["decoding"] for r in rows))

# ---------- call map: who calls what, per team ----------
fn_by_hash = {r["hash"]: r["function"] for r in rows}
emitters = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
for e in d["events"]:
    emitters[e["hash"]][e["address"]][(e["decoded"]["sig"] or "event " + e["decoded"]["topic0"][:10]).split("(")[0]] += 1

def node(a, team):
    a = (a or "").lower()
    if a == W[team]: return f"Team {team} wallet"
    if a in BASE: return BASE[a]
    c = C.get(a)
    if c and not c["is_contract"]: return "Other wallets"
    return label(a)

edges = collections.defaultdict(lambda: {"count": 0, "detail": collections.Counter()})
for t in d["txs"]:
    if t["dir"] != "out": continue
    team = t["team"]; src = f"Team {team} wallet"
    if t["kind"] == "deploy":
        tgt_addr = t["contractAddress"].lower(); kind = "deploys"; what = "deploy"
    elif t["kind"] == "transfer":
        tgt_addr = (t["to"] or "").lower(); kind = "sends ETH"; what = "ETH transfer"
    else:
        tgt_addr = (t["to"] or "").lower(); kind = "calls"; what = fn_by_hash.get(t["hash"], "call")
    tgt = node(tgt_addr, team)
    e = edges[(f"Team {team}", src, tgt, kind)]; e["count"] += 1; e["detail"][what] += 1
    impl = (C.get(tgt_addr, {}).get("impl") or "").lower()
    if impl and kind == "calls":
        e3 = edges[(f"Team {team}", tgt, node(impl, team), "delegates to")]; e3["count"] += 1; e3["detail"][what] += 1
    for em, evs in emitters.get(t["hash"], {}).items():
        if em == tgt_addr: continue
        e2 = edges[(f"Team {team}", tgt, node(em, team), "triggers")]
        e2["count"] += 1
        for k, v in evs.items(): e2["detail"][k] += v
lrow = [{"team": k[0], "source": k[1], "target": k[2], "kind": k[3], "count": v["count"],
         "detail": ", ".join(f"{n} ×{c}" for n, c in v["detail"].most_common(6))} for k, v in edges.items()]
lrow.sort(key=lambda r: (r["team"], r["kind"], -r["count"]))
with open(f"{OUT}/links.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(lrow[0])); w.writeheader(); w.writerows(lrow)

nrow = {}
for a, c in C.items():
    if not c.get("is_contract") or not c.get("deployed_by"): continue
    team = "Team " + c["deployed_by"]; g = BASE[a]
    n = nrow.setdefault((team, g), {"team": team, "node": g, "role": ROLE[a], "description": DESC[a], "versions": 0, "events": 0, "latest": ""})
    n["versions"] += 1; n["events"] += c["n_logs"]
    if (c.get("deploy_ts") or 0) >= int(n.get("_ts", 0)): n["_ts"] = c.get("deploy_ts") or 0; n["latest"] = a
out_nodes = [{k: v for k, v in n.items() if k != "_ts"} for n in nrow.values()]
with open(f"{OUT}/nodes.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(out_nodes[0])); w.writeheader(); w.writerows(out_nodes)
print("links", len(lrow), "nodes", len(out_nodes))
