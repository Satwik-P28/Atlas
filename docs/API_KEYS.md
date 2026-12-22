# Using your own API keys

**Atlas works without any key.** SEC filings, the bundled examples and all calculations need none. For live SEC requests, set `ATLAS_SEC_USER_AGENT` to your application name and email address.

Keys below are for optional sources. **No adapter uses them yet.** This release adds the safe place to keep them.

## Add a key

Either set the variable, or put the key in a private file:

```bash
mkdir -p ~/.config/atlas
touch ~/.config/atlas/credentials.json && chmod 600 ~/.config/atlas/credentials.json
```

Then edit the file:

```json
{"eia": "your-key", "bls": "your-key"}
```

Check it with `atlas keys`. The command never prints a key and contacts no provider. A variable takes priority over the file. `ATLAS_CREDENTIALS_FILE` changes the file's location.

Atlas refuses a file that other users can read, that is a link, or that sits inside a Git repository. On Windows the permission check does not run, so keep the file in your user profile.

## Providers

Checked on 2026-12-21.

| Provider | Variable | Without a key | Read this first |
| --- | --- | --- | --- |
| [BLS](https://www.bls.gov/developers/api_faqs.htm) | `ATLAS_BLS_API_KEY` | 25 queries a day | 500 a day with a key |
| [Census](https://www.census.gov/data/developers/guidance/api-user-guide.Query_Limits.html) | `ATLAS_CENSUS_API_KEY` | Not available | Key required for every query since 2026. The key travels in the URL. |
| [EIA](https://www.eia.gov/opendata/documentation.php) | `ATLAS_EIA_API_KEY` | Not available | The key travels in the URL. 5,000 rows a response. |
| [BEA](https://ua-libraries-research-data-services.github.io/UALIB_ScholarlyAPI_Cookbook/overview/bea.html) (library guide) | `ATLAS_BEA_API_KEY` | Not available | The key travels in the URL. 100 requests a minute. |
| [Tiingo](https://api.tiingo.com/documentation) | `ATLAS_TIINGO_API_KEY` | Not available | Personal and internal use. 1,000 requests a day. |
| [Finnhub](https://finnhub.io/pricing) | `ATLAS_FINNHUB_API_KEY` | Not available | Personal use. 60 calls a minute. |
| [Twelve Data](https://twelvedata.com/pricing-business) | `ATLAS_TWELVEDATA_API_KEY` | Not available | Free plan is not licensed for commercial use. [Its terms](https://twelvedata.com/terms) require deleting data when the plan ends. 8 credits a minute, 800 a day. |
| [FRED](https://fred.stlouisfed.org/legal/terms/) | `ATLAS_FRED_API_KEY` | Not used | **Its terms prohibit storing, caching or archiving content.** Atlas stores what it cites, so do not register for Atlas. |

## Rules for adapter authors

- Call `credentials.require(provider)` and use `.reveal()` only while building the request.
- Prefer a header to a URL. Confirm the header name in the provider's documentation. The Finnhub, Tiingo and Twelve Data names in the code have not been checked against a live response.
- Pass every URL through `redact_url` before logging or storing it. `HttpTransport` already does this for errors and results.
- Do not follow a redirect with a key attached. The current transport checks the destination only after following it, so fix that before sending a key in a header.
- Never put a key in a fixture, test, database, export, memo or MCP response.
