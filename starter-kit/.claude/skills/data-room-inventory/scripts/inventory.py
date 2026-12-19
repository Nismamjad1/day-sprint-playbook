#!/usr/bin/env python3
"""List every file in a data room: what it is, how big, which business stream, and what links to what.

Usage:
    python inventory.py data/ [--out outputs/01-inventory.md] [--csv outputs/inventory.csv]
                              [--links outputs/inventory_links.csv] [--claims claims.csv]

Read-only. For each file: kind (table, ledger, pdf, scan, image, audio, video, email export, notes, archive),
size, a short hash, duplicates, rows and columns or pages, the business stream it most likely belongs to,
and links between tables: ID columns whose values overlap, with the share of values found on the other side.
Run data-profiler next for the deep check of each table.
"""
import argparse
import csv
import hashlib
import json
import re
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

TABLE_EXT = {".csv", ".tsv", ".txt"}
EXCEL_EXT = {".xlsx", ".xlsm", ".xls"}
KIND_BY_EXT = {
    ".pdf": "pdf", ".png": "image", ".jpg": "image", ".jpeg": "image", ".tif": "image", ".tiff": "image",
    ".heic": "image", ".mp3": "audio", ".wav": "audio", ".m4a": "audio", ".ogg": "audio", ".flac": "audio",
    ".mp4": "video", ".mov": "video", ".webm": "video", ".jsonl": "records", ".json": "records",
    ".eml": "email", ".msg": "email", ".mbox": "email", ".docx": "document", ".doc": "document",
    ".pptx": "slides", ".md": "notes", ".zip": "archive", ".parquet": "table", ".xml": "xml",
    ".srt": "transcript", ".vtt": "transcript",
}
# Business streams: keywords looked for in the path, the column names and the first lines (French and English).
STREAMS = {
    "purchase-to-pay": r"factur|invoice|fournisseur|supplier|vendor|achat|purchase|\bpo\b|bon.?de.?commande|avoir",
    "record-to-report": r"\bfec\b|grand.?livre|ledger|journal|compta|ecriture|écriture|balance|bilan|closing",
    "order-to-cash": r"\bclient|customer|vente|sales|devis|quote|encaissement|receivable|relance",
    "leads and CRM": r"\blead|prospect|crm|opportunit|pipeline|campagne|campaign",
    "people and payroll": r"paie|payroll|salaire|salary|\brh\b|\bhr\b|employ|effectif|timesheet|feuille.?de.?temps",
    "operations log": r"event|log|ticket|timestamp|workflow|activit|statut|status|step|étape",
    "treasury": r"bank|banque|iban|virement|wire|cash|trésorerie|tresorerie|payment|paiement",
    "compliance": r"\bkyc|mifid|lcb|aml|conformit|compliance|pep\b|sanction",
    "interviews": r"entretien|interview|transcript|verbatim",
    "portfolio": r"commitment|engagement|fund|fonds|\bnav\b|capital.?call|appel.?de.?fonds|portfolio",
}
ID_COL = re.compile(r"(^id$|_id$|^id_|ref$|_ref|^ref|num$|_num|^num|code$|_code|siret|siren|iban|case|dossier|numero|n°)", re.I)
FR_WORDS = set("le la les des une est pour que qui dans pas sur avec nous vous mais".split())
EN_WORDS = set("the and for that with this are from you not have but".split())


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def encoding_of(path):
    raw = path.read_bytes()[:200_000]
    try:
        raw.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        return "latin-1"


def delimiter_of(lines):
    counts = {d: sum(line.count(d) for line in lines) for d in [";", ",", "\t", "|"]}
    return max(counts, key=counts.get)


def is_table(lines):
    lines = [x for x in lines[:10] if x.strip()]
    if len(lines) < 2:
        return False
    d = delimiter_of(lines)
    counts = [x.count(d) for x in lines]
    return counts[0] >= 2 and sum(c == counts[0] for c in counts) >= 0.8 * len(counts)


