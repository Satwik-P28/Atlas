# Filing monitor

Finds new SEC filings for companies in your database, and names the saved memos they may affect.

```bash
export ATLAS_SEC_USER_AGENT='YourApp/1.0 you@example.com'
atlas monitor check                     # ask the SEC now
atlas monitor check --cik 320193 --priority medium
atlas monitor review                    # no network: filings later than a saved memo
```

`check` exits with 1 if any company could not be checked. Atlas has no scheduler. Use your system's own to run it regularly.

## Priority

| Priority | Rule |
| --- | --- |
| High | 8-K items 1.03 (bankruptcy), 4.01 (auditor change), 4.02 (earlier statements not reliable); amended annual or quarterly reports |
| Medium | 8-K items 2.02 (results), 2.06 (impairment); new annual or quarterly reports |
| Low | Everything else |

These are fixed rules, not a measure of importance to a share price. They have not been tested against labelled outcomes.

## Limits

- It covers SEC filers already in the database. It does not cover news, prices or economic releases.
- It reads the SEC's recent-filings list. `atlas sec sync` fetches the full history.
- It stores filing records only. Run `atlas sec sync` to update financial values.
- The SEC feed does not say which report an amendment corrects. Atlas matches company, form and period, and labels the link as inferred.
- Saved memos are never changed or re-run.
- Each changed SEC response is archived in the database, so the file grows with use.
