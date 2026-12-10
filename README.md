# Shortlink Lab

A local URL shortener with custom aliases and a lightweight traffic dashboard. Each short link shows its all-time visit count and a 30-day chart with a per-day data table.

## Run locally

Requires Python 3.11 or newer. No third-party packages or accounts are required.

```sh
python app.py
```

Open [localhost on port 8000](http://127.0.0.1:8000). Enter an HTTP or HTTPS destination and optionally an alias. Open the short link, then refresh its analytics to see the visit. Links created on localhost are reachable only from that computer.

Use `python app.py --port 8080 --db my-links.sqlite3` to change the port and database file.

## API

| Method and path | Behavior |
| --- | --- |
| `POST /api/links` | Create a link from JSON with `url` and optional `alias`. Returns 201 or 409 for a duplicate alias. |
| `GET /api/links` | List links and all-time counts. |
| `GET /r/{alias}` | Record a visit and return a 302 redirect. |
| `HEAD /r/{alias}` | Return the redirect without recording a visit. |
| `GET /api/stats/{alias}` | Return the all-time count and 30 UTC days, including days with zero visits. |

SQLite stores link destinations, creation timestamps, and aggregate counts. Counters use atomic increments keyed by alias and UTC date. Counts include bots and repeated visits. Shortlink Lab keeps no visitor IPs, cookies, referrers, or user-agent strings in its database or access log.

This is a loopback-only demo. The dashboard and creation endpoints have no account access controls.

## Tests

```sh
python -m unittest discover -s tests -v
```

The tests use temporary SQLite databases and exercise the HTTP server over loopback.
