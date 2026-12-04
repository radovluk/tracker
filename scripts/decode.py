import json, os, re, sys, time, urllib.request, urllib.parse
from eth_abi import decode as abi_decode
from eth_utils import keccak

KEY = os.environ["ESKEY"]
RAW, OUT = sys.argv[1], sys.argv[2]
RPC = "https://sepolia-rollup.arbitrum.io/rpc"
d = json.load(open(RAW))
W = {t: a.lower() for t, a in d["wallets"].items()}

def get(url, data=None, headers=None):
    for i in range(4):
        try:
            req = urllib.request.Request(url, data=data, headers=headers or {})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except Exception as e:
            print("retry", url[:80], e, flush=True); time.sleep(2)
    return None

def es(**p):
    p.update(chainid=421614, apikey=KEY)
    time.sleep(0.25)
    r = get("https://api.etherscan.io/v2/api?" + urllib.parse.urlencode(p))
    return r.get("result") if r else None

def rpc(method, params):
    if method == "eth_getCode":
        return es(module="proxy", action="eth_getCode", address=params[0], tag="latest")
    return es(module="proxy", action="eth_call", to=params[0]["to"], data=params[0]["data"], tag="latest")

# ---------- contracts deployed by each team ----------
deployed = {}
for t in W:
    for x in d["txs"][t]["txlist"]:
        if x["contractAddress"] and x["from"].lower() == W[t]:
            deployed[x["contractAddress"].lower()] = {"team": t, "tx": x["hash"], "ts": int(x["timeStamp"])}

