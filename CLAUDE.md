# CLAUDE.md

Guidance for Claude when assisting with this project. Read this before suggesting changes.

## What this project is

A small Python script ([tax_calculator.py](tax_calculator.py)) that computes Polish PIT-38 crypto figures (art. 30b ust. 1a) from a Revolut transaction CSV. Output maps directly into Twój e-PIT for the user (and their spouse, who files separately).

The user (`bartek`) reuses this once a year around April. Keep changes minimal and the workflow obvious — this is not a product, it's a personal tax tool.

## Key invariants — do NOT break these

1. **Polish tax model is NOT FIFO / lot-matching.** PIT-38 sekcja "krypto" uses a flow model:
   - `Przychód` = sum of all sells (crypto → fiat) in the tax year, converted PLN per-row.
   - `Koszty bieżące` = sum of all buys + buy-side fees in the tax year, **regardless of whether the asset was sold**.
   - `Koszty z lat ubiegłych` = carry-forward from poz. 38 of the previously filed PIT-38.
   - `Dochód = max(0, Przychód − Koszty bieżące − Koszty z lat ubiegłych)`, taxed at 19%.
   - Unused costs roll forward indefinitely.

2. **Two Revolut export formats exist — only one is correct here.**
   - ✅ **Raw transaction history** — columns `Symbol, Type, Quantity, Price, Value, Fees, Date`. One row per Buy/Sell/Stake/etc. This is what the parser expects.
   - ❌ **Tax / PnL / matched-lots report** — columns `Date acquired, Date sold, Cost basis, Gross proceeds, Gross PnL, Fees, Net PnL, Currency`. FIFO-style, **omits any 2025 buys not matched to a 2025 sell**, so it understates `koszty bieżące` if the user still holds anything bought during the year. Do not parse this format.
   - If the user only has the matched-lots report, **ask them to re-export the raw history** before doing anything else.

3. **Carry-forward MUST come from the previously filed PIT-38, not recomputed.** Don't try to derive it by walking historical buy CSVs from prior years — NBP rates and missing data make this drift. Use whatever number is on poz. 38 of last year's filed return as a hard input. The script accepts it via `calculate_tax(..., previous_years_carry_forward=Decimal('X'))`.

4. **NBP rate = previous business day, art. 11a PIT.** [`get_nbp_rate`](tax_calculator.py#L92) handles holiday rollback automatically. Don't change this rule.

5. **Only `Buy` / `Sell` rows are taxable.** All other Revolut row types (`Send`, `Receive`, `Stake`, `Unstake`, `Staking reward`, `Przelew wychodzący/przychodzący`) are skipped by [`load_and_filter_transactions`](tax_calculator.py#L150) — this is correct under Polish practice and matches user's expectation. Don't add them.

6. **Sell-side fees are not deducted from przychód and are not a koszt.** The script intentionally ignores them. Don't "fix" this.

7. **Stablecoins (USDC/USDT) are walutą wirtualną** under Polish law. Treat them like any other crypto. No special case.

## PIT-38 form numbering — the gotcha

The form has been renumbered between versions. The script's result-dict keys (`income_b_34`, `costs_current_c_35`, …) reflect the **old PIT-38(15) layout**, but the current form (PIT-38(18) for 2025 income filed in 2026) puts crypto at **poz. 36–38+**:

| Script key | Current PIT-38(18) field |
|---|---|
| `income_b_34` | poz. 36 (Przychód) |
| `costs_current_c_35` | poz. 37 (Koszty bieżące) |
| `costs_previous_d_36` | poz. 38 (Koszty z lat ubiegłych — Twój e-PIT pre-fills this) |

When telling the user where to type values, **always use the form's current poz. numbers, not the script's internal key names**. If the user asks to rename the keys to match — that's fine, it's bookkeeping, but not strictly required for the math.

Always re-verify the current form version + field numbers via WebSearch on podatki.gov.pl in April of the filing year — this is the part most likely to drift between filings.

## Workflow when user comes back to file taxes

1. Confirm: which person, which tax year, which Revolut export format?
2. If they brought a matched-lots/PnL report → ask for the raw transaction history instead.
3. Get carry-forward from their previously filed PIT-38 (poz. 38). If first time, it's `Decimal('0')`.
4. Update three vars at the bottom of [tax_calculator.py](tax_calculator.py):
   - `csv_file`
   - `tax_year_to_calculate`
   - `carry_forward_from_previous_year`
5. Run `python3 tax_calculator.py`.
6. Verify form version + poz. numbers via WebSearch on podatki.gov.pl.
7. Give the user two values to type into Twój e-PIT (przychód + koszty bieżące) plus the expected dochód/podatek as cross-check.
8. Remind about combined PIT-38: Twój e-PIT will also auto-pull PIT-8C from Polish brokers (akcje/ETF-y, sekcja C). Crypto and stocks are taxed 19% **separately** within the same return — losses don't cross sources.
9. Remind about payment via mikrorachunek podatkowy by **30 April** of the following year.

## Multi-person filings

The user wants to reuse this for their spouse too. Spouses file PIT-38 **separately** (no joint filing for PIT-38). For now, just swap the three vars and rerun. If this becomes painful, refactor `__main__` into a small CLI (`--file --year --carry`), but don't do this preemptively — wait for the user to ask.

## What's intentionally NOT in scope

- DeFi, lending, airdrops, NFTs, derivatives, futures — not handled. If the user mentions any, flag it and recommend a tax advisor.
- Multiple exchange consolidation — the script reads one CSV at a time. If user has Binance/Kraken on top of Revolut, they need to either merge CSVs (matching column layout) or run the script per exchange and sum the PLN outputs manually.
- Currency conversion gain/loss separate from crypto — Polish PIT-38 doesn't separate these for crypto; the NBP D-1 conversion is the whole story.

## When in doubt

The user is comfortable in Polish and English, mixes both freely. Match the language they use in their last message. Tax terms in Polish (przychód, koszty, dochód, poz. 38, mikrorachunek) — don't translate these.
