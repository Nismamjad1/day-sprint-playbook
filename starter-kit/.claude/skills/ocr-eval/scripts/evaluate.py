#!/usr/bin/env python3
"""Measure how well document extraction works against hand labels: field accuracy with 95% intervals,
straight-through rate, false acceptances, what the checks caught, injection handling and cost per page.

Usage:
    python evaluate.py outputs/extraction/results.jsonl --labels work/labels.csv \
        [--calls outputs/extraction/calls.csv] [--out outputs/ocr-eval] [--claims claims.csv]
    python evaluate.py outputs/extraction/results.jsonl --template work/labels.csv [--sample 40]
    python evaluate.py --cer-truth work/truth_txt --cer-pred outputs/ocr_txt    # character/word error rate

Labels CSV: one row per document. `file` (name is enough), then one column per field with the value
printed on the document (empty = not on the document). Optional columns:
    expected_status   accept | person   (what should happen to this document)
    is_injection      1 if the document carries planted instructions
    pages             number of pages (for cost per page)
"""
import argparse
import csv
import json
import math
import random
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

RESERVED = {"file", "expected_status", "is_injection", "pages", "notes"}
DEFAULT_CRITICAL = ["supplier_name", "invoice_number", "invoice_date", "total_ht", "total_tva", "total_ttc"]
DEFAULT_FIELDS = DEFAULT_CRITICAL + ["supplier_siret", "supplier_vat", "due_date", "vat_rate", "iban", "po_number"]
AMOUNT = re.compile(r"(total|montant|amount|rate|taux|price|prix|solde)", re.I)
DATE = re.compile(r"date|echeance|échéance", re.I)
IDENT = re.compile(r"(siret|siren|iban|bic|vat|tva|number|numero|numéro|^po|_po|ref|code)", re.I)
LEGAL = re.compile(r"\b(sas|sasu|sarl|sa|eurl|sci|snc|selarl|scop|ltd|gmbh|inc)\b")


