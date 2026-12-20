#!/usr/bin/env python3
"""Atualiza data/history.json com as posições em aberto de empréstimo de ativos (BTB) da B3.

Uso:  python scripts/update.py --days 7      (rotina diária)
      python scripts/update.py --days 400    (primeiro preenchimento do histórico)
O script é idempotente: dias já salvos são pulados.
"""
import argparse, bisect, json, re
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "history.json"
# correções manuais de classe, ex.: {"BRBI11": "Ações"} (arquivo overrides.json na raiz do repositório)
try:
    OVERRIDES = {k.upper(): v for k, v in json.loads((ROOT / "overrides.json").read_text()).items() if not k.startswith("_")}
except (OSError, ValueError):
    OVERRIDES = {}
MAX_DAYS = 260          # pregões mantidos no histórico
MIN_BALANCE = 200_000   # R$: ativos que nunca passaram disso saem do arquivo (mantém o site leve)

ETF_PREFIX = {"BOVA", "BOVB", "BOVV", "BOVX", "BBOV", "IVVB", "SMAL", "DIVO", "PIBB", "MATB", "FIND", "GOVE",
              "HASH", "QBTC", "ETHE", "XINA", "NASD", "SPXI", "ACWI", "EURP", "ECOO", "BBSD", "BRAX", "DEFI",
              "TECK", "ISUS", "UTIP", "IMAB", "IRFM", "B5P2", "FIXA", "LFTS", "LFTB", "JURO", "GOLD", "XFIX",
              "WRLD", "AGRI", "BDEF", "ESGB", "DNAI", "GENB", "URET", "MILL", "META", "SMAC", "TRIG", "BITH"}
UNITS = {"BRBI11", "KLBN11", "TAEE11", "SANB11", "ALUP11", "BPAC11", "SAPR11", "ENGI11", "SULA11", "TIET11",
         "IGTI11", "RNEW11", "BIDI11", "GETT11", "CPLE11"}


def canon(tk):
    """A B3 usa códigos como CDIBETF11 no arquivo de empréstimo; nas corretoras o ETF é CDIB11."""
    m = re.fullmatch(r"([A-Z0-9]{3,5})ETF11", tk)
    return m.group(1) + "11" if m else tk


def merge_renamed(h):
    """Renomeia, no histórico já salvo, os códigos antigos (XXXXETF11 → XXXX11). Devolve quantos mudaram."""
    n = 0
    for old in [t for t in h["assets"] if canon(t) != t]:
        a, new = h["assets"].pop(old), canon(old)
        b = h["assets"].get(new)
        if b is None:
            h["assets"][new] = a
        else:
            for k in ("q", "v"):
                b[k] = [x if y is None else (y if x is None else x + y) for x, y in zip(b[k], a[k])]
        n += 1
    return n


def classify(tk, company, typ):
    if tk in OVERRIDES:
        return OVERRIDES[tk]
    s = f"{company} {typ}".upper()
    m = re.search(r"(\d+)$", tk)
    n = int(m.group(1)) if m else 0
    if "BDR" in s or n in (31, 32, 33, 34, 35, 39):
        return "BDRs"
    if ("ETF" in s or "ISHARES" in s or tk[:4] in ETF_PREFIX or "FUNDO DE ÍNDICE" in s
            or "FUNDO DE INDICE" in s or "FDO IND" in s or "INDEX" in s):
        return "ETFs"
    if n == 11:
        return "Units" if (tk in UNITS or "UNIT" in s or "UNT" in s) else "FIIs"
    if n in (3, 4, 5, 6, 7, 8):
        return "Ações"
    return "Outros"


def num(x):
    try:
        f = float(x)
        return 0.0 if f != f else f
    except (TypeError, ValueError):
        return 0.0


def fetch_day(d):
    from opendata_b3.daily_bulletin import BdiBtbLendingOpenPositionsReader as Reader
    try:
        df = Reader(d).read()
    except Exception as e:  # feriado, dia sem publicação, falha de rede
        print(f"{d}: sem dados ({type(e).__name__}: {str(e)[:100]})")
        return None
    if df is None or df.empty:
        print(f"{d}: vazio")
        return None
    return str(df["DT_REF"].iloc[0]), df.to_dict("records")


def aggregate(recs):
    rows = {}
    for r in recs:
        tk = canon(str(r.get("TCKR_SYMB") or "").strip().upper())
        if not tk:
            continue
        name = str(r.get("COMPANY") or "").strip()
        c = classify(tk, name, str(r.get("TYPE") or ""))
        q, v, n0, c0 = rows.get(tk, (0, 0.0, name, c))
        rows[tk] = (q + int(num(r.get("STOCK_BALANCE"))), v + num(r.get("BALANCE")), n0 or name, c0)
    return rows


def add_day(h, ref, rows):
    dates = h["dates"]
    i = bisect.bisect(dates, ref)
    dates.insert(i, ref)
    for a in h["assets"].values():
        a["q"].insert(i, None)
        a["v"].insert(i, None)
    for tk, (q, v, name, c) in rows.items():
        a = h["assets"].setdefault(tk, {"n": name, "c": c, "q": [None] * len(dates), "v": [None] * len(dates)})
        a["q"][i], a["v"][i] = q, round(v)
        a["n"], a["c"] = name or a["n"], c


def trim(h):
    k = len(h["dates"]) - MAX_DAYS
    if k > 0:
        del h["dates"][:k]
        for a in h["assets"].values():
            del a["q"][:k], a["v"][:k]
    h["assets"] = {t: a for t, a in h["assets"].items()
                   if max((x for x in a["v"] if x is not None), default=0) >= MIN_BALANCE}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    days = ap.parse_args().days
    h = json.loads(OUT.read_text()) if OUT.exists() else {"dates": [], "assets": {}}
    added = 0
    d = date.today()
    for _ in range(days):
        d -= timedelta(days=1)
        if d.weekday() >= 5 or d.isoformat() in h["dates"]:
            continue
        got = fetch_day(d)
        if not got:
            continue
        ref, recs = got
        if ref in h["dates"]:
            continue
        print(f"{ref}: {len(recs)} linhas; TYPE = {dict(Counter(str(r.get('TYPE')) for r in recs).most_common(8))}")
        add_day(h, ref, aggregate(recs))
        added += 1
    reclass = merge_renamed(h)
    for tk, a in h["assets"].items():  # reaplica a classificação (corrige regras novas no histórico já salvo)
        c = classify(tk, a["n"], "")
        if c != a["c"]:
            a["c"], reclass = c, reclass + 1
    if not added and not reclass:
        print("Nada novo.")
        return
    trim(h)
    h["updated"] = h["dates"][-1]
    print(f"Reclassificados: {reclass}")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(h, ensure_ascii=False, separators=(",", ":")))
    print(f"Salvo: {len(h['dates'])} dias, {len(h['assets'])} ativos (+{added} dias).")


if __name__ == "__main__":
    main()