def language(text):
    words = re.findall(r"[a-zàâçéèêëîïôûùüÿœ]+", text.lower())
    fr, en = sum(w in FR_WORDS for w in words), sum(w in EN_WORDS for w in words)
    return "fr" if fr > en and fr >= 3 else "en" if en > fr and en >= 3 else ""


def stream_of(text):
    hits = {s: len(re.findall(p, text, re.I)) for s, p in STREAMS.items()}
    best = sorted((n, s) for s, n in hits.items() if n)
    return best[-1][1] if best else "unknown"


def read_table(path, kind):
    """Returns (DataFrame or None, notes)."""
    try:
        if kind == "excel":
            sheets = pd.read_excel(path, sheet_name=None, dtype=str)
            name, df = max(sheets.items(), key=lambda kv: len(kv[1]))
            return df, {"sheets": len(sheets), "largest_sheet": name}
        if path.suffix.lower() == ".parquet":
            return pd.read_parquet(path).astype(str), {}
        if kind == "records":
            if path.suffix.lower() == ".jsonl":
                rows = [json.loads(x) for x in path.read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
            else:
                data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
                rows = data if isinstance(data, list) else next((v for v in data.values() if isinstance(v, list)), [data])
            rows = [r for r in rows if isinstance(r, dict)]
            df = pd.DataFrame(rows)
            return df.map(lambda v: v if isinstance(v, str) else json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else str(v)), {}
        enc = encoding_of(path)
        head = path.read_text(encoding=enc, errors="replace").splitlines()[:20]
        return pd.read_csv(path, sep=delimiter_of(head), encoding=enc, dtype=str, on_bad_lines="skip",
                           engine="python"), {"encoding": enc, "separator": delimiter_of(head)}
    except Exception as e:
        return None, {"error": f"{type(e).__name__}: {str(e)[:120]}"}


def pdf_info(path):
    try:
        import pymupdf
    except ImportError:
        try:
            import fitz as pymupdf  # older PyMuPDF
        except ImportError:
            return {"pages": None, "text_layer": None, "first_text": ""}
    try:
        with pymupdf.open(path) as doc:
            text = "".join(doc[i].get_text() for i in range(min(len(doc), 2)))
            return {"pages": len(doc), "text_layer": len(text.strip()) > 50, "first_text": text[:2000]}
    except Exception as e:
        return {"pages": None, "text_layer": None, "first_text": "", "error": str(e)[:120]}


def describe(path, root):
    ext = path.suffix.lower()
    rel = str(path.relative_to(root))
    row = {"file": rel, "ext": ext or "(none)", "bytes": path.stat().st_size, "sha256": sha256(path)[:12],
           "kind": KIND_BY_EXT.get(ext, "other"), "rows": "", "columns": "", "pages": "", "language": "",
           "stream": "", "notes": ""}
    text_for_stream, df = rel, None
    if ext in TABLE_EXT | {".srt", ".vtt"}:
        enc = encoding_of(path)
        lines = path.read_text(encoding=enc, errors="replace").splitlines()
        if ext in {".csv", ".tsv"} or is_table(lines):
            row["kind"] = "ledger" if re.search(r"journalcode|comptenum|ecriturenum", lines[0] if lines else "", re.I) else "table"
        else:
            row["kind"] = "transcript" if ext in {".srt", ".vtt"} else "notes"
            body = "\n".join(lines[:200])
            row["rows"], row["language"] = len([x for x in lines if x.strip()]), language(body)
            text_for_stream += " " + body
    elif ext in EXCEL_EXT:
        row["kind"] = "excel"
    elif ext == ".pdf":
        info = pdf_info(path)
        row["pages"] = info["pages"] if info["pages"] is not None else ""
        if info["text_layer"] is False:
            row["kind"], row["notes"] = "scan", "no text layer: needs OCR"
        elif info["text_layer"]:
            row["language"] = language(info["first_text"])
        text_for_stream += " " + info["first_text"]
    elif ext == ".zip":
        try:
            with zipfile.ZipFile(path) as z:
                row["notes"] = f"{len(z.namelist())} files inside, not opened"
        except zipfile.BadZipFile:
            row["notes"] = "not a valid zip"
    if row["kind"] in {"table", "ledger", "excel", "records"}:
        df, notes = read_table(path, row["kind"])
        if df is not None:
            row["rows"], row["columns"] = len(df), len(df.columns)
            text_for_stream += " " + " ".join(map(str, df.columns)) + " " + df.head(5).to_string()[:2000]
            row["notes"] = "; ".join(f"{k} {v}" for k, v in notes.items())
        else:
            row["notes"] = notes.get("error", "")
    row["stream"] = "record-to-report" if row["kind"] == "ledger" else stream_of(" ".join([rel] * 3) + " " + text_for_stream)
    return row, df


def find_links(frames, min_overlap=0.5, min_values=5):
    """ID-like columns whose values overlap between two files."""
    cols = []
    for file, df in frames.items():
        for c in df.columns:
            if not ID_COL.search(str(c)):
                continue
            vals = set(df[c].dropna().astype(str).str.strip())
            vals.discard("")
            vals.discard("nan")
            if len(vals) >= min_values and len(vals) <= 200_000:
                cols.append((file, str(c), vals))
    links = []
    for i, (fa, ca, va) in enumerate(cols):
        for fb, cb, vb in cols[i + 1:]:
            if fa == fb:
                continue
            common = len(va & vb)
            if not common:
                continue
            a_in_b, b_in_a = common / len(va), common / len(vb)
            if max(a_in_b, b_in_a) >= min_overlap and common >= min_values:
                links.append({"left": fa, "left_column": ca, "right": fb, "right_column": cb, "common_values": common,
                              "left_found_in_right_pct": round(100 * a_in_b, 1),
                              "right_found_in_left_pct": round(100 * b_in_a, 1)})
    return sorted(links, key=lambda x: -x["common_values"])


def mermaid(links):
    """Schema diagram. A key column shared by 3+ files becomes one hub node instead of a tangle of pairs."""
    by_key = defaultdict(set)
    for l in links:
        if l["left_column"] == l["right_column"]:
            by_key[l["left_column"]] |= {l["left"], l["right"]}
    hubs = {k: files for k, files in by_key.items() if len(files) >= 3}
    ids, lines, drawn = {}, ["```mermaid", "graph LR"], set()

    def node(f):
        if f not in ids:
            ids[f] = f"F{len(ids)}"
            lines.append(f'  {ids[f]}["{f}"]')
        return ids[f]
    for i, (key, files) in enumerate(sorted(hubs.items())):
        lines.append(f'  K{i}(("{key}"))')
        for f in sorted(files):
            lines.append(f"  K{i} --- {node(f)}")
    for l in links:
        pair = frozenset((l["left"], l["right"]))
        if (l["left_column"] == l["right_column"] and l["left_column"] in hubs) or pair in drawn:
            continue
        drawn.add(pair)
        lines.append(f'  {node(l["left"])} -- "{l["left_column"]} = {l["right_column"]} '
                     f'({l["left_found_in_right_pct"]:.0f}%)" --- {node(l["right"])}')
    return lines + ["```"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("data_dir")
    ap.add_argument("--out", default="outputs/01-inventory.md")
    ap.add_argument("--csv", default="outputs/inventory.csv")
    ap.add_argument("--links", default="outputs/inventory_links.csv")
    ap.add_argument("--claims")
    args = ap.parse_args()

    root = Path(args.data_dir)
    files = sorted(p for p in root.rglob("*") if p.is_file() and not p.name.startswith("."))
    if not files:
        sys.exit(f"No files in {root}")
    rows, frames = [], {}
    for p in files:
        row, df = describe(p, root)
        rows.append(row)
        if df is not None:
            frames[row["file"]] = df
    by_hash = defaultdict(list)
    for r in rows:
        by_hash[r["sha256"]].append(r["file"])
    for r in rows:
        twins = [f for f in by_hash[r["sha256"]] if f != r["file"]]
        if twins:
            r["notes"] = (r["notes"] + "; " if r["notes"] else "") + "same bytes as " + ", ".join(twins)
    links = find_links(frames)

    for path in (args.out, args.csv, args.links):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(args.csv, index=False)
    pd.DataFrame(links, columns=["left", "left_column", "right", "right_column", "common_values",
                                 "left_found_in_right_pct", "right_found_in_left_pct"]).to_csv(args.links, index=False)

    kinds, streams = Counter(r["kind"] for r in rows), Counter(r["stream"] for r in rows)
    dupes = sum(1 for v in by_hash.values() if len(v) > 1)
    total_mb = sum(r["bytes"] for r in rows) / 1e6
    L = [f"# Data room inventory: {root}", "",
         f"**{len(rows)} files, {total_mb:,.1f} MB.** " + ", ".join(f"{n} {k}" for k, n in kinds.most_common()) + ".",
         f"Duplicate files (same bytes): {dupes}." if dupes else "No duplicate files.", "",
         "## By business stream", "", "| stream | files |", "|---|---|"]
    L += [f"| {s} | {n} |" for s, n in streams.most_common()]
    L += ["", "The stream is a guess from file names, column names and first lines. Correct it by hand where it's wrong.", "",
          "## Files", "", "| file | kind | size | rows | cols | pages | lang | stream | notes |", "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        size = f"{r['bytes'] / 1e6:.1f} MB" if r["bytes"] >= 1e6 else f"{r['bytes'] / 1e3:.0f} KB"
        L.append(f"| `{r['file']}` | {r['kind']} | {size} | {r['rows']} | {r['columns']} | {r['pages']} | "
                 f"{r['language']} | {r['stream']} | {r['notes']} |")
    L += ["", "## What links to what", ""]
    if links:
        L += [f"{len(links)} links found between ID-like columns (values that appear on both sides).", "",
              "| left | column | right | column | common values | left found in right | right found in left |",
              "|---|---|---|---|---|---|---|"]
        L += [f"| `{l['left']}` | {l['left_column']} | `{l['right']}` | {l['right_column']} | {l['common_values']:,} | "
              f"{l['left_found_in_right_pct']}% | {l['right_found_in_left_pct']}% |" for l in links]
        L += [""] + mermaid(links)
        L += ["", "Below 90% found means some rows won't join: open cases, another period, or IDs hashed differently "
                  "per file during anonymisation. Check before joining."]
    else:
        L.append("No links found between ID-like columns. Check the column names, or whether IDs were hashed per file.")
    unread = [r for r in rows if r["kind"] in {"scan", "image", "audio", "video", "archive", "other", "email", "xml"}]
    if unread:
        L += ["", "## Not read here (needs another skill)", ""]
        L += [f"- `{r['file']}` ({r['kind']}): " + {"scan": "doc-extractor with OCR", "image": "doc-extractor with OCR",
              "audio": "transcribe-interviews", "video": "transcribe-interviews", "archive": "unzip into a copy first",
              "email": "convert to JSONL first", "xml": "check if it is Factur-X or a ledger export"}.get(r["kind"], "look by hand")
              for r in unread]
    Path(args.out).write_text("\n".join(L) + "\n", encoding="utf-8")

    if args.claims:
        new = not Path(args.claims).exists()
        with open(args.claims, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["id", "value", "unit", "label", "source_type", "source", "sql", "file_hash", "row_ids", "confidence"])
            w.writerow(["inv_files", len(rows), "files", f"Files in {root}", "measured", args.csv, "", "", "", "high"])
            for k, n in kinds.items():
                w.writerow([f"inv_files_{k}", n, "files", f"Files of kind {k}", "measured", args.csv, "", "", "", "high"])
    print(f"{len(rows)} files ({', '.join(f'{n} {k}' for k, n in kinds.most_common())}), {len(links)} links. -> {args.out}")


if __name__ == "__main__":
    main()
