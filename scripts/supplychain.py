"""Supply-chain links for the SPLC function, from SEC filings only (free, primary source).

Forward links:  a company's own 10-K tags major customers/suppliers with us-gaap:ConcentrationRiskPercentage1,
                dimensioned by ConcentrationRiskByTypeAxis (customer / supplier), ConcentrationRiskByBenchmarkAxis
                (revenue, receivables, purchases) and a counterparty axis such as srt:MajorCustomersAxis.
Reverse links:  other filers that disclose THIS company as their major customer. Candidates come from EDGAR
                full-text search; each candidate's own XBRL is then checked, so only tagged, quantified links count.

Disclosure rules mean this captures large relationships (typically >=10% of revenue) and many are anonymized
("Customer A"). It is a disclosed-relationship graph, not an estimate of every supplier.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from ownership import norm_name

NS_XBRLI = "{http://www.xbrl.org/2003/instance}"
NS_XBRLDI = "{http://xbrl.org/2006/xbrldi}"
NS_LINK = "{http://www.xbrl.org/2003/linkbase}"
NS_XLINK = "{http://www.w3.org/1999/xlink}"

CONC_FACTS = {"ConcentrationRiskPercentage1", "ConcentrationRiskPercentage"}
TYPE_AXIS = "ConcentrationRiskByTypeAxis"
BENCH_AXIS = "ConcentrationRiskByBenchmarkAxis"
NON_COUNTERPARTY_AXES = {TYPE_AXIS, BENCH_AXIS, "StatementGeographicalAxis", "StatementBusinessSegmentsAxis", "SegmentsAxis",
                         "ProductOrServiceAxis", "ConsolidationItemsAxis", "LegalEntityAxis", "SubsegmentsAxis",
                         "RangeAxis", "StatementScenarioAxis", "SrtGeographicalAxis", "GeographicDistributionAxis"}
ANON = re.compile(r"^(customer|client|supplier|vendor|distributor|reseller|partner|manufacturer|tenant|payer|purchaser)s?\s*(no\.?\s*)?([a-z]|\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)$", re.I)


def local(qname: str) -> str:
    return qname.split(":", 1)[-1] if qname else ""


def camel_label(member_qname: str) -> str:
    s = local(member_qname)
    s = re.sub(r"Member$", "", s)
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", s)
    return s.strip()


def parse_labels(lab_xml: bytes) -> dict:
    """Label linkbase -> {element_id: label} (e.g. 'abax_MWIVeterinarySupplyIncMember': 'MWI Veterinary Supply, Inc.')."""
    root = ET.fromstring(lab_xml)
    locs, arcs, labels = {}, {}, {}
    for link in root.iter(f"{NS_LINK}labelLink"):
        for loc in link.iter(f"{NS_LINK}loc"):
            href = loc.get(f"{NS_XLINK}href", "")
            locs[loc.get(f"{NS_XLINK}label")] = href.split("#")[-1]
        for arc in link.iter(f"{NS_LINK}labelArc"):
            arcs.setdefault(arc.get(f"{NS_XLINK}from"), []).append(arc.get(f"{NS_XLINK}to"))
        for lab in link.iter(f"{NS_LINK}label"):
            role = lab.get(f"{NS_XLINK}role", "")
            key = lab.get(f"{NS_XLINK}label")
            # prefer the standard/terse label over documentation text
            if "documentation" in role:
                continue
            if key not in labels or role.endswith("/terseLabel"):
                labels[key] = (lab.text or "").strip()
    out = {}
    for loc_label, el_id in locs.items():
        for to in arcs.get(loc_label, []):
            if to in labels and labels[to]:
                out[el_id] = re.sub(r"\s*\[Member\]\s*$", "", labels[to]).strip()
                break
    return out


def classify(type_member: str, bench_member: str) -> tuple[str | None, str | None]:
    t, b = local(type_member).lower(), local(bench_member).lower()
    rel = "supplier" if ("supplier" in t or "vendor" in t) else "customer" if "customer" in t else None
    if not rel and ("costof" in b or "purchase" in b or "inventory" in b):
        rel = "supplier"
    if "receivable" in b:
        basis = "receivables"
    elif "costof" in b or "purchase" in b or "inventory" in b or "payable" in b:
        basis = "purchases"
    elif "revenue" in b or "sales" in b:
        basis = "revenue"
    else:
        basis = None
    return rel, basis


def parse_concentration(instance_xml: bytes, labels: dict | None = None) -> list[dict]:
    """XBRL instance -> [{name, rel, basis, pct, start, end, anonymized}] keeping the latest period per counterparty/basis."""
    labels = labels or {}
    root = ET.fromstring(instance_xml)
    ctx = {}
    for c in root.iter(f"{NS_XBRLI}context"):
        dims = {}
        for m in c.iter(f"{NS_XBRLDI}explicitMember"):
            dims[local(m.get("dimension", ""))] = (m.text or "").strip()
        per = c.find(f"{NS_XBRLI}period")
        start = per.findtext(f"{NS_XBRLI}startDate") if per is not None else None
        end = (per.findtext(f"{NS_XBRLI}endDate") or per.findtext(f"{NS_XBRLI}instant")) if per is not None else None
        ctx[c.get("id")] = (dims, start, end)
    found = {}
    for el in root:
        tag = el.tag.split("}")[-1]
        if tag not in CONC_FACTS:
            continue
        dims, start, end = ctx.get(el.get("contextRef"), ({}, None, None))
        cp_axis = next((a for a in dims if a not in NON_COUNTERPARTY_AXES), None)
        if not cp_axis:
            continue
        rel, basis = classify(dims.get(TYPE_AXIS, ""), dims.get(BENCH_AXIS, ""))
        if rel is None:
            rel = "supplier" if "supplier" in cp_axis.lower() or "vendor" in cp_axis.lower() else "customer"
        try:
            v = float((el.text or "").strip())
        except ValueError:
            continue
        pct = v * 100 if v <= 1.0 else v  # spec says decimal (0.12); a few filers enter 12
        member = dims[cp_axis]
        name = labels.get(member.replace(":", "_")) or camel_label(member)
        key = (norm_name(name), rel, basis)
        if key not in found or (end or "") > (found[key]["end"] or ""):
            found[key] = {"name": name, "rel": rel, "basis": basis, "pct": round(pct, 2), "start": start, "end": end,
                          "anonymized": bool(ANON.match(name.strip()))}
    return sorted(found.values(), key=lambda r: (r["rel"], -(r["pct"] or 0)))


def instance_and_label_files(index_json: dict) -> tuple[str | None, str | None]:
    names = [i.get("name", "") for i in index_json.get("directory", {}).get("item", [])]
    inst = next((n for n in names if n.endswith("_htm.xml")), None)
    if not inst:  # pre-iXBRL filings: the instance is the .xml that isn't a schema or linkbase
        inst = next((n for n in names if n.endswith(".xml") and not re.search(r"_(cal|def|lab|pre)\.xml$|FilingSummary|MetaLinks", n)), None)
    lab = next((n for n in names if n.endswith("_lab.xml")), None)
    return inst, lab


def name_variants(sec_title: str) -> list[str]:
    """Phrases for EDGAR full-text search (case-insensitive): 'NVIDIA CORP' -> ['NVIDIA Corporation', 'NVIDIA Corp', 'NVIDIA']."""
    base = re.sub(r"\s*/[A-Z]{2}/\s*", " ", sec_title).strip().rstrip(".")
    words = [w.strip(",") for w in base.split()]
    suffix = {"INC", "CORP", "CORPORATION", "CO", "LTD", "PLC", "DEL", "NEW", "COM", "LLC", "LP"}
    core_words = [w for w in words if w.upper().strip(".") not in suffix]
    while core_words and core_words[-1] in ("&", "AND"):
        core_words.pop()
    core = " ".join(core_words)
    suf = {w.upper().strip(".") for w in words} & suffix
    if "CORP" in suf or "CORPORATION" in suf:
        out = [f"{core} Corporation", f"{core} Corp", core]
    elif "INC" in suf:
        out = [f"{core} Inc", core]
    elif "CO" in suf:
        out = [f"{core} & Co", core]
    elif "PLC" in suf or "LTD" in suf:
        out = [base, core]
    else:
        out = [core]
    return [v for v in dict.fromkeys(out) if len(v) > 2][:3]


def match_counterparty(name: str, targets: dict) -> str | None:
    """targets: {norm_name: ticker}. Exact normalized match, or a counterparty label that starts with the target's name."""
    n = norm_name(name)
    if not n or len(n) < 3:
        return None
    if n in targets:
        return targets[n]
    for k, t in targets.items():
        if len(k) >= 5 and (n.startswith(k) or k.startswith(n) and len(n) >= 5):
            return t
    return None


