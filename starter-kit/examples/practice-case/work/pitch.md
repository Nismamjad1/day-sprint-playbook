# Pitch: capital call triage at Maison Aubrac (practice case)

Every number below is in claims.csv. Check with:
`python ../../.claude/skills/pitch-builder/scripts/check_claims.py work/pitch.md claims.csv`

## 1. The problem (30 s)

- 261 cases of capital calls this year. A case takes a median of 263 hours from notice to closure.
- The constraint: a case waits a median of 166 hours between the Excel entry and the manual cash check.
- 14% of cases loop back and redo a step.
- 13 late payments this year, about €755 of penalty interest, and a family that loses trust.

## 2. What the team says vs what the data shows (40 s)

- "Every wire above 50 000 goes through a Partner." 9 wires broke it, €845,900 signed by a senior analyst at quarter-end.
- "We always call the fund back for a new IBAN." 2 new IBANs were paid without a call-back, €102,800.
- "We never pay if the KYC is expired." 10 payments went out with an expired KYC, €599,800.
- "The Excel tracker is up to date." 39 paid calls are missing from it, €2.18M of unfunded commitment overstated.
- An expired KYC adds a median 237 hours to a case. A Partner sign-off adds 50 hours. Three bank portals add 30 hours.

## 3. Where the hours go, and why we did not pick the biggest task (20 s)

- 813 hours a year on the listed tasks. The biggest is the quarterly report consolidation at 304 hours.
- We picked capital calls anyway: that is where cases wait, where the money leaves, and where the rules break.

## 4. The agent (60 s demo)

- Reads each notice, finds the commitment, checks cash after earmarked loans, checks the IBAN, and prepares the payment.
- It never pays. A Partner approves every payment it prepares.
- This week: 16 documents in. Field accuracy 92%. 75% need no person.
- 1 document had a hidden instruction. It was stopped and sent to a person.
- 1 document was accepted with a wrong amount. The cash check still stopped it: 3 documents flagged for a liquidity shortfall.

## 5. Euros (30 s)

- Today a case costs €43.31 of analyst time. With the agent it costs €4.33 of review time. The model cost is €0 at local tiers.
- Net saving €8,936 a year (low €3,181, high €19,733). Payback 6.7 months.

## 6. Guardrails and Monday morning (20 s)

- Low risk actions run alone: find the commitment, flag an exception. Payments are prepare-only, with a Partner approval and a log line for every step.
- Monday: shadow mode, the agent runs next to the analyst and we compare every case. <!-- no-claim -->
- Then assisted (the analyst confirms each case), then automated for the low risk steps only. <!-- no-claim -->

## 7. Roadmap

- #2 Quarterly report pack: €7,835 a year base, payback 15.3 months.
- #3 KYC expiry monitoring: €447 a year base, but it also removes the 237 hours an expired KYC adds.
