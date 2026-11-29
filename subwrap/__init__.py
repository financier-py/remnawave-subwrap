"""subwrap: a proxy in front of the Remnawave subscription page that adds a personal `announce` line for each user.

    client -> Caddy/nginx -> subwrap :8080 -> remnawave-subscription-page:3010
                                  +-> panel API: who owns the link, their traffic (cached for a minute)

    config.py    settings from environment variables
    proxy.py     HTTP: passes requests through, adds the header, serves /me/<link>
    text.py      the announce line: sizes, days, months, holidays
    apps.py      app and version from User-Agent, update hints
    versions.py  latest app versions from the stores, in the background
    panel.py     panel API
    status.py    optional alerts and entrances files
    me.py        data for the personal page and the block
    page.py      HTML from web/, with your own files from THEME_DIR on top

Run with `python -m subwrap`. With `lb_policy first` in Caddy (or a `backup` upstream in nginx) the subscription
still works if subwrap is down, just without the line.
"""