# ----------------------------------------------------------------------------- universe: Financial Statement & Notes data sets
def _axis(a: str) -> str:
    a = local(a.strip())
    return a if a.endswith("Axis") else a + "Axis"


def parse_segments(seg: str) -> dict:
    """FSN 'segments' string ('Axis=Member;Axis2=Member2;') -> {AxisNameAxis: member}."""
    out = {}
    for part in (seg or "").split(";"):
        if "=" in part:
            a, m = part.split("=", 1)
            if a.strip():
                out[_axis(a)] = local(m.strip())
    return out


def links_from_dims(rows: list[tuple[dict, str, str, float]]) -> list[dict]:
    """rows: [(dims, start, end, value)] for ConcentrationRiskPercentage facts -> link records (latest per counterparty)."""
    found = {}
    for dims, start, end, v in rows:
        cp_axis = next((a for a in dims if a not in NON_COUNTERPARTY_AXES), None)
        if not cp_axis:
            continue
        rel, basis = classify(dims.get(TYPE_AXIS, ""), dims.get(BENCH_AXIS, ""))
        if rel is None:
            rel = "supplier" if "supplier" in cp_axis.lower() or "vendor" in cp_axis.lower() else "customer"
        pct = v * 100 if v <= 1.0 else v
        name = camel_label(dims[cp_axis])
        key = (norm_name(name), rel, basis)
        if key not in found or (end or "") > (found[key]["end"] or ""):
            found[key] = {"name": name, "rel": rel, "basis": basis, "pct": round(pct, 2), "start": start, "end": end,
                          "anonymized": bool(ANON.match(name.strip()))}
    return sorted(found.values(), key=lambda r: (r["rel"], -(r["pct"] or 0)))


