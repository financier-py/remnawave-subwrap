# remnawave-subwrap
[🇬🇧 English](/README.md) [🇷🇺 Russian](README.RU.md)

---
A personalized announcement in the VPN app for each [Remnawave](https://github.com/remnawave) user: traffic, tips, and milestones. Plus a personal statistics page.

The Remnawave panel can display an announcement in the app _(a line below the subscription name)_, but it is the same for everyone. remnawave-subwrap makes it personal for each user, for example:

```
34 GB in November · 1.2 TB over 214 days
⬆️ Update Happ
🎉 1 TB all-time today
```

<p align="center"><img src="docs/happ.png" alt="Announcement in Happ" width="560"></p>

Happ, INCY, and Mihomo-based clients such as FlClashX and Koala Clash display the announcement.

Tested with Remnawave 2.8.1 and subscription-page 7.1.8. The panel API changes between versions, so check the requests in the table below if you use a different version.

## How it works

When a subscription is updated, the app requests it from `remnawave-subscription-page`. remnawave-subwrap sits in front of it: it forwards the request, uses the subscription link to identify its owner through the panel, and adds an `announce` header to the response.

Opening the subscription link in a browser shows a small traffic block and a "My statistics" button. The button leads to the personal page at `/me/<link>`, with traffic by day and month and a list of devices. Here, `<link>` is the final part of the subscription URL: for `https://sub.example.com/AbCd123`, the page is `/me/AbCd123`.

<p align="center"><img src="docs/pages.png" alt="Subscription page block and personal page" width="600"></p>

If remnawave-subwrap goes down, subscriptions continue to work without the announcement _(see installation step 4 for the setup)_.

## What appears in the announcement

There can be several lines, in this order:
- a warning, if enabled _(see "Custom warnings")_
- traffic for the calendar month and all time since the first connection; on the first day of the month, the previous month's total is shown
- a tip to update the app if it is outdated on that device, or to refresh the subscription
- a milestone: the anniversary of the first connection, every hundredth day, or each new terabyte
- a holiday from the Russian calendar

If a custom announcement is set in the panel, remnawave-subwrap leaves it untouched.

## Installation

### 1. Download

```bash
git clone https://github.com/financier-py/remnawave-subwrap /opt/subwrap
```

### 2. Grant access to the panel

Create an API token in the panel with read access to Users, Hwid User Devices, Bandwidth Stats, Nodes, and Subscription Settings, and save it to `/opt/subwrap/token`.

The container runs as `nobody` _(uid 65534)_, so the token must be readable by that user:

```bash
chown root:65534 /opt/subwrap/token && chmod 640 /opt/subwrap/token
```

### 3. Start

```bash
cd /opt/subwrap && docker compose up -d
```

The container connects to `remnawave-network`, the network used by the panel. If yours has a different name, change it in `compose.yml`.

### 4. Route subscription requests through remnawave-subwrap

Configure your reverse proxy to send subscription requests to remnawave-subwrap first and fall back to the subscription page if it does not respond. Examples are available for two proxies:
- Caddy: [examples/Caddyfile](examples/Caddyfile), using `lb_policy first`
- nginx: [examples/nginx.conf](examples/nginx.conf), with the subscription page configured as a `backup` in the `upstream`

To update later:

```bash
cd /opt/subwrap && git pull && docker compose up -d --force-recreate
```

## What remnawave-subwrap requests from the panel

All requests are read-only:

| Request | Purpose | Frequency |
|---|---|---|
| `GET /api/users/by-short-uuid/{link}` | Identify the subscription owner | Once per minute per link |
| `GET /api/bandwidth-stats/users/{uuid}` | Traffic by day and node | Once per minute per link |
| `GET /api/nodes` | Node traffic multipliers | Every 10 minutes |
| `GET /api/subscription-settings` | Subscription name and global device limit | Every 10 minutes |
| `GET /api/hwid/devices/{uuid}` | Devices for the personal page and block | Once per minute per link |

## Configuration

Everything is configured through variables in `compose.yml`:

| Variable | Default | Description |
|---|---|---|
| `PANEL` | `remnawave:3000` | Panel API address |
| `UPSTREAM` | `remnawave-subscription-page:3010` | Subscription page address |
| `TZ_OFFSET`, `TZ_LABEL` | `3`, `МСК` | Time zone for days, months, and holidays |
| `HOLIDAYS` | `ru` | `off` disables holidays |
| `INCY_TIP` | `0` | `1` suggests that INCY users switch to Happ |
| `VERSION_GRACE_DAYS` | `3` | Days after a release before suggesting an update _(app stores do not roll out updates immediately)_ |
| `OLD_DAYS` | `14` | Days without updates before a device is considered abandoned |
| `THEME_DIR` | `/run/subwrap/theme` | Directory containing custom theme files _(see "Custom theme")_ |

The service name on the personal page comes from the subscription name in the panel, and the device limit comes from the user's settings or the global HWID settings.

## Update tips

remnawave-subwrap reads the app version from the request's User-Agent, so the tip is shown only on the device where the app is outdated. It looks up the latest version wherever the app is published:

| App | Source |
|---|---|
| Happ on iPhone | App Store |
| Happ on Android | `Happ-proxy/happ-android` releases on GitHub |
| Happ on desktop | `Happ-proxy/happ-desktop` releases |
| INCY on iPhone | App Store |
| INCY on Android and desktop | `RELEASE.json` in `INCY-DEV/incy-platforms` |
| Koala Clash | `coolcoala/koala-clash` releases |
| FlClashX | `pluralplay/FlClashX` releases |

To add an app, add a User-Agent pattern to `subwrap/apps.py` and a source to `subwrap/versions.py`.

## Custom warnings

remnawave-subwrap can display two more kinds of information. Place the files in a directory and mount it at `/run/subwrap/status` _(the line for this is already in `compose.yml`)_.

`status.json` contains warnings for the announcement and a list of users who need to refresh their subscription. The file is ignored if it is more than 20 minutes old.

```json
{"updated": "2026-11-23T18:00:00+00:00",
 "alerts": ["⚠️ The server in Sweden is currently down"],
 "refresh_subscription": ["alice"]}
```

`people.json` adds a block to the personal page showing how servers or endpoints performed over the past week: one row per server, one cell per day _(`o` = working, `m` = intermittent, `b` = down, `-` = no data)_.

```json
{"days": ["17", "18", "19", "20", "21", "22", "23"],
 "people": {"alice": {"Moscow, Hysteria": "ooooomo", "Moscow, XHTTP": "oooo-oo"}},
 "title": "VPN performance this week",
 "note": "The app automatically selects a working endpoint."}
```

Any scheduled script can write these files. I generate both from my server monitoring. $:)$

