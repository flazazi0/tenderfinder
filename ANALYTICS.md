# Tender Finder Analytics

Open [the owner dashboard](https://tenderfinder.streamlit.app/?analytics=1) and paste the private access key into **Access key**. Never put the key in a URL, GitHub issue, repository or screenshot. Refresh to load new activity. Sign out when finished. An idle dashboard locks after 30 minutes, checked on interaction and once a minute while connected.

## What the numbers mean

Only sessions that press **Allow** appear. Nothing is backfilled. A reload starts a new choice. The public app works without analytics, including when the analytics database is unavailable. **Privacy** lets a visitor opt in later or stop and delete their current visit.

| Label | Link |
| --- | --- |
| CV | https://tenderfinder.streamlit.app/?ref=cv |
| LinkedIn | https://tenderfinder.streamlit.app/?ref=linkedin |
| GCF | https://tenderfinder.streamlit.app/?ref=gcf |
| Revera | https://tenderfinder.streamlit.app/?ref=revera |

These are campaign labels. Anyone can change or forward a link. Unrecognised labels become “Other”. Missing labels appear as “Untagged”. Avoid personal identifiers in URLs.

A visit begins at opt-in. The dashboard groups visits by UK start date. It counts a tender once per visit when someone expands its details or clicks its official link. The Tenders tab also shows repeated actions. Download and link clicks measure intent. Time spans run from consent to the last interaction, may include idle time and exclude visits with no further action from the median.

The server masks IPv4 to /24 and IPv6 to /48 before looking up the prefix offline. IP geolocation by [DB-IP](https://db-ip.com/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), with coordinates rounded to one decimal place. The bundled City and ASN databases are a snapshot. Review detector-sdk data updates periodically. A host proxy, VPN, mobile gateway or shared office connection can obscure the location. Unknown values are normal. A network name cannot establish identity or employer.

Analytics store a random visit ID, events, timestamps, public tender titles and links, coarse location, network, OS and browser family. Raw IP addresses, full user agents, filter values and search text are excluded. The host and linked services can maintain separate operational logs. The map loads background tiles from CARTO in the owner's browser. Keep exports private and retain the DB-IP attribution with any location data.

## Storage

The default is a private SQLite database at `~/.tenderfinder/analytics.sqlite3` outside this repository. It works without credentials. **Streamlit Community Cloud can discard local files during restarts or redeployments.** Each app instance has its own local history. The dashboard warns when using this mode. On a read, write or deletion the app removes visits started 30 or more days ago, including all their actions. When idle, cleanup waits for the next access.

### Persistent storage with Supabase or PostgreSQL

Use a separate database or a dedicated role in a private schema. Keep the schema outside the Supabase Data API's exposed schemas. To set up as a database administrator, run this in the SQL editor, replacing the comment with the contents of [analytics.sql](analytics.sql).

```sql
BEGIN;
CREATE SCHEMA tf_analytics;
REVOKE ALL ON SCHEMA tf_analytics FROM PUBLIC;
SET LOCAL search_path TO tf_analytics;
-- Paste analytics.sql here before running the transaction.
CREATE ROLE tf_app LOGIN;
GRANT USAGE ON SCHEMA tf_analytics TO tf_app;
GRANT SELECT, INSERT, DELETE ON visits TO tf_app;
GRANT SELECT, INSERT ON actions TO tf_app;
COMMIT;
```

Set a strong unique password for tf_app privately with psql's `\password tf_app`. Use the **Session pooler** address from Supabase Connect with the dedicated role. The pooler's username includes the project reference. URL-encode special characters in credentials.

In Streamlit Community Cloud, open **Tender Finder → Settings → Secrets**. Add the following top-level setting above any TOML sections with the placeholders replaced. Never commit the real URL.

```toml
TF_ANALYTICS_DATABASE_URL = "postgresql://tf_app.PROJECT_REF:ENCODED_PASSWORD@POOLER_HOST:5432/postgres"
```

The client verifies the server certificate against system roots. A configured connection failure stops writes instead of silently splitting history between stores. Enabling PostgreSQL starts a new history. It does not copy old SQLite rows. Test with a consenting visit, confirm it appears and then delete the test visit. The temporary storage notice should disappear.

## Owner key rotation and forks

The public verifier in tf_admin.py checks a high-entropy, 256-bit random key. Anyone with the key can read the dashboard. **For a fork, set a new verifier before collecting any visits.** Run this locally and save the first line in a password manager.

```sh
python -c "import hashlib, secrets; k=secrets.token_urlsafe(32); print(k); print(hashlib.sha256(k.encode()).hexdigest())"
```

Set **only the second line** as the top-level Streamlit secret `TF_OWNER_SHA256` in quotes. It overrides the repository verifier. To disable owner access, set it to an empty string. Removing the setting restores the original verifier. If that key has been exposed, replace the verifier in the code too. Never use a human-chosen password with this mechanism.

## Development

Use Python 3.12, install requirements.txt and pytest, and run `python -m pytest -q`. The tests use temporary stores and synthetic visits. Start with `streamlit run app.py`. To use local secrets, set the same top-level keys in the ignored .streamlit/secrets.toml file. The tender refresh workflow only stages data/ and does not handle analytics.