def _ymd(s: str) -> str | None:
    s = (s or "").strip()
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) == 8 and s.isdigit() else (s or None)


def _tsv_member(zf, name: str):
    return next((m for m in zf.namelist() if m.lower().rsplit("/", 1)[-1] == name), None)


def fsn_concentration(zf) -> dict:
    """One Financial Statement & Notes zip -> {adsh: {cik, name, form, filed, period, links}} for filings that tag
    ConcentrationRiskPercentage with a counterparty axis. Streams num.tsv (several GB) with a cheap pre-filter."""
    import io as _io
    num_m, dim_m, sub_m = _tsv_member(zf, "num.tsv"), _tsv_member(zf, "dim.tsv"), _tsv_member(zf, "sub.tsv")
    if not num_m or not sub_m:
        raise RuntimeError("num.tsv/sub.tsv not in notes zip")
    raw = {}
    with zf.open(num_m) as fh:
        f = _io.TextIOWrapper(fh, encoding="utf-8", errors="replace")
        hdr = f.readline().rstrip("\n").split("\t")
        ix = {h: i for i, h in enumerate(hdr)}
        i_adsh, i_tag, i_ddate, i_qtrs, i_val = ix["adsh"], ix["tag"], ix["ddate"], ix.get("qtrs"), ix["value"]
        i_seg, i_dimh = ix.get("segments"), ix.get("dimh")
        for line in f:
            if "ConcentrationRiskPercentage" not in line:
                continue
            p = line.rstrip("\n").split("\t")
            if len(p) < len(hdr) - 2 or p[i_tag] not in CONC_FACTS:
                continue
            try:
                v = float(p[i_val])
            except (ValueError, IndexError):
                continue
            seg = p[i_seg] if i_seg is not None else None
            dimh = p[i_dimh] if i_dimh is not None else None
            q = int(p[i_qtrs]) if i_qtrs is not None and p[i_qtrs].isdigit() else 0
            raw.setdefault(p[i_adsh], []).append((seg, dimh, p[i_ddate], q, v))
    if not raw:
        return {}
    segs = {}
    need = {r[1] for rows in raw.values() for r in rows if r[0] is None and r[1]}
    if need and dim_m:
        with zf.open(dim_m) as fh:
            f = _io.TextIOWrapper(fh, encoding="utf-8", errors="replace")
            hdr = f.readline().rstrip("\n").split("\t")
            ix = {h: i for i, h in enumerate(hdr)}
            for line in f:
                p = line.rstrip("\n").split("\t")
                h = p[ix["dimhash"]] if len(p) > ix["dimhash"] else None
                if h in need:
                    segs[h] = p[ix["segments"]] if len(p) > ix["segments"] else ""
    subs = {}
    with zf.open(sub_m) as fh:
        f = _io.TextIOWrapper(fh, encoding="utf-8", errors="replace")
        hdr = f.readline().rstrip("\n").split("\t")
        ix = {h: i for i, h in enumerate(hdr)}
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) < len(hdr) or p[ix["adsh"]] not in raw:
                continue
            subs[p[ix["adsh"]]] = p
    out = {}
    for adsh, rows in raw.items():
        s = subs.get(adsh)
        if not s:
            continue
        g = lambda k: s[ix[k]] if k in ix else ""  # noqa: E731
        facts = []
        for seg, dimh, ddate, q, v in rows:
            dims = parse_segments(seg if seg is not None else segs.get(dimh, ""))
            end = _ymd(ddate)
            start = None
            if q and end:
                try:
                    import datetime as _dt
                    e = _dt.date.fromisoformat(end)
                    m = e.month - 3 * q
                    y = e.year + (m - 1) // 12
                    m = (m - 1) % 12 + 1
                    start = _dt.date(y, m, 1).isoformat()
                except ValueError:
                    start = None
            facts.append((dims, start, end, v))
        links = links_from_dims(facts)
        if links:
            try:
                cik = int(g("cik"))
            except ValueError:
                continue
            out[adsh] = {"cik": cik, "name": g("name"), "form": g("form"), "filed": _ymd(g("filed")), "period": _ymd(g("period")), "links": links}
    return out