## Custom theme

The personal page and block files are in `subwrap/web`: `me.html`, `me.css`, `me.js`, `block.css`, `block.js`, as well as `logo.svg` and `favicon.svg`.

To replace any of them without changing the code, put a file with the same name in your own directory and mount it at `/run/subwrap/theme` _(the line for this is in `compose.yml`)_. For example, a single `logo.svg` is enough for a custom logo; the page colors are collected at the beginning of `me.css`. Files are read once at startup, so restart the container after making changes.

You can open `me.html` in a browser. It includes sample data, so you can immediately see what the page will look like _(except for the logo, which is served by remnawave-subwrap itself)_.

## Details

- Each node's traffic is multiplied by its traffic multiplier, as in the panel itself.
- A script inserts the block between the first and second cards on the subscription page and hides the page's animated background.
- The latest app versions are checked in the background.

## Code

No libraries are required. $:)$ Everything is in the `subwrap` directory:
- `proxy.py`: the proxy itself; forwards requests, adds the header, and serves the personal page
- `text.py`: announcement text, including sizes, days, months, and holidays
- `apps.py` and `versions.py`: app and version detection from User-Agent, and latest versions from stores
- `panel.py`: panel requests; `cache.py`: one-minute cache
- `me.py` and `page.py`: data and HTML for the personal page and block
- `status.py`: custom warnings
- `config.py`: all settings

Run with `python -m subwrap`. Checks:

```bash
python -m tests.test_subwrap
python -m tests.test_http
```

## License

[MIT](LICENSE)
