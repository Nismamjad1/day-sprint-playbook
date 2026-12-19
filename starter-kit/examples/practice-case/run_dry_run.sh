#!/usr/bin/env bash
# Dry run of BOTTLENECK_RUNBOOK.md on the practice case. Every step is the same command you run on the day.
# From this folder:   bash run_dry_run.sh          (set PY=/path/to/python if needed)
# Writes outputs/ and claims.csv. Local only: no model calls, nothing leaves the laptop.
set -euo pipefail
cd "$(dirname "$0")"
PY=${PY:-python}
SK=../../.claude/skills
step() { echo; echo "== $1"; }
if [ ! -f data/06_ops_event_log.csv ]; then
  step "0. Make the fictional data room (same seed, same files)"
  $PY generate.py
fi
rm -rf outputs claims.csv cache work/masked
mkdir -p outputs

step "1. Inventory, profile every table, and the context graph (09:00)"
$PY $SK/data-room-inventory/scripts/inventory.py data/ --out outputs/01-inventory.md --csv outputs/inventory.csv \
  --links outputs/inventory_links.csv --claims claims.csv
$PY $SK/data-profiler/scripts/profile.py data/ --out outputs/01-profile.md --json outputs/profile.json --claims claims.csv
$PY $SK/context-graph/scripts/graph.py build work/ontology.yaml --out outputs/context-graph --claims claims.csv

step "2. Mask personal data, then interviews to one table (09:10)"
$PY $SK/pii-guard/scripts/pii.py mask data/11_interviews --out work/masked --report outputs/pii_report.md --key work/.pii_key
$PY $SK/transcribe-interviews/scripts/transcribe.py work/masked/11_interviews --out outputs/transcripts
$PY $SK/interview-to-table/scripts/to_table.py outputs/transcripts --out outputs/01-interviews.csv

step "3. Process mining, one workflow at a time (09:20)"
$PY $SK/process-miner/scripts/mine.py data/06_ops_event_log.csv --where workflow_type=CAPITAL_CALL \
  --end-activity Clôture --out outputs/process-capital-call --claims claims.csv
$PY $SK/process-miner/scripts/mine.py data/06_ops_event_log.csv --where workflow_type=QUARTERLY_REPORT \
  --end-activity "Envoi client" --min-cases 10 --out outputs/process-quarterly-report

step "4. Hands-on minutes per case and role, from the log's start and end times (09:35)"
$PY - <<'EOF'
import duckdb
con = duckdb.connect()
con.execute("CREATE TABLE e AS SELECT * FROM read_csv('data/06_ops_event_log.csv')")
con.execute("""
COPY (
  SELECT workflow_type, actor_role, COUNT(DISTINCT case_id) AS cases,
         ROUND(quantile_cont(m, 0.1), 1) AS p10_min, ROUND(median(m), 1) AS median_min, ROUND(quantile_cont(m, 0.9), 1) AS p90_min
  FROM (SELECT workflow_type, actor_role, case_id,
               SUM(epoch(timestamp_end - timestamp_start)) / 60 AS m
        FROM e GROUP BY ALL)
  GROUP BY ALL ORDER BY workflow_type, actor_role
) TO 'outputs/touch_time.csv' (HEADER)""")
print(open("outputs/touch_time.csv").read())
EOF

step "5. Pareto, constraint and EBITDA tree (09:50)"
$PY $SK/value-stream-diagnostic/scripts/diagnose.py --tasks work/tasks.csv --roles work/roles.csv \
  --process outputs/process-capital-call --fec data/10_FEC_2026.txt --out outputs/value-stream --claims claims.csv

step "6. Stated rules vs the data, and which blockers add delay (10:05)"
$PY $SK/blocker-correlator/scripts/correlate.py --data data --rules work/rules.yaml \
  --cases outputs/process-capital-call/cases.csv --out outputs/blockers --claims claims.csv

step "7. Leakage and fraud leads on the wires (10:15)"
$PY $SK/anomaly-scan/scripts/scan.py data/07_wire_transfers.csv --date executed_at --party fund_name \
  --out outputs/anomalies --claims claims.csv

