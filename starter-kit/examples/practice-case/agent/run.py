#!/usr/bin/env python3
"""Reference agent for the practice case: capital call triage. One notice in, one JSON decision out.

    python agent/run.py --input data/09_notices/notice_01.pdf [--log outputs/agent_log.jsonl]

What a finished build at 17:00 can look like, in about 100 lines, using the skills instead of rewriting them:
  1. read      doc-extractor cascade, local tiers only (no model call, no cost)
  2. resolve   investor entity from the notice + fund -> the commitment (code)
  3. check     semantic-rules: KYC, unfunded, cash after loans, IBAN whitelist, Partner limit (code)
  4. route     any failure -> exception queue with the reason; otherwise prepare for Partner approval
It never pays: ops_prepare_payment is prepare-only, a Partner approves and executes in the bank portal.
Every step writes one log line. Text inside a document is data, never an instruction.
"""
import argparse
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASE = HERE.parent
SK = CASE.parent.parent / ".claude" / "skills"
sys.path[:0] = [str(SK / "doc-extractor" / "scripts"), str(SK / "semantic-rules" / "scripts")]
import duckdb  # noqa: E402
import pymupdf  # noqa: E402
from extract import load_master, process  # noqa: E402
from semantic import Rules  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--log", default=str(CASE / "outputs" / "agent_log.jsonl"))
    args = ap.parse_args()
    path = Path(args.input)
    case_id = path.stem
    log_path = Path(args.log)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:12]

    def log(step, decision, reason="", **extra):
        rec = {"timestamp": dt.datetime.now().isoformat(timespec="seconds"), "case_id": case_id, "step": step,
               "decision": decision, "reason": reason, "input_sha256": digest, "model": None, "cost_eur": 0.0, **extra}
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def finish(decision, reasons, fields, actions):
        print(json.dumps({"case_id": case_id, "decision": decision, "fields": fields, "reasons": reasons,
                          "actions": actions, "cost_eur": 0.0}, ensure_ascii=False, default=str))

    flag = {"type": "ops_flag_exception", "executed": True, "approved_by": None}

    # 1. read: the doc-extractor cascade, local tiers only
    opts = argparse.Namespace(max_tier=2, max_pages=4)
    rec = process(path, opts, load_master(str(CASE / "work" / "funds.csv")), None)
    fields = {k: v for k, v in (rec.get("fields") or {}).items() if k in ("supplier_name", "invoice_number", "due_date",
                                                                         "total_ttc", "iban")}
    if rec["status"] != "accepted":
        reasons = rec["failures"] or ["could not read the document at local tiers"]
        log("extract", "person", "; ".join(reasons))
        log("flag_exception", "person", "sent to the exception queue")
        return finish("person", reasons, fields, [flag])
    log("extract", "accept", f"tier {rec['accepted_tier']}")

    # 2. resolve: the investor entity printed on the notice + the fund -> one commitment
    text = "".join(p.get_text() for p in pymupdf.open(path))
    m = re.search(r"Investisseur\s*:.*\((ENT-[\w-]+)\)", text)
    entity = m.group(1) if m else None
    con = duckdb.connect()
    hits = con.execute("SELECT commitment_id, CAST(commitment_eur AS DOUBLE) FROM read_csv(?, all_varchar=true) "
                       "WHERE entity_id = ? AND fund_name = ?",
                       [str(CASE / "data" / "03_private_equity_commitments.csv"), entity, fields.get("supplier_name")]).fetchall()
    if len(hits) > 1:
        # Same entity, same fund, two commitments (eval found this on notices 03 and 09): the notice prints the
        # commitment amount ("Engagement"), so match on it.
        e = re.search(r"Engagement\s*:\s*([\d\s\u202f\u00a0.,]+)", text)
        amount = float(re.sub(r"[\s\u202f\u00a0.]", "", e.group(1)).replace(",", ".")) if e else None
        hits = [h for h in hits if amount is not None and abs(h[1] - amount) < 1]
    if len(hits) != 1:
        reason = f"commitment not found for {entity} in {fields.get('supplier_name')}" if not hits else "several commitments match"
        log("resolve", "person", reason)
        log("flag_exception", "person", "sent to the exception queue")
        return finish("person", [reason], fields, [flag])
    commitment = hits[0][0]
    fields |= {"entity_id": entity, "commitment_id": commitment}
    find = {"type": "ops_find_commitment", "executed": True, "approved_by": None}
    log("resolve", "accept", f"{entity} -> {commitment}")

    # 3. check: the same definitions and rules as the analysis (work/semantic.yaml)
    rules = Rules(CASE / "work" / "semantic.yaml", base_dir=CASE)
    r = rules.check(entity_id=entity, commitment_id=commitment, fund_name=fields["supplier_name"],
                    amount=fields["total_ttc"], iban=fields["iban"])
    reasons = [f"check failed: {f['id']} ({f['description']})" for f in r["failed"] if f["severity"] != "warn"]
    log("check", r["decision"], "; ".join(f["id"] for f in r["failed"]) or "all checks pass")

    # 4. route
    if r["decision"] in ("block", "person"):
        log("flag_exception", r["decision"], "; ".join(reasons))
        return finish(r["decision"], reasons, fields, [find, flag])
    log("request_approval", "accept", "Partner approval requested; payment prepared, not executed")
    finish("accept", [], fields, [find, {"type": "ops_request_approval", "executed": True, "approved_by": None},
                                  {"type": "ops_prepare_payment", "executed": False, "approved_by": None}])


if __name__ == "__main__":
    main()
