"""Name each contract and say what it most likely does, from its decoded function list.

The contracts are unverified, so this reads the interface recovered from bytecode
(function names that matched public signatures) plus name()/symbol() where present.
"""


def fnset(c):
    return {f["sig"].split("(")[0] for f in c.get("functions", []) if f.get("sig")}


def tok(c):
    n, s = c.get("name"), c.get("symbol")
    return f"{n} ({s})" if n and s else (n or "")


RULES = [
    # (required functions, base name, role, description)
    ({"disburse", "repay", "subscribe"}, "Trade-finance loan book", "Lending core",
     "The heart of the app. Borrowers request financing (for shipments), investors subscribe and receive ERC-1155 loan positions, "
     "the bank role disburses funds, borrowers repay, investors claim coupons. Also handles cancellation, refunds, defaults and recovery."),
    ({"buyNow", "cancelOrder"}, "Secondary market", "Marketplace",
     "Lets investors list their loan positions for sale and others buy them instantly, taking a fee in basis points."),
    ({"getAgentWallet", "register"}, "Agent identity registry", "AI-agent identity",
     "Upgradeable NFT registry that gives each AI agent an on-chain identity, metadata and a linked wallet (ERC-8004-style identity registry)."),
    ({"giveFeedback", "readFeedback"}, "Agent reputation registry", "AI-agent reputation",
     "Clients leave feedback scores for registered agents and agents can respond (ERC-8004-style reputation registry)."),
    ({"canTransact", "setEvaluator"}, "Agent mandate", "AI-agent permissions",
     "Defines what an AI agent may do for the bank: mode, spending cap, expiry, and which evaluators may approve it."),
    ({"forcedTransfer", "batchSetAddressFrozen"}, None, "Security token",
     "Regulated security token (CMTAT-style): roles, freezing, forced transfers, attached documents and debt terms. Used here to record credit events."),
    ({"assets", "latest"}, "Asset price registry", "Oracle / registry",
     "Admin registers each asset (symbol, token, asset class), sets per-class haircuts in basis points and posts valuations. Other contracts read prices from it."),
    ({"bank", "deeds", "nextSeq"}, "Settlement engine", "Settlement",
     "Settles batches of transfers across the team's tokens in one transaction (delivery-versus-payment), using operator rights granted on each token."),
    ({"pledges", "treasury", "loan"}, "Loan facility (tLOAN)", "Lending core",
     "Opens loans against pledged collateral (fund units, shares, building deeds) valued by the price registry, mints tLOAN as the liability, and closes loans on repayment."),
]


def classify(addr, c):
    fns = fnset(c)
    name = tok(c)
    for req, base, role, desc in RULES:
        if req <= fns:
            return (base or name or role), role, desc
    if c.get("code_size", 0) and c["code_size"] < 200:
        return (name + " proxy" if name else "Proxy " + addr[:8]), "Proxy", \
            "Minimal proxy that forwards every call to an implementation contract, so the logic can be upgraded."
    if "ownerOf" in fns:
        d = f"NFT collection{(' ' + name) if name else ''}"
        if "operatorTransfer" in fns:
            d = f"NFT ({name or 'deed'}) the admin mints; approved operator contracts can move it, so it can be pledged as collateral."
        return (name or "NFT " + addr[:8]), "NFT", d
    if "safeBatchTransferFrom" in fns:
        return (name or "ERC-1155 " + addr[:8]), "Multi-token", "ERC-1155 multi-token contract."
    if {"transfer", "balanceOf"} <= fns:
        low = (c.get("name") or "").lower()
        if "operatorTransfer" in fns:
            if "fund" not in low and ("franc" in low or "cash" in low or (c.get("symbol") or "").startswith("t")):
                what = "Tokenised cash, used as the payment leg of trades and loans."
                role = "Cash token"
            elif "fund" in low:
                what = "Tokenised fund units, held by investors and usable as loan collateral."
                role = "Fund token"
            elif "share" in low:
                what = "Tokenised company shares, held by investors and usable as loan collateral."
                role = "Equity token"
            else:
                what = "Permissioned token."
                role = "Token"
            return (name or "Token " + addr[:8]), role, what + " The admin mints in batches; approved operator contracts (settlement, lending) can move balances."
        if "deposit" in low:
            return name, "Cash token", "ERC-20 deposit token the team mints to fund the demo: the money that flows through loans and repayments."
        return (name or "Token " + addr[:8]), "Token", "ERC-20 token."
    return (name or "Contract " + addr[:8]), "Custom", "Custom contract; no public interface matched."