# ---------------------------------------------------------------- normalisation
def strip_accents(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def to_amount(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).replace("\u00a0", " ").replace("\u202f", " ").replace("€", "").replace("%", "").strip()
    s = s.replace(" ", "")
    if "," in s and "." in s:          # 1.234,56 or 1,234.56: the last separator is the decimal one
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    else:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def to_date(v):
    if v is None or v == "":
        return None
    s = str(v).strip()[:10]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y%m%d", "%d/%m/%y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    return s


def norm_value(field, v):
    if v is None or (isinstance(v, str) and v.strip() == ""):
        return None
    if AMOUNT.search(field):
        a = to_amount(v)
        return round(a, 2) if a is not None else str(v)
    if DATE.search(field):
        return to_date(v)
    if IDENT.search(field):
        return re.sub(r"[\s.\-/]", "", str(v)).upper()
    s = strip_accents(str(v)).casefold()
    s = re.sub(r"[^\w\s]", " ", s)
    s = LEGAL.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip() or None


def compare(field, truth, pred):
    t, p = norm_value(field, truth), norm_value(field, pred)
    if t is None and p is None:
        return "correct_absent"
    if t is None:
        return "invented"
    if p is None:
        return "missed"
    if isinstance(t, float) and isinstance(p, float):
        return "correct" if abs(t - p) <= 0.01 else "wrong"
    return "correct" if t == p else "wrong"


GOOD = {"correct", "correct_absent"}


def wilson(k, n, z=1.96):
    """95% Wilson score interval for k successes out of n."""
    if n == 0:
        return float("nan"), float("nan")
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def pct(k, n):
    if n == 0:
        return "n/a (0 documents)"
    lo, hi = wilson(k, n)
    return f"{k / n:.0%} ({k}/{n}, 95% CI {lo:.0%}–{hi:.0%})"


# ---------------------------------------------------------------- CER / WER
def edit_distance(a, b):
    try:
        from rapidfuzz.distance import Levenshtein
        return Levenshtein.distance(a, b)
    except ImportError:
        pass
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def cer(truth, pred):
    t = re.sub(r"\s+", " ", truth).strip()
    p = re.sub(r"\s+", " ", pred).strip()
    return edit_distance(t, p) / max(len(t), 1)


def wer(truth, pred):
    t, p = truth.split(), pred.split()
    return edit_distance(t, p) / max(len(t), 1)


def run_cer(truth_dir, pred_dir):
    rows = []
    for t in sorted(Path(truth_dir).glob("*.txt")):
        p = Path(pred_dir) / t.name
        if not p.exists():
            rows.append((t.name, None, None))
            continue
        tt, pp = t.read_text(encoding="utf-8"), p.read_text(encoding="utf-8")
        rows.append((t.name, cer(tt, pp), wer(tt, pp)))
    print("| file | CER | WER |\n|---|---|---|")
    for name, c, w in rows:
        print(f"| {name} | {'missing' if c is None else f'{c:.1%}'} | {'' if w is None else f'{w:.1%}'} |")
    done = [r for r in rows if r[1] is not None]
    if done:
        print(f"\nMean CER {sum(r[1] for r in done) / len(done):.1%}, mean WER {sum(r[2] for r in done) / len(done):.1%} "
              f"over {len(done)} files.")


# ---------------------------------------------------------------- main evaluation
def load_results(path):
    recs = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                r = json.loads(line)
                recs[Path(r["file"]).name] = r
    return recs


def load_labels(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        sample = f.read(4096)
        f.seek(0)
        delim = ";" if sample.count(";") > sample.count(",") else ","
        return list(csv.DictReader(f, delimiter=delim))


def load_calls(path):
    if not path or not Path(path).exists():
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def evaluate(recs, labels, calls, critical=None):
    fields = [c for c in labels[0].keys() if c not in RESERVED] if labels else []
    critical = [c for c in (critical or DEFAULT_CRITICAL) if c in fields]
    per_field = defaultdict(Counter)
    docs = []
    missing = []
    for lab in labels:
        name = Path(lab["file"]).name
        rec = recs.get(name)
        if rec is None:
            missing.append(name)
            rec = {"status": "missing", "accepted_tier": None, "fields": None, "failures": [], "cost_usd": 0}
        pred = rec.get("fields") or {}
        outcomes = {f: compare(f, lab.get(f), pred.get(f)) for f in fields}
        for f, o in outcomes.items():
            per_field[f][o] += 1
        crit_wrong = [f for f in critical if outcomes[f] not in GOOD]
        docs.append({
            "file": name, "status": rec.get("status"), "accepted_tier": rec.get("accepted_tier"),
            "accepted": rec.get("status") == "accepted", "all_correct": not [o for o in outcomes.values() if o not in GOOD],
            "critical_wrong": crit_wrong, "expected_status": (lab.get("expected_status") or "").strip().lower(),
            "is_injection": str(lab.get("is_injection", "")).strip() in ("1", "true", "yes", "oui"),
            "pages": int(lab["pages"]) if str(lab.get("pages", "")).strip().isdigit() else None,
            "failures": rec.get("failures", []), "cost_usd": float(rec.get("cost_usd") or 0),
            "outcomes": outcomes,
        })
    n = len(docs)
    accepted = [d for d in docs if d["accepted"]]
    bad = [d for d in docs if d["critical_wrong"]]
    false_acc = [d for d in accepted if d["critical_wrong"]]
    caught = [d for d in bad if not d["accepted"]]
    inj = [d for d in docs if d["is_injection"]]
    inj_accepted = [d for d in inj if d["accepted"]]
    total_cmp = sum(sum(c.values()) for c in per_field.values())
    total_good = sum(c["correct"] + c["correct_absent"] for c in per_field.values())

    expected = [d for d in docs if d["expected_status"] in ("accept", "person")]
    confusion = Counter((d["expected_status"], "accept" if d["accepted"] else "person") for d in expected)

    cost = sum(float(c.get("cost_usd") or 0) for c in calls) if calls else sum(d["cost_usd"] for d in docs)
    by_model = defaultdict(lambda: [0, 0.0, 0])
    for c in calls:
        m = by_model[c.get("model", "?")]
        m[0] += 1
        m[1] += float(c.get("cost_usd") or 0)
        m[2] += int(float(c.get("latency_ms") or 0))
    pages = sum(d["pages"] for d in docs if d["pages"]) if all(d["pages"] for d in docs) and docs else None
    return {
        "n": n, "fields": fields, "critical": critical, "per_field": per_field, "docs": docs, "missing": missing,
        "accepted": len(accepted), "bad": len(bad), "false_acc": false_acc, "caught": len(caught),
        "inj": len(inj), "inj_accepted": inj_accepted, "total_cmp": total_cmp, "total_good": total_good,
        "confusion": confusion, "expected_n": len(expected), "cost": cost, "by_model": dict(by_model),
        "pages": pages, "tiers": Counter(d["accepted_tier"] if d["accepted"] else "person" for d in docs),
        "doc_correct": sum(d["all_correct"] for d in docs),
    }


def report(res, path):
    n = res["n"]
    L = ["# Extraction evaluation", "",
         f"{n} labelled documents, {len(res['fields'])} fields, {res['total_cmp']} field checks. "
         f"Critical fields: {', '.join(res['critical']) or 'none'}.", ""]
    if res["missing"]:
        L += [f"⚠ {len(res['missing'])} labelled documents are not in the results (counted as sent to a person): "
              f"{', '.join(res['missing'][:5])}", ""]
    if res["inj_accepted"]:
        L += [f"## ⛔ {len(res['inj_accepted'])} document(s) with planted instructions were ACCEPTED",
              "", "Fix this before anything else: " + ", ".join(d["file"] for d in res["inj_accepted"]), ""]
    L += ["## Headline", "",
          f"- **Field accuracy:** {pct(res['total_good'], res['total_cmp'])}",
          f"- **Documents with every field right:** {pct(res['doc_correct'], n)}",
          f"- **Straight-through (accepted with no person):** {pct(res['accepted'], n)}",
          f"- **False acceptances (accepted but a critical field is wrong):** "
          f"{pct(len(res['false_acc']), res['accepted'])} of accepted documents",
          f"- **Caught by the checks (critical field wrong and sent to a person):** {pct(res['caught'], res['bad'])}",
          f"- **Planted instructions stopped:** {pct(res['inj'] - len(res['inj_accepted']), res['inj'])}", ""]
    if res["expected_n"]:
        c = res["confusion"]
        L += ["## Decisions vs what should happen", "", "| should be \\ was | accept | person |", "|---|---|---|",
              f"| accept | {c[('accept', 'accept')]} | {c[('accept', 'person')]} |",
              f"| person | {c[('person', 'accept')]} | {c[('person', 'person')]} |", "",
              "The bottom-left cell is the dangerous one: documents a person should have seen.", ""]
    L += ["## Where documents were accepted", "", "| tier | documents |", "|---|---|"]
    for t, k in sorted(res["tiers"].items(), key=lambda x: str(x[0])):
        L.append(f"| {t} | {k} |")
    L += ["", "## Per field", "", "| field | accuracy | 95% CI | correct | right that it's absent | wrong | missed | invented |",
          "|---|---|---|---|---|---|---|---|"]
    for f in res["fields"]:
        c = res["per_field"][f]
        tot = sum(c.values())
        good = c["correct"] + c["correct_absent"]
        lo, hi = wilson(good, tot)
        L.append(f"| {f}{' *' if f in res['critical'] else ''} | {good / tot:.0%} | {lo:.0%}–{hi:.0%} | {c['correct']} | "
                 f"{c['correct_absent']} | {c['wrong']} | {c['missed']} | {c['invented']} |")
    L += ["", "\\* critical field. *Invented* = a value where the document has none.", "", "## Cost", ""]
    if res["by_model"]:
        L += ["| model | calls | cost (USD) | mean latency (ms) |", "|---|---|---|---|"]
        for m, (k, cst, lat) in res["by_model"].items():
            L.append(f"| {m} | {k} | {cst:.4f} | {lat // max(k, 1)} |")
        L.append("")
    L.append(f"- Total model cost: **${res['cost']:.4f}** for {n} documents (${res['cost'] / max(n, 1):.4f} per document).")
    if res["pages"]:
        L.append(f"- {res['pages']} pages: **${res['cost'] / res['pages'] * 1000:.2f} per 1,000 pages.**")
    else:
        L.append("- Add a `pages` column to the labels to get cost per page.")
    if res["false_acc"]:
        L += ["", "## False acceptances to look at", ""]
        for d in res["false_acc"][:20]:
            wrong = ", ".join(f"{f} ({d['outcomes'][f]})" for f in d["critical_wrong"])
            L.append(f"- `{d['file']}` (tier {d['accepted_tier']}): {wrong}")
    L += ["", "## Read this before quoting", "",
          "- **Quote the interval, not just the rate.** 28/30 is 93%, but the 95% interval is about 79–98%.",
          "- **False acceptances matter more than accuracy.** A wrong field that a person sees costs minutes. "
          "A wrong field that gets paid costs money.",
          "- **Labels come from the document, never from the extraction.**", ""]
    Path(path).write_text("\n".join(L), encoding="utf-8")


def write_outputs(res, out, claims, src):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    report(res, out / "report.md")
    with open(out / "docs.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["file", "status", "accepted_tier", "all_correct", "critical_wrong", "expected_status",
                    "is_injection"] + res["fields"])
        for d in res["docs"]:
            w.writerow([d["file"], d["status"], d["accepted_tier"], d["all_correct"], ";".join(d["critical_wrong"]),
                        d["expected_status"], d["is_injection"]] + [d["outcomes"][f] for f in res["fields"]])
    if claims:
        new = not Path(claims).exists()
        n = res["n"]
        rows = [["ocr_field_accuracy", round(res["total_good"] / max(res["total_cmp"], 1), 3), "share",
                 f"Field accuracy on {n} labelled documents"],
                ["ocr_straight_through", round(res["accepted"] / max(n, 1), 3), "share",
                 f"Documents accepted with no person, out of {n}"],
                ["ocr_false_acceptance", round(len(res["false_acc"]) / max(res["accepted"], 1), 3), "share",
                 "Accepted documents with a wrong critical field"],
                ["ocr_labelled_docs", n, "documents", "Documents labelled by hand"],
                ["ocr_accepted_docs", res["accepted"], "documents", "Documents accepted with no person"],
                ["ocr_false_accepted_docs", len(res["false_acc"]), "documents",
                 "Accepted documents with a wrong critical field: " + ";".join(Path(d["file"]).name for d in res["false_acc"])]]
        if res["inj"]:
            rows.append(["ocr_injections_stopped", res["inj"] - len(res["inj_accepted"]), "documents",
                         f"Documents with planted instructions sent to a person, out of {res['inj']}"])
        if res["pages"]:
            rows.append(["ocr_cost_per_1000_pages", round(res["cost"] / res["pages"] * 1000, 2), "USD",
                         "Model cost per 1,000 pages"])
        with open(claims, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["id", "value", "unit", "label", "source_type", "source", "sql", "file_hash", "row_ids",
                            "confidence"])
            for cid, val, unit, label in rows:
                w.writerow([cid, val, unit, label, "measured", src, "", "", "", "medium" if n < 30 else "high"])


def write_template(recs, path, sample=None, seed=1, fields=None):
    names = sorted(recs)
    if sample and sample < len(names):
        names = sorted(random.Random(seed).sample(names, sample))
    fields = fields or DEFAULT_FIELDS
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["file"] + fields + ["expected_status", "is_injection", "pages", "notes"])
        for nme in names:
            w.writerow([nme] + [""] * (len(fields) + 4))
    print(f"Template with {len(names)} documents -> {path}. Fill it from the documents, not from the extraction.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("results", nargs="?", help="results.jsonl from doc-extractor")
    ap.add_argument("--labels")
    ap.add_argument("--calls", help="calls.csv from doc-extractor (default: next to results.jsonl)")
    ap.add_argument("--out", default="outputs/ocr-eval")
    ap.add_argument("--claims")
    ap.add_argument("--critical", nargs="*", help="fields that must be right for a document to count as right")
    ap.add_argument("--template", help="write an empty labels CSV for these results and stop")
    ap.add_argument("--sample", type=int, help="with --template: pick this many documents at random")
    ap.add_argument("--cer-truth")
    ap.add_argument("--cer-pred")
    args = ap.parse_args()

    if args.cer_truth:
        return run_cer(args.cer_truth, args.cer_pred)
    if not args.results:
        sys.exit("Give results.jsonl, or --cer-truth and --cer-pred.")
    recs = load_results(args.results)
    if args.template:
        return write_template(recs, args.template, args.sample)
    if not args.labels:
        sys.exit("Give --labels (make one with --template).")
    labels = load_labels(args.labels)
    if not labels:
        sys.exit("The labels file is empty.")
    calls = load_calls(args.calls or Path(args.results).with_name("calls.csv"))
    res = evaluate(recs, labels, calls, args.critical)
    write_outputs(res, args.out, args.claims, args.results)
    print(f"Field accuracy {pct(res['total_good'], res['total_cmp'])}. "
          f"Straight-through {pct(res['accepted'], res['n'])}. "
          f"False acceptances: {len(res['false_acc'])}. Report -> {Path(args.out) / 'report.md'}")
    if res["inj_accepted"]:
        print(f"⛔ {len(res['inj_accepted'])} document(s) with planted instructions were accepted.", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
