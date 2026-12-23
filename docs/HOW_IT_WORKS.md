# How New RIA Radar works

Turns public SEC adviser data into a ranked list of newly registered small RIAs, each with a fit reason and a draft first email. It is a batch tool: run it, review the list, send by hand.

## Sources

| Source | Used for | How we get it |
|---|---|---|
| SEC adviser feed (`IA_FIRM_SEC_Feed_*.xml.gz`) | SEC-registered firms: registration date, staff, AUM, phone, city/state, websites and social profiles the firm filed (kept in `socials` as `Platform: url; ...`, shown behind a Socials button in the UI), services offered (Form ADV Item 5.G) | Daily file on the [IAPD compilation page](https://adviserinfo.sec.gov/compilation); file names come from the feed manifest |
| State adviser feed (`IA_FIRM_STATE_Feed_*.xml.gz`) | State-registered firms (usually under about $100M AUM), with an approval date per state | Same page |
| Representatives feed (`IA_INDVL_Feed_*.xml.zip`, ~1 GB unzipped) | Named people per firm (matched by CRD number), their designations and past firms with end dates | Same page |
| Firm websites | Custodian, who the firm serves, founder names (best effort) | Home and about pages, 5 s timeout, only for the top 60 firms |
| Claude API (optional) | Reads website text into fields; writes the draft emails | Needs `ANTHROPIC_API_KEY`. Without it, keyword matching and a fixed template are used |

The feeds have **no email field**. Email is a manual step (see Limits).

## Steps

Each step writes a CSV to `data/out/`, so you can stop or demo from any step.

1. **Ingest** (`fetch_new_rias.py`) -> `01_raw.csv`
   Keeps the three feeds in `data/raw` and downloads a feed again only when the manifest lists a newer file. If the manifest can't be reached, it warns and uses the newest local files. Keeps firms first registered within `--days` of the feed date: SEC firms with status approved, state firms by earliest state approval. If a CRD is in both files, the SEC row wins. Firms whose CRD number is far below the rest of the window are marked `maybe_not_new` (likely an older firm that changed regulator).
2. **Filter** -> `02_candidates.csv`
   Keeps 1-5 total employees and firms that offer financial planning or portfolio management for individuals. AUM is not filtered, since most new firms report none. Then adds people: for each candidate, the current employees from the representatives feed. The founder is the person who left a large broker-dealer (Wells Fargo, Merrill, Morgan Stanley, UBS, J.P. Morgan, Edward Jones and similar) within a year before the firm registered, otherwise the earliest-registered person. That sets the `breakaway` flag.
3. **Enrich** (`rank_and_draft.py`) -> `03_enriched.csv`
   Picks the top 60 by a quick pre-score (breakaway, has website, has named person, not `maybe_not_new`) and fetches their sites. Adds custodian, niche and tech. Adds a LinkedIn search link, never a scraped profile.
4. **Score** -> `04_scored.csv`
   Rubric out of 100, weights in `config.json`: firm age 25, team size 20, breakaway 20, AUM band 15, custodian 10, contactable (website + founder name) 10. Unknown AUM gets partial credit. If no firm has custodian data, that factor is dropped and the rest are rescaled to 100. The one-line reason is the top two scoring factors.
5. **Draft** -> `05_ranked_with_drafts.csv`, `report.html`
   For the top 25, writes a plain-text email under 90 words: one true observation, one line on Pravar (`pravar_one_liner`), a 20-minute call ask. The prompt tells the model to use only the supplied facts. A re-run keeps, by CRD, the email, email source and status typed in the UI, and any draft edited there.

## Using it

- CLI: `python fetch_new_rias.py --contact you@company.com --days 30`, then `python rank_and_draft.py`.
- UI: `python app.py`, open http://127.0.0.1:8765. Ranked list with drafts, run buttons with a live log (Fetch from the UI sends no contact email; the CLI's `--contact` is optional), and a settings page for the one-liner, weights and AUM band. The server listens on localhost only and has no login.
- `--only-unseen` skips firms an earlier run already listed.

## Limits and open items

- **Email is manual.** Copy the address the firm publishes on its own site into `email`, and the page link into `email_source`. Do not scrape or guess addresses.
- **Sending rules.** B2B email is covered by CAN-SPAM: truthful subject, ad disclosure, postal address, opt-out honored within 10 business days. Drafts do not include the footer.
- **Check every draft.** Verify each fact before sending. Without an API key, drafts only use registration date and prior firm.
- **IAPD terms.** No terms on commercial use were found on the download page. Confirm before the first send.
- **Placeholders to confirm:** target AUM band, preferred custodians, the Pravar one-liner (empty by default, so drafts carry a placeholder), and the 15-point age score for `maybe_not_new` firms.
- Breakaway detection relies on the representatives feed's past-firm names, so it misses firms not on the large broker-dealer list.
