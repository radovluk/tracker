import json, os, sys, time, urllib.request, urllib.parse

KEY = os.environ["ESKEY"]
OUT = sys.argv[1]
WALLETS = {"A": "0x32A95eA58dd59912b0a6B1a55e0b5954f63108ED", "B": "0x8eBE0e6a50D0097E8940d2c60bDbb94FA6B348d1"}
BASE = "https://api.etherscan.io/v2/api"

def call(**p):
    p.update(chainid=421614, apikey=KEY)
    url = BASE + "?" + urllib.parse.urlencode(p)
    for i in range(5):
        time.sleep(0.25)
        with urllib.request.urlopen(url, timeout=60) as r:
            d = json.load(r)
        if d.get("status") == "1" or d.get("message", "").startswith("No ") or isinstance(d.get("result"), list):
            return d["result"]
        if "rate limit" in str(d.get("result", "")).lower():
            time.sleep(1.5); continue
        return d.get("result")
    return None

data = {"wallets": WALLETS, "fetched_at": int(time.time()), "txs": {}, "contracts": {}}
for team, addr in WALLETS.items():
    d = {}
    for action in ["txlist", "txlistinternal", "tokentx", "tokennfttx", "token1155tx"]:
        r = call(module="account", action=action, address=addr, startblock=0, endblock=999999999999, page=1, offset=10000, sort="asc")
        d[action] = r if isinstance(r, list) else []
        print(team, action, len(d[action]), "" if isinstance(r, list) else r, flush=True)
    d["balance"] = call(module="account", action="balance", address=addr, tag="latest")
    data["txs"][team] = d

# every contract touched
addrs = set()
for d in data["txs"].values():
    for t in d["txlist"]:
        if t["to"]: addrs.add(t["to"].lower())
        if t["contractAddress"]: addrs.add(t["contractAddress"].lower())
    for t in d["txlistinternal"]:
        for k in ("to", "from", "contractAddress"):
            if t.get(k): addrs.add(t[k].lower())
    for k in ("tokentx", "tokennfttx", "token1155tx"):
        for t in d[k]:
            addrs.add(t["contractAddress"].lower())
addrs -= {a.lower() for a in WALLETS.values()}
print("candidate addresses", len(addrs), flush=True)
for a in sorted(addrs):
    r = call(module="contract", action="getsourcecode", address=a)
    if isinstance(r, list) and r:
        s = r[0]
        data["contracts"][a] = {k: s.get(k) for k in ("ContractName", "ABI", "Proxy", "Implementation", "CompilerVersion")}
        impl = s.get("Implementation")
        if impl and s.get("Proxy") == "1":
            ri = call(module="contract", action="getsourcecode", address=impl)
            if isinstance(ri, list) and ri:
                data["contracts"][a]["impl"] = {k: ri[0].get(k) for k in ("ContractName", "ABI")}
json.dump(data, open(OUT, "w"))
print("done")