step "8. Late payments (DuckDB)"
$PY - <<'EOF'
import duckdb
con = duckdb.connect()
con.execute("CREATE TABLE w AS SELECT * FROM read_csv('data/07_wire_transfers.csv')")
con.execute("""
COPY (
  SELECT case_id, fund_name, amount_eur, due_date, CAST(executed_at AS DATE) AS paid_on,
         date_diff('day', due_date, CAST(executed_at AS DATE)) AS days_late,
         ROUND(amount_eur * date_diff('day', due_date, CAST(executed_at AS DATE)) * 0.10 / 365, 2) AS penalty_10pct_eur
  FROM w WHERE paid_late ORDER BY days_late DESC
) TO 'outputs/late_payments.csv' (HEADER)""")
n, pen = con.execute("SELECT COUNT(*), ROUND(SUM(penalty_10pct_eur)) FROM read_csv('outputs/late_payments.csv')").fetchone()
print(f"{n} late payments, about {pen:,.0f} EUR of penalty interest at 10% a year")
import csv
with open("claims.csv", "a", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows([
        ["late_payments", n, "rows", "Wires paid after the due date", "measured", "data/07_wire_transfers.csv",
         "SELECT COUNT(*) FROM w WHERE paid_late", "", "", "high"],
        ["late_penalty_eur", pen, "EUR", "Penalty interest on late wires at 10% a year", "estimated",
         "outputs/late_payments.csv", "SUM(amount_eur * days_late * 0.10 / 365)", "", "", "medium"]])
EOF

step "9. Read today's notices, local tiers only (10:20)"
$PY - <<'EOF'
import duckdb
con = duckdb.connect()
con.execute("""
COPY (SELECT DISTINCT fund_name AS name, gp_siret AS siret, gp_vat AS vat, whitelisted_iban AS iban
      FROM read_csv('data/03_private_equity_commitments.csv', types={'gp_siret': 'VARCHAR'}) ORDER BY 1)
TO 'work/funds.csv' (HEADER)""")
EOF
$PY $SK/doc-extractor/scripts/extract.py data/09_notices --out outputs/extraction --suppliers work/funds.csv \
  --max-tier 2 --cache cache/doc-extractor

step "10. Measure extraction against the hand labels (10:35)"
$PY $SK/ocr-eval/scripts/evaluate.py outputs/extraction/results.jsonl --labels work/labels.csv \
  --out outputs/ocr-eval --claims claims.csv || echo "ocr-eval exit code $? (2 = a planted instruction was accepted)"

step "11. Business checks on today's notices: unfunded, liquidity, KYC (DuckDB)"
$PY - <<'EOF'
import duckdb, json
con = duckdb.connect()
rows = [json.loads(l) for l in open("outputs/extraction/results.jsonl", encoding="utf-8")]
con.execute("CREATE TABLE ex (file VARCHAR, status VARCHAR, total_ttc DOUBLE)")
con.executemany("INSERT INTO ex VALUES (?, ?, ?)", [[r["file"].split("/")[-1], r["status"],
                (r.get("fields") or {}).get("total_ttc")] for r in rows])
con.execute("CREATE TABLE nc AS SELECT * FROM read_csv('work/notice_commitments.csv')")
con.execute("CREATE TABLE com AS SELECT * FROM read_csv('data/03_private_equity_commitments.csv')")
con.execute("CREATE TABLE cash AS SELECT * FROM read_csv('data/04_bank_cash_and_liabilities.csv')")
con.execute("CREATE TABLE kyc AS SELECT * FROM read_csv('data/05_compliance_kyc_mifid.csv')")
con.execute("""
COPY (
  WITH liq AS (
    SELECT entity_id, SUM(balance_eur) AS cash_balance_eur, SUM(earmarked_cash_eur) AS earmarked_eur,
           SUM(balance_eur) - SUM(earmarked_cash_eur) AS available_liquidity_eur
    FROM cash GROUP BY entity_id)
  -- amount_used: what the agent extracted if it accepted the notice, else what the person keys in (the label)
  SELECT file, extraction_status, entity_id, fund_name, extracted_amount_eur, amount_in_notice_eur, amount_used_eur,
         unfunded_in_tracker_eur, cash_balance_eur, earmarked_eur, available_liquidity_eur, kyc_status,
         CASE WHEN unfunded_in_tracker_eur <= 0 THEN 'fund already fully called'
              WHEN amount_used_eur > unfunded_in_tracker_eur THEN 'call above unfunded commitment'
              WHEN kyc_status = 'EXPIRED' THEN 'KYC expired'
              WHEN amount_used_eur > available_liquidity_eur THEN 'liquidity shortfall after earmarked cash'
              ELSE 'ok' END AS business_check
  FROM (
  SELECT nc.file, ex.status AS extraction_status, com.entity_id, com.fund_name, ex.total_ttc AS extracted_amount_eur,
         nc.call_amount_eur AS amount_in_notice_eur,
         CASE WHEN ex.status = 'accepted' THEN ex.total_ttc ELSE nc.call_amount_eur END AS amount_used_eur,
         com.unfunded_eur AS unfunded_in_tracker_eur, liq.cash_balance_eur, liq.earmarked_eur,
         liq.available_liquidity_eur, kyc.kyc_status
  FROM nc JOIN com USING (commitment_id) LEFT JOIN ex USING (file)
  LEFT JOIN liq ON liq.entity_id = com.entity_id LEFT JOIN kyc ON kyc.entity_id = com.entity_id)
  ORDER BY file
) TO 'outputs/notice_checks.csv' (HEADER)""")
print(con.execute("SELECT file, extraction_status, extracted_amount_eur, amount_in_notice_eur, available_liquidity_eur, business_check FROM read_csv('outputs/notice_checks.csv')").df().to_string(index=False))
import csv
rows = con.execute("SELECT business_check, COUNT(*), string_agg(file, ';') FROM read_csv('outputs/notice_checks.csv') "
                   "WHERE business_check <> 'ok' GROUP BY 1 ORDER BY 1").fetchall()
with open("claims.csv", "a", newline="", encoding="utf-8") as f:
    for check, n, files in rows:
        csv.writer(f).writerow(["notices_" + "_".join(check.split()[:2]).lower(), n, "documents",
                                f"Notices this week stopped by the business check: {check}", "measured",
                                "outputs/notice_checks.csv",
                                f"SELECT COUNT(*) FROM notice_checks WHERE business_check = '{check}'", "", files, "high"])
EOF

step "11b. Cost per case: the person today vs the agent (DuckDB)"
$PY - <<'EOF'
import csv, json, duckdb
con = duckdb.connect()
gross, load, hours = 48000, 1.45, 1607          # Analyste salary from CASE_MEMO.md, French loaded-cost rule
rate = gross * load / hours
minutes = con.execute("SELECT median_min FROM read_csv('outputs/touch_time.csv') "
                      "WHERE workflow_type = 'CAPITAL_CALL' AND actor_role = 'Analyste'").fetchone()[0]
docs = [json.loads(l) for l in open("outputs/extraction/results.jsonl", encoding="utf-8")]
model_usd = sum(float(d.get("cost_usd") or 0) for d in docs) / len(docs)
review_min = 6                                  # base case in work/candidates.yaml
human = round(minutes * rate / 60, 2)
agent = round(review_min * rate / 60 + model_usd, 2)
print(f"Today: {minutes:.0f} min x {rate:.2f} EUR/h = {human:.2f} EUR per case")
print(f"With the agent: {review_min} min review ({review_min * rate / 60:.2f} EUR) + model {model_usd:.4f} USD = {agent:.2f} EUR per case")
with open("claims.csv", "a", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows([
        ["analyst_hourly_eur", round(rate, 2), "EUR/hour", "Loaded analyst cost per hour", "estimated", "CASE_MEMO.md",
         "48000 * 1.45 / 1607", "", "", "medium"],
        ["human_cost_per_case_eur", human, "EUR", "Analyst cost per capital call today", "measured",
         "outputs/touch_time.csv", f"median touch minutes ({minutes}) * hourly / 60", "", "", "medium"],
        ["model_cost_per_case_usd", round(model_usd, 4), "USD", "Model cost per notice at local tiers", "measured",
         "outputs/extraction/results.jsonl", "SUM(cost_usd) / documents", "", "", "high"],
        ["agent_cost_per_case_eur", agent, "EUR", "Cost per case with the agent: review time plus model", "estimated",
         "work/candidates.yaml", f"{review_min} min * hourly / 60 + model cost", "", "", "medium"]])
EOF

step "11c. The same checks as the agent will run them: semantic-rules (definitions + checks in one YAML)"
$PY $SK/semantic-rules/scripts/semantic.py build work/semantic.yaml --out outputs/semantic
$PY - <<'EOF'
import duckdb, json
con = duckdb.connect()
rows = [json.loads(l) for l in open("outputs/extraction/results.jsonl", encoding="utf-8")]
con.execute("CREATE TABLE ex (file VARCHAR, status VARCHAR, amount DOUBLE, iban VARCHAR)")
con.executemany("INSERT INTO ex VALUES (?, ?, ?, ?)", [[r["file"].split("/")[-1], r["status"],
                (r.get("fields") or {}).get("total_ttc"), (r.get("fields") or {}).get("iban")] for r in rows])
# accepted notices use what the agent extracted; the others use what a person keys in (the hand label)
con.execute("""COPY (
  SELECT nc.file AS case_id, com.entity_id, nc.commitment_id, com.fund_name,
         CASE WHEN ex.status = 'accepted' THEN ex.amount ELSE nc.call_amount_eur END AS amount,
         CASE WHEN ex.status = 'accepted' THEN ex.iban ELSE lab.iban END AS iban
  FROM read_csv('work/notice_commitments.csv') nc
  JOIN read_csv('data/03_private_equity_commitments.csv', types={'gp_siret': 'VARCHAR'}) com USING (commitment_id)
  LEFT JOIN ex USING (file) LEFT JOIN read_csv('work/labels.csv', all_varchar=true) lab USING (file)
  ORDER BY 1) TO 'outputs/semantic/notice_cases.csv' (HEADER)""")
EOF
$PY $SK/semantic-rules/scripts/semantic.py batch work/semantic.yaml --cases outputs/semantic/notice_cases.csv \
  --out outputs/semantic/notice_decisions.csv

step "12. Rank the candidate agents (10:50)"
$PY $SK/use-case-ranker/scripts/rank.py work/candidates.yaml --out outputs/02-ranking.md \
  --chart outputs/02-ranking.png --claims claims.csv

step "13. Check the agent spec for the winner (11:15)"
$PY $SK/agent-spec/scripts/check_spec.py work/agent-spec.yaml --md outputs/02b-agent-spec.md --sql outputs/action_types.sql

step "13b. Evaluate the reference agent (agent/run.py) on the 16 hand-labelled notices (15:30)"
rm -f outputs/agent_log.jsonl
$PY $SK/eval-guardrails/scripts/eval.py --cases work/eval_cases.csv \
  --cmd "$PY agent/run.py --input {input} --log outputs/agent_log.jsonl" \
  --spec work/agent-spec.yaml --out outputs/03-eval --claims claims.csv || echo "eval exit code $? (2 = NOT SAFE TO DEMO)"

step "13c. Demo script and the log of the safety moment (16:30)"
$PY $SK/demo-kit/scripts/make_script.py --eval outputs/03-eval/results.csv --claims claims.csv \
  --out outputs/05-demo-script.md --log outputs/agent_log.jsonl
$PY $SK/demo-kit/scripts/log_view.py outputs/agent_log.jsonl --case notice_12 --no-color

step "14. Check every number in the pitch against claims.csv (17:15)"
$PY $SK/pitch-builder/scripts/check_claims.py work/pitch.md claims.csv || true
$PY $SK/pii-guard/scripts/pii.py check work/pitch.md outputs/05-demo-script.md outputs/blockers/conflict_cards.md || true

echo
echo "Done. Start with outputs/value-stream/summary.md and outputs/blockers/conflict_cards.md."
