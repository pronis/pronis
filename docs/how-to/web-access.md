# How to open your assistant to friends in a browser

This guide puts your box's guest assistant on a website of your own, so a friend needs only a browser and a Google account. What a friend sees and who decides access is explained in [Sharing](../sharing.md#in-a-browser). The box must be on and awake whenever a friend visits.

1. Buy a domain from any registrar (Ingram Domains has a public availability check). Find your home's public IP address on any "what is my IP" site, and create an `A` record for the name you will use, for example `ai.example.org`, pointing at that address.
2. Check that your connection is not behind carrier-grade NAT. Open your router's status page and compare its WAN IP address with the one the "what is my IP" site shows. If they differ, your provider shares one address between several homes and this method cannot work. The fallback is Tailscale Funnel, which gives a public address but only under a `*.ts.net` name, not your own.
3. Reserve a fixed LAN address for this computer in your router, so the forward below keeps pointing at it.
4. In the router, forward TCP port 443 from the internet to port 18443 of that LAN address. Pronis listens on 18443 because a user service cannot bind 443 itself.
5. In the [Google Cloud console](https://console.cloud.google.com/), open the project your Google connection already uses (see [Connect your Google account](connect-google.md)). Under **Google Auth Platform**, then **Clients**, choose **Create client**, set **Application type** to **Web application**, and add the authorized redirect URI `https://ai.example.org/oauth2/callback`, with your own domain. Create it, press **Download JSON** in the dialog that follows, and save the file as `~/.config/pronis/web/google-client.json`; setup reads the client ID and the client secret from it, so nothing is copied by hand. If the dialog is gone, open the client and download its JSON from there. The existing Desktop client cannot be reused: it only accepts sign-ins that return to your own computer. The consent screen and the list of test users are shared by both clients.
6. In the cockpit, open the **Sharing** panel (bottom of the **Setup** page), find **open in a browser**, tick **let friends open my assistant in a browser**, fill in the domain (and, if you did not save the downloaded file, the client ID and the client secret), and press **Save**. The row then reads "Saved, not applied yet". A client ID typed in the panel takes precedence over the file's.
7. Press **Run setup** on the setup card. It starts the web door and Caddy, which asks Let's Encrypt for the certificate on its first start; port 443 must already be reachable from the internet. Allow a minute for it.
8. For each friend, add their Google address in two places. In the Google Cloud console, under **Google Auth Platform**, then **Audience**, add it under **Test users** (at most 100 people). In the **Sharing** panel, add the same address to the friends list with a daily limit, as for any friend.
9. Check from outside: on a phone with Wi-Fi off, open `https://ai.example.org`, sign in with a friend's Google account and send a message.

If you cannot use the panel, the settings are two files you can write yourself, then run setup as in step 7. `~/.config/pronis/web.json` holds `{"on": true, "domain": "ai.example.org", "google_client_id": "….apps.googleusercontent.com"}`, and the client secret goes alone in `~/.config/pronis/web/google-client-secret`. With `google-client.json` in that folder, `web.json` needs only `on` and `domain`. Setup refuses a Desktop client file and says so, and it notes a redirect URI the file lacks, which you add in the console.

When your home IP address changes, update the `A` record by hand. Nothing does it for you yet.

## If it does not work

- **The browser warns the certificate is not valid, or the page does not load.** Caddy could not get its certificate. Check that the `A` record shows your current public IP, that the router forwards 443 to port 18443 of this computer, that you are not behind carrier-grade NAT (step 2), and that your provider does not block port 443 at home. Then press **Run setup** again.
- **Google shows `redirect_uri_mismatch`.** The redirect URI of the Web application client is not exactly `https://ai.example.org/oauth2/callback` with your domain. Fix it in the console; it can take a few minutes to apply.
- **Google shows "Access blocked: app not verified" or "not a test user".** The friend's address is missing from **Test users** (step 8), or they signed in with a different Google account than the one you added.
- **The friend signs in and sees 403.** Google accepted them but the friends list in the **Sharing** panel does not hold that address. Add it, with a limit.
- **Your own address is refused.** That is on purpose: your full door would then be one Google password away from the internet. Use the cockpit.