GENERIC_TAILS = {"STORES", "GROUP", "HOLDING", "HOLDINGS", "INTERNATIONAL", "INTL", "AFFILIATES", "SUBSIDIARIES",
                 "ANDAFFILIATES", "ANDSUBSIDIARIES", "ANDITSAFFILIATES", "ANDITSSUBSIDIARIES", "ITSAFFILIATES", "ITSSUBSIDIARIES",
                 "USA", "US", "AMERICA", "NORTHAMERICA", "WORLDWIDE", "GLOBAL", "COMPANIES", "ENTERPRISES", "ANDCOMPANY"}


class NameIndex:
    """Counterparty label -> ticker. Exact normalized match, or the label is a listed company's name plus a
    generic tail ('Walmart Stores', 'Apple and its affiliates'). Stricter than match_counterparty so that a
    universe-wide graph doesn't create false links ('Target Hospitality' is not Target)."""

    def __init__(self, names: dict):
        self.exact = {k: v for k, v in names.items() if len(k) >= 3}
        self.by5 = {}
        for k, v in self.exact.items():
            if len(k) >= 5:
                self.by5.setdefault(k[:5], []).append((k, v))

    def match(self, label: str) -> str | None:
        n = norm_name(label)
        if len(n) < 3:
            return None
        if n in self.exact:
            return self.exact[n]
        best = None
        for k, v in self.by5.get(n[:5], []):
            if n.startswith(k) and (n[len(k):] in GENERIC_TAILS) and (best is None or len(k) > len(best[0])):
                best = (k, v)
        return best[1] if best else None
