# How to open your assistant to friends in a browser

This guide puts your box's guest assistant on a website of your own, so a friend needs only a browser and a Google account. What a friend sees and who decides access is explained in [Sharing](../sharing.md#in-a-browser). The box must be on and awake whenever a friend visits.

1. Buy a domain from any registrar (Ingram Domains has a public availability check). Find your home's public IP address on any "what is my IP" site, and create an `A` record for the name you will use, for example `ai.example.org`, pointing at that address. Create no `AAAA` record: this computer's IPv6 address is the one the whole home network uses, and an `AAAA` record would publish it to everyone who looks the name up. Without one, visitors reach the site over IPv4 only.
2. Check that your connection is not behind carrier-grade NAT. Open your router's status page and compare its WAN IP address with the one the "what is my IP" site shows. If they differ, your provider shares one address between several homes and this method cannot work. The fallback is Tailscale Funnel, which gives a public address but only under a `*.ts.net` name, not your own.
3. Reserve a fixed LAN address for this computer in your router, so the forward below keeps pointing at it.
4. In the router, forward TCP port 443 from the internet to port 18443 of that LAN address. Pronis listens on 18443 because a user service cannot bind 443 itself. If this computer runs a firewall that drops incoming connections by default (ufw is on by default on some Ubuntu installs), open that port once in a terminal: `sudo ufw limit proto tcp from 0.0.0.0/0 to any port 18443 comment pronis-web`. `limit` rather than `allow` also refuses an address that opens 6 connections within 30 seconds, before any encryption starts; a browser keeps one connection open, so a friend does not normally reach that. Setup reminds you of this line, since it cannot read the firewall's rules without root.
5. In the [Google Cloud console](https://console.cloud.google.com/), open the project your Google connection already uses (see [Connect your Google account](connect-google.md)). Under **Google Auth Platform**, then **Clients**, choose **Create client**, set **Application type** to **Web application**, and add the authorized redirect URI `https://ai.example.org/oauth2/callback`, with your own domain. Create it, press **Download JSON** in the dialog that follows, and save the file as `~/.config/pronis/web/google-client.json`; setup reads the client ID and the client secret from it, so nothing is copied by hand. If the dialog is gone, open the client and download its JSON from there. The existing Desktop client cannot be reused: it only accepts sign-ins that return to your own computer. The consent screen and the list of test users are shared by both clients.
6. In the cockpit, open the **Sharing** panel (bottom of the **Setup** page), find **open in a browser**, tick **let friends open my assistant in a browser**, fill in the domain (and, if you did not save the downloaded file, the client ID and the client secret), and press **Save**. The row then reads "Saved, not applied yet". A client ID typed in the panel takes precedence over the file's.
7. Press **Run setup** on the setup card. The first run builds Caddy from pinned sources, which downloads the Go toolchain (about 80 MB, kept in `~/.cache/pronis/web-build`) and takes a few minutes; later runs build nothing unless a pinned version changed. It then fetches the lists described below and starts the web door and Caddy, which asks Let's Encrypt for the certificate on its first start; port 443 must already be reachable from the internet. Allow a minute for that. If the build fails, setup ends with a line saying so, the site stays off and the next run tries again; the build's output is in `~/.cache/pronis/web-build/build.log`. When an update changes how the site's front (Caddy and the sign-in proxy) is set up, the next **Run setup** restarts both once, which ends chats open at that moment.
8. For each friend, add their Google address in two places. In the Google Cloud console, under **Google Auth Platform**, then **Audience**, add it under **Test users** (at most 100 people). In the **Sharing** panel, add the same address to the friends list with a daily limit, as for any friend.
9. Check from outside: on a phone with Wi-Fi off, open `https://ai.example.org`, sign in with a friend's Google account and send a message.

If you cannot use the panel, the settings are files you can write yourself, then run setup as in step 7. `~/.config/pronis/web.json` holds `{"on": true, "domain": "ai.example.org", "google_client_id": "….apps.googleusercontent.com"}`, and the client secret goes alone in `~/.config/pronis/web/google-client-secret`. With `google-client.json` in that folder, `web.json` needs only `on` and `domain`. Setup refuses a Desktop client file and says so, and it notes a redirect URI the file lacks, which you add in the console.

The optional keys of `web.json` limit who can even reach the sign-in page:

- `"countries": ["BE"]` lets only those countries (two-letter codes) get an answer. Leave the key out for no filter; an empty or malformed list stops setup with a message and changes nothing, so a typo never opens the door or locks you out.
- `"rate_per_minute"` (default 300) and `"rate_burst"` (default 60 in 10 seconds) set how many requests one address may make. Over either, the answer is `429`. A chat is one request, so these are generous for people and tight for scanners.

When your home IP address changes, update the `A` record by hand. Nothing does it for you yet.

## What a stranger gets

A scanner or a curious visitor is stopped in this order, and every step costs it a lookup and gives away nothing:

1. An address on a known-bad list (the Spamhaus DROP list, fetched once a day) or in a country outside `countries` gets the connection closed with no answer at all.
2. An address past the rate limit gets `429`. Past that, the sign-in proxy's own public pages (`/ping`, `/ready`, `/metrics`, `/robots.txt`, its static files and its `/oauth2/auth` and `/oauth2/userinfo` endpoints) get the connection closed too, so nothing there tells a scanner what runs; only `/oauth2/start`, `/oauth2/callback`, `/oauth2/sign_in` and `/oauth2/sign_out` reach it. Such a probe is not logged.
3. Everyone else reaches the Google sign-in, and oauth2-proxy admits only the Google addresses on the **Sharing** list (it rereads `~/.config/pronis/web/authenticated-emails` when that list changes, and the door checks the list again). Its own sign-in page is skipped, and its version and footer are hidden.

Caddy is the edge and trusts no proxy, so a visitor cannot choose the address the limits and lists see by sending `X-Forwarded-For`; it also removes any `X-Auth-Request-*`, `X-Forwarded-*` login and `Authorization` header a browser sends before the request reaches the sign-in proxy, which in turn accepts forwarded headers only from loopback. Caddy speaks HTTP/1.1 and HTTP/2 over TCP only (the firewall hint opens TCP 18443), drops a connection that is slow to send its headers (10 s) or idle (2 min), caps a request body at 64 MB, and answers a request whose Host differs from the name in the TLS handshake with an empty `421` that still carries `Server: Caddy`. The static site never serves a file whose name starts with a dot.

Caddy also adds a secret header, `X-Pronis-Door`, to every request it passes on, after removing any such header a visitor sent. The secret is made once by setup (`~/.config/pronis/web/door-secret`, owner-only, removed when the site is turned off) and reaches Caddy through its environment file, never a command line; oauth2-proxy forwards the header unchanged, so the engine can tell a request that came through Caddy and the sign-in from one sent straight to its port.

Caddy tells browsers to use HTTPS for the domain and every subdomain of it for a year (`Strict-Transport-Security` with `includeSubDomains`, and no `preload`, which cannot be taken back). `/oauth2/sign_out` is refused with `403` unless the browser says the request comes from the site itself (`Sec-Fetch-Site: same-origin`, or an `Origin` that is the site when the browser sends no `Sec-Fetch-Site`), so another website cannot sign a friend out; a browser too old to send either header cannot sign out.

A sign-in lasts 24 hours, not oauth2-proxy's default of seven days, and is not refreshed: Google gives a refresh token only at the first consent, so most sessions would have none, and the friends list is checked on every request in any case. A friend signs in again each day.

Caddy and oauth2-proxy are pinned in `machine/install/web.sh` and never update themselves. The `web-release-watch` job (Background panel, off by default) tells you in Activity when either has published a release at least a day old that is newer than the pin; you then read its notes and move the pin and its checksum. The four web units also carry the systemd limits that the user manager enforces here (no new privileges, no namespaces, no writable-executable memory, only the network families each needs); the file-system limits such as `ProtectSystem` are not set, because the user manager on this kind of Ubuntu accepts them without applying them.

The country check acts after the TLS handshake and not at the port, because Let's Encrypt checks the certificate from several countries and a filter before TLS would break renewal.

The lists refresh daily through `pronis-web-lists.timer` (listed in the Background panel as `web-lists`): the blocklist each day, the country file when DB-IP publishes a new month. A download that fails keeps the files already there, and a blocklist that comes back with fewer than 200 networks is refused as a broken answer. A change is applied with a reload of Caddy through its admin socket (an owner-only socket in the runtime folder, `$XDG_RUNTIME_DIR/pronis-web.sock`), which keeps chats open; the trade-off is that Caddy has an admin interface at all, reachable only by this user. `pronis-web-emails.path` rewrites the sign-in list when the Sharing list changes.

The country file is the DB-IP Lite country database by [DB-IP.com](https://db-ip.com), licensed under CC BY 4.0, and this credit is the licence's condition.

## The refused-request log (technical)

Caddy writes only refused requests to `~/.local/state/pronis/web/refused.log`, one JSON object per line, rolled at 10 MiB with five files kept for 30 days. A request that passes is never logged, so a friend who is let in leaves no trace here; a friend who trips the rate limit, or a visitor from the home network or behind the router's hairpin who the country filter refuses, is logged like anyone else, with address and path. oauth2-proxy logs sign-in attempts (to the journal of `pronis-web-auth.service`) and not requests.

- `ts`: Unix time with fractions. `status`: `429` for a rate refusal and `0` for a closed connection, since no answer was written.
- `request.remote_ip` (the socket's peer) and `request.client_ip` (always the same address: no proxy is trusted), `request.method`, `request.host`, `request.uri`: what was asked and by whom. The `code` and `state` of an `/oauth2/callback` query are removed from the line.
- `reason`: exactly one of `country`, `blocklist`, `rate`.
- Headers (cookies included), TLS details and response headers are removed from every line.

Caddy's own log (the journal of `pronis-web.service`) holds start, reload, certificate and list messages and warnings. The loggers that carry a visitor (`http.stdlib` with its TLS handshake errors, `http.log.error`, `http.log.access`, `http.handlers.reverse_proxy` and `tls.handshake`) are excluded at every level, debug included. What remains can name a visitor only through the refused log above; oauth2-proxy's journal holds sign-in attempts, which name the Google address.

The contract is written at the top of `machine/install/web/Caddyfile`; the Desktop senses "Web door" check (`docs/plans/2026-12-18-web-door.md`, 5e) reads it; the check is built on the senses repo branch `web-door` and its pull request is pending.

## If it does not work

- **The browser warns the certificate is not valid, or the page does not load.** Caddy could not get its certificate. Check that the `A` record shows your current public IP, that the router forwards 443 to port 18443 of this computer, that you are not behind carrier-grade NAT (step 2), and that your provider does not block port 443 at home. Then press **Run setup** again.
- **Google shows `redirect_uri_mismatch`.** The redirect URI of the Web application client is not exactly `https://ai.example.org/oauth2/callback` with your domain. Fix it in the console; it can take a few minutes to apply.
- **Google shows "Access blocked: app not verified" or "not a test user".** The friend's address is missing from **Test users** (step 8), or they signed in with a different Google account than the one you added.
- **The friend signs in and sees 403.** Google accepted them but the friends list in the **Sharing** panel does not hold that address. Add it, with a limit.
- **Your own address is refused.** That is on purpose: your full door would then be one Google password away from the internet. Use the cockpit.
