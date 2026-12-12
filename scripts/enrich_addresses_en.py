#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Enrich the existing restaurants-data.js pool with official FEHD English
addresses (CSDI ADDRESS_EN) without changing pool membership.

Why this exists: scripts/update_hk_restaurants.py now emits addressEn on
every weekly rebuild, but rebuilding the pool outside the weekly run can
change membership (e.g. when the founder Sheet is unreachable). This
script preserves every existing row/order/field and only fills the
addressEn slot (compact row index 10) by matching each pool restaurant
to its FEHD licence. Unmatched restaurants keep an empty addressEn —
never invent an English address.

Matching, in order:
  1. normalised licence name (TC or EN) + Chinese address prefix agreement
  2. normalised licence name unique across all licences
  3. Chinese address contained in licence ADDRESS_TC + name containment
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import update_hk_restaurants as upd

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_PATH = os.path.join(REPO_DIR, "restaurants-data.js")


def load_pool():
    txt = open(DATA_PATH, encoding="utf-8").read()
    stations = json.loads(re.search(r"const S=(\[.*?\]);", txt, re.S).group(1))
    rows = json.loads(re.search(r"const R=(\[.*\]);\s*window\.", txt, re.S).group(1))
    header = txt.split("const R=")[0]
    return stations, rows, header


def main():
    stations, rows, header = load_pool()
    print(f"Existing pool rows: {len(rows)}")

    feats = upd.fetch_all_csdi_fehd_features()
    print(f"CSDI licences fetched: {len(feats)}")

    by_name = {}
    licences = []
    for feat in feats:
        p = feat.get("properties") or {}
        en_addr = upd.clean_en_address(p.get("ADDRESS_EN"))
        if not en_addr:
            continue
        tc_addr = re.sub(r"\s+", "", str(p.get("ADDRESS_TC") or ""))
        names = set()
        for raw in (p.get("NSEARCH03_TC"), p.get("NSEARCH03_EN")):
            nk = upd.norm_name_key(raw or "")
            if nk:
                names.add(nk)
        lic = {"names": names, "tc_addr": tc_addr, "en_addr": en_addr}
        licences.append(lic)
        for nk in names:
            by_name.setdefault(nk, []).append(lic)

    matched = {"name+addr": 0, "name-unique": 0, "addr+name": 0, "name+unit": 0}
    unmatched = []
    for row in rows:
        while len(row) < 11:
            row.append("")
        name, address = row[1], re.sub(r"\s+", "", str(row[4] or ""))
        nk = upd.norm_name_key(name)
        cands = by_name.get(nk) or []
        en_addr = ""
        prefix = address[:6]
        hit = [c for c in cands if prefix and prefix in c["tc_addr"]]
        if hit:
            en_addr = hit[0]["en_addr"]
            matched["name+addr"] += 1
        elif len(cands) == 1:
            en_addr = cands[0]["en_addr"]
            matched["name-unique"] += 1
        elif cands:
            # Same licence name, disambiguate branch by shop/unit token
            # (e.g. 1002號舖 / S10-12號舖) appearing in the EN address.
            unit = re.search(r"([A-Za-z]\d+-\d+|\d{3,4})\s*號[舖鋪]", str(row[4] or ""))
            hits = [c for c in cands if unit and unit.group(1).upper() in c["en_addr"].upper()]
            if len(hits) == 1:
                en_addr = hits[0]["en_addr"]
                matched["name+unit"] += 1
            else:
                en_addr = ""
            if not en_addr:
                # Address containment + partial name containment (branch suffixes)
                for lic in licences:
                    if address and len(address) >= 8 and address[:10] in lic["tc_addr"]:
                        if any(nk and (nk in n or n in nk) for n in lic["names"]):
                            en_addr = lic["en_addr"]
                            matched["addr+name"] += 1
                            break
        else:
            # Address containment + partial name containment (branch suffixes)
            for lic in licences:
                if address and len(address) >= 8 and address[:10] in lic["tc_addr"]:
                    if any(nk and (nk in n or n in nk) for n in lic["names"]):
                        en_addr = lic["en_addr"]
                        matched["addr+name"] += 1
                        break
        row[10] = en_addr
        if not en_addr:
            unmatched.append((stations[row[0]], name, row[4]))

    total = len(rows)
    filled = total - len(unmatched)
    print(f"Matched: {matched}")
    print(f"English address coverage: {filled} / {total} ({filled / total * 100:.1f}%)")
    for st, nm, ad in unmatched[:20]:
        print(f"  unmatched: {st} | {nm} | {ad}")

    footer = (
        ";\n"
        "window.PFY_FULL_HK_RESTAURANTS=R.map(function(x){\n"
        "  var occ=[];for(var i=0;i<4;i++){if(x[8]&(1<<i))occ.push(O[i]);}\n"
        "  var ml=[];for(var j=0;j<4;j++){if(x[8]&(1<<(j+4)))ml.push(M[j]);}\n"
        "  var o={name:x[1],station:S[x[0]],mall:x[2],cuisine:C[x[3]],address:x[4],phone:x[5],dist:x[6],avgPrice:x[7],occasions:occ,meals:ml};\n"
        "  if(x[9])o.promoBadge=x[9];\n"
        "  if(x[10])o.addressEn=x[10];\n"
        "  return o;\n"
        "});\n"
        "})();\n"
    )
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        f.write(header + "const R=")
        f.write(json.dumps(rows, ensure_ascii=False, separators=(",", ":")))
        f.write(footer)
    print(f"Wrote {DATA_PATH} ({os.path.getsize(DATA_PATH) // 1024} KB)")


if __name__ == "__main__":
    main()