all_contracts = set(d["contracts"].keys())
info = {}
for a in sorted(all_contracts):
    code = rpc("eth_getCode", [a, "latest"]) or "0x"
    info[a] = {"code_size": (len(code) - 2) // 2, "is_contract": len(code) > 2}
    if len(code) <= 2:
        continue
    b = bytes.fromhex(code[2:])
    sels, tops, i = set(), set(), 0
    while i < len(b):
        op = b[i]
        if op in (0x62, 0x63) and i + 5 < len(b):  # PUSH3/PUSH4 sel ; EQ
            n = op - 0x5f
            s = b[i + 1:i + 1 + n].rjust(4, b"\0")
            if b[i + 1 + n] == 0x14:
                sels.add("0x" + s.hex())
        if op == 0x7f and i + 33 <= len(b):
            tops.add("0x" + b[i + 1:i + 33].hex())
        if 0x60 <= op <= 0x7f:
            i += op - 0x5f
        i += 1
    info[a]["selectors"] = sorted(sels)
    if len(b) < 200:  # likely a proxy: read the EIP-1967 implementation slot
        slot = es(module="proxy", action="eth_getStorageAt", address=a, position="0x360894a13ba1a3210667c828492db98dca3e2076cc3735a920a3ca505d382bbc", tag="latest")
        if isinstance(slot, str) and len(slot) == 66 and int(slot, 16):
            info[a]["impl"] = "0x" + slot[-40:]
    info[a]["topics"] = sorted(tops)
    # metadata via eth_call
    for fn, sig, typ in [("name", "0x06fdde03", "string"), ("symbol", "0x95d89b41", "string"), ("decimals", "0x313ce567", "uint8"), ("totalSupply", "0x18160ddd", "uint256"), ("owner", "0x8da5cb5b", "address")]:
        r = rpc("eth_call", [{"to": a, "data": sig}, "latest"])
        if r and r != "0x" and len(r) >= 66:
            try:
                info[a][fn] = abi_decode([typ], bytes.fromhex(r[2:]))[0]
                if isinstance(info[a][fn], int): info[a][fn] = str(info[a][fn])
            except Exception:
                pass

# ---------- event logs of every contract touched ----------
logs = {}
for a in sorted(all_contracts):
    if not info[a]["is_contract"]:
        continue
    logs[a] = []
    for pg in range(1, 30):
        r = es(module="logs", action="getLogs", address=a, fromBlock=0, toBlock="latest", page=pg, offset=1000)
        if not isinstance(r, list) or not r: break
        logs[a] += r
        if len(r) < 1000: break
    print("logs", a, len(logs[a]), flush=True)

# ---------- signature lookups ----------
fsel, esel = set(), set()
for t in W:
    for x in d["txs"][t]["txlist"]:
        if len(x["input"]) >= 10 and not x["contractAddress"]:
            fsel.add(x["input"][:10])
for a in info:
    fsel |= set(info[a].get("selectors", []))
    esel |= set(info[a].get("topics", []))
for L in logs.values():
    for l in L:
        if l["topics"]: esel.add(l["topics"][0])

def lookup(kind, items):
    out, items = {}, sorted(items)
    for i in range(0, len(items), 40):
        chunk = items[i:i + 40]
        r = get(f"https://api.openchain.xyz/signature-database/v1/lookup?{kind}=" + ",".join(chunk) + "&filter=true")
        if r and r.get("ok"):
            for k, v in r["result"][kind].items():
                if v: out[k] = [x["name"] for x in v]
    return out

fsigs = lookup("function", fsel)
esigs = lookup("event", esel)
print("fn sigs", len(fsigs), "/", len(fsel), "ev sigs", len(esigs), "/", len(esel))

def split_types(sig):
    inner = sig[sig.index("(") + 1:-1]
    out, depth, cur = [], 0, ""
    for ch in inner:
        if ch == "," and depth == 0:
            out.append(cur); cur = ""
        else:
            depth += ch == "("; depth -= ch == ")"; cur += ch
    if cur: out.append(cur)
    return out

def norm(v):
    if isinstance(v, bytes): return "0x" + v.hex()
    if isinstance(v, (list, tuple)): return [norm(x) for x in v]
    if isinstance(v, int) and not isinstance(v, bool): return str(v)
    return v

def param_names(fname):
    # etherscan functionName e.g. "mint(address _to,uint256 _amount)"
    if not fname or "(" not in fname: return None
    parts = split_types(fname)
    return [p.strip().split(" ")[-1] if " " in p.strip() else None for p in parts]

def decode_call(inp, fname):
    sel = inp[:10]
    cands = fsigs.get(sel, [])
    if fname and "(" in fname:
        types = [p.strip().split(" ")[0] for p in split_types(fname)]
        cands = [fname.split("(")[0] + "(" + ",".join(types) + ")"] + cands
    for sig in cands:
        try:
            types = split_types(sig)
            vals = abi_decode(types, bytes.fromhex(inp[10:])) if types else []
            names = param_names(fname) if fname and fname.split("(")[0] == sig.split("(")[0] else None
            return {"sig": sig, "args": [{"type": ty, "name": (names[i] if names and i < len(names) else None) or f"arg{i}", "value": norm(v)} for i, (ty, v) in enumerate(zip(types, vals))]}
        except Exception:
            continue
    return {"sig": None, "selector": sel}

def decode_log(l):
    t0 = l["topics"][0] if l["topics"] else None
    for sig in esigs.get(t0, []):
        types = split_types(sig)
        nidx = len(l["topics"]) - 1
        if nidx > len(types): continue
        try:
            idx_vals = [abi_decode([ty], bytes.fromhex(tp[2:]))[0] if not (ty in ("string", "bytes") or ty.endswith("]")) else tp for ty, tp in zip(types[:nidx], l["topics"][1:])]
            rest = abi_decode(types[nidx:], bytes.fromhex(l["data"][2:])) if types[nidx:] else []
            return {"sig": sig, "args": [{"type": ty, "value": norm(v), "indexed": i < nidx} for i, (ty, v) in enumerate(zip(types, list(idx_vals) + list(rest)))]}
        except Exception:
            continue
    return {"sig": None, "topic0": t0}

# ---------- build output ----------
txs = []
for t in W:
    for x in d["txs"][t]["txlist"]:
        o = {k: x[k] for k in ("hash", "blockNumber", "timeStamp", "from", "to", "value", "gasUsed", "gasPrice", "isError", "contractAddress", "nonce")}
        o["team"] = t
        o["dir"] = "out" if x["from"].lower() == W[t] else "in"
        if x["contractAddress"]:
            o["kind"] = "deploy"; o["call"] = {"sig": "constructor"}
        elif x["input"] in ("0x", ""):
            o["kind"] = "transfer"; o["call"] = None
        else:
            o["kind"] = "call"; o["call"] = decode_call(x["input"], x["functionName"])
        o["input_len"] = (len(x["input"]) - 2) // 2
        txs.append(o)

tok = []
for t in W:
    for k, std in (("tokentx", "ERC-20"), ("tokennfttx", "ERC-721"), ("token1155tx", "ERC-1155")):
        for x in d["txs"][t][k]:
            tok.append({"team": t, "std": std, "hash": x["hash"], "timeStamp": x["timeStamp"], "from": x["from"], "to": x["to"], "contract": x["contractAddress"].lower(),
                        "name": x.get("tokenName"), "symbol": x.get("tokenSymbol"), "decimals": x.get("tokenDecimal"),
                        "value": x.get("value") or x.get("tokenValue"), "tokenID": x.get("tokenID")})

ev = []
for a, L in logs.items():
    for l in L:
        ev.append({"address": a, "hash": l["transactionHash"], "block": int(l["blockNumber"], 16), "ts": int(l["timeStamp"], 16), "topics": l["topics"], "data": l["data"], "decoded": decode_log(l)})

contracts = {}
for a, i in info.items():
    c = dict(i)
    c["deployed_by"] = deployed.get(a, {}).get("team")
    c["deploy_tx"] = deployed.get(a, {}).get("tx")
    c["deploy_ts"] = deployed.get(a, {}).get("ts")
    c["functions"] = [{"selector": s, "sig": (fsigs.get(s) or [None])[0]} for s in i.get("selectors", [])]
    c["events"] = [{"topic": s, "sig": esigs[s][0]} for s in i.get("topics", []) if s in esigs]
    c.pop("selectors", None); c.pop("topics", None)
    c["n_logs"] = len(logs.get(a, []))
    contracts[a] = c

json.dump({"wallets": d["wallets"], "fetched_at": d["fetched_at"], "balances": {t: d["txs"][t]["balance"] for t in W},
           "txs": txs, "tokens": tok, "events": ev, "contracts": contracts}, open(OUT, "w"))
print("txs", len(txs), "tok", len(tok), "events", len(ev))
