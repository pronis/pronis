# Sourced by install.sh: the guest assistant in a browser (D.209, docs/how-to/web-access.md).
# Off unless ~/.config/pronis/web.json says {"on": true, "domain": ..., "google_client_id": ...}
# and the Google client's secret is in ~/.config/pronis/web/google-client-secret, or the JSON Google
# lets you download for a Web application client is at ~/.config/pronis/web/google-client.json
# (its id fills a blank google_client_id, its secret is copied to that file). On: Caddy and
# oauth2-proxy at pinned, checksummed releases, a cookie secret made once, the site built as the
# phone app's view for that domain, web.env for context and both web units, which are enabled.
# Turned off: the units stop and web.env goes, so context closes its web port on restart.
# Needs install.sh's run/note, DRY, ROOT, CFG, SHARE and INCOMPLETE.
CADDY_VERSION="2.11.9"
CADDY_SHA256="5b8cb7faf8726a2028ad96a66e54e6e81e8f361bc6175e5d22bbd997cc5177fb"
OAUTH2_PROXY_VERSION="7.15.6"
OAUTH2_PROXY_SHA256="91b3e86d9c2de679a516e6696704e3fd1acf67e8b8f7be77b618f086f72fb1f0"
# context's web listener (PRONIS_WEB_PORT); oauth2-proxy, Caddy's file server and its public port are in the units and Caddyfile.
WEB_DOOR_PORT=18717

web_resolve() {
  WEB_JSON="$CFG/web.json"
  WEB_DIR="$CFG/web"
  WEB_ENV="$CFG/web.env"
  WEB_HOME="$SHARE/web"
  # One line: on, domain, client id; a missing or broken file reads as off.
  set -- $(python3 -c 'import json, re, sys
try: c = json.load(open(sys.argv[1]))
except (OSError, ValueError): c = {}
if not isinstance(c, dict): c = {}
ok = lambda v, p: v if isinstance(v, str) and re.fullmatch(p, v) else ""
print("on" if c.get("on") is True else "off",
      ok(c.get("domain"), r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+") or "-",
      ok(c.get("google_client_id"), r"[A-Za-z0-9._-]+\.apps\.googleusercontent\.com") or "-")' "$WEB_JSON")
  WEB="$1"; WEB_DOMAIN="${2#-}"; WEB_CLIENT_ID="${3#-}"
}

# $1 name, $2 url, $3 sha256, $4 member of the tarball; installs $WEB_HOME/bin/$1 once per version.
web_fetch() {
  _stamp="$WEB_HOME/bin/.$1-version"
  [ -x "$WEB_HOME/bin/$1" ] && [ "$(cat "$_stamp" 2>/dev/null)" = "$2" ] && return 0
  if [ "$DRY" = 1 ]; then echo "   would: download $2, check sha256 $3, install $WEB_HOME/bin/$1"; return 0; fi
  _tmp="$(mktemp -d)"
  if ! curl -fsSL --max-time 300 -o "$_tmp/a.tgz" "$2"; then
    rm -rf "$_tmp"; note "WARNING: could not download $1 ($2)"; return 1
  fi
  _got="$(sha256sum "$_tmp/a.tgz" | cut -d' ' -f1)"
  if [ "$_got" != "$3" ]; then
    rm -rf "$_tmp"; note "WARNING: sha256 of $1 is $_got, pinned $3 — nothing installed"; return 1
  fi
  run "mkdir -p $WEB_HOME/bin && tar -xzf $_tmp/a.tgz -C $_tmp $4 && install -m 755 $_tmp/$4 $WEB_HOME/bin/$1 && printf '%s\\n' '$2' > $_stamp"
  rm -rf "$_tmp"
}

# Reads $WEB_DIR/google-client.json (Google's "Download JSON"): fills WEB_CLIENT_ID when web.json has
# none and copies the secret to google-client-secret. The secret stays inside python: never printed,
# never an argument or env var. Sets WEB_FILE_PROBLEM when the file cannot be used.
web_client_file() {
  WEB_FILE_PROBLEM=""
  [ -e "$WEB_DIR/google-client.json" ] || return 0
  _out="$(python3 -c 'import json, os, re, sys
d, dom, dry = sys.argv[1], sys.argv[2], sys.argv[3] == "1"
f = d + "/google-client.json"
try: c = json.load(open(f))
except (OSError, ValueError): c = None
if not isinstance(c, dict) or not (isinstance(c.get("web"), dict) or isinstance(c.get("installed"), dict)):
    print("problem " + f + " is not the JSON Google lets you download for an OAuth client")
    sys.exit()
if "web" not in c:
    print("problem " + f + " is a Desktop client, which cannot be used; create a Web application client and download that")
    sys.exit()
w = c["web"]
cid, sec = w.get("client_id"), w.get("client_secret")
if not (isinstance(cid, str) and re.fullmatch(r"[A-Za-z0-9._-]+\.apps\.googleusercontent\.com", cid)) or not (isinstance(sec, str) and sec.strip()):
    print("problem " + f + " has no usable client_id and client_secret")
    sys.exit()
print("id " + cid)
uri = "https://" + dom + "/oauth2/callback"
if dom and uri not in (w.get("redirect_uris") or []):
    print("note add the authorized redirect URI " + uri + " to the client in the Google Cloud console")
sf = d + "/google-client-secret"
try: same = open(sf).read() == sec
except OSError: same = False
if not same and not dry:
    os.umask(0o077)
    open(sf + ".new", "w").write(sec)
    os.chmod(sf + ".new", 0o600)
    os.replace(sf + ".new", sf)' "$WEB_DIR" "$WEB_DOMAIN" "$DRY")" || { WEB_FILE_PROBLEM="$WEB_DIR/google-client.json could not be read"; return 0; }
  WEB_FILE_PROBLEM="$(printf '%s\n' "$_out" | sed -n 's/^problem //p')"
  _fid="$(printf '%s\n' "$_out" | sed -n 's/^id //p')"
  [ -n "$WEB_CLIENT_ID" ] || WEB_CLIENT_ID="$_fid"
  printf '%s\n' "$_out" | sed -n 's/^note //p' | while IFS= read -r _l; do note "$_l"; done
}

web_install() {
  echo
  note "web — the guest assistant in a browser: $WEB${WEB_DOMAIN:+ at https://$WEB_DOMAIN}"
  if [ "$WEB" != on ]; then
    # Only a box that had it on has anything to stop.
    [ -e "$WEB_ENV" ] || return 0
    run "systemctl --user disable --now pronis-web.service pronis-web-auth.service || true"
    run "rm -f $WEB_ENV"
    run "systemctl --user try-restart pronis-context.service"
    return 0
  fi
  web_client_file
  if [ -n "$WEB_FILE_PROBLEM" ]; then
    note "WARNING: $WEB_FILE_PROBLEM; the browser site stays off (docs/how-to/web-access.md)"
    INCOMPLETE="$INCOMPLETE
   the browser site cannot use its Google client file: $WEB_FILE_PROBLEM"
    return 0
  fi
  _missing=""
  [ -n "$WEB_DOMAIN" ] || _missing="$_missing a domain,"
  [ -n "$WEB_CLIENT_ID" ] || _missing="$_missing a Google client id,"
  [ -s "$WEB_DIR/google-client-secret" ] || _missing="$_missing the Google client secret in $WEB_DIR/google-client-secret,"
  if [ -n "$_missing" ]; then
    note "WARNING: the browser site needs${_missing%,}; it stays off (docs/how-to/web-access.md)"
    INCOMPLETE="$INCOMPLETE
   the browser site is switched on but lacks${_missing%,}"
    return 0
  fi
  web_fetch caddy "https://github.com/caddyserver/caddy/releases/download/v$CADDY_VERSION/caddy_${CADDY_VERSION}_linux_amd64.tar.gz" \
    "$CADDY_SHA256" caddy || { INCOMPLETE="$INCOMPLETE
   Caddy did not install, so the browser site is down (the next run tries again)"; return 0; }
  web_fetch oauth2-proxy "https://github.com/oauth2-proxy/oauth2-proxy/releases/download/v$OAUTH2_PROXY_VERSION/oauth2-proxy-v$OAUTH2_PROXY_VERSION.linux-amd64.tar.gz" \
    "$OAUTH2_PROXY_SHA256" "oauth2-proxy-v$OAUTH2_PROXY_VERSION.linux-amd64/oauth2-proxy" || { INCOMPLETE="$INCOMPLETE
   oauth2-proxy did not install, so the browser site is down (the next run tries again)"; return 0; }
  # 32 bytes for AES-256; made once, so a re-run keeps everyone signed in.
  [ -s "$WEB_DIR/cookie-secret" ] \
    || run "umask 077 && mkdir -p $WEB_DIR && python3 -c 'import secrets;print(secrets.token_hex(16), end=\"\")' > $WEB_DIR/cookie-secret"
  # The phone app's view, calling the door on the site's own origin.
  if [ "$DRY" = 1 ]; then
    echo "   would: build the site into $WEB_HOME/site for https://$WEB_DOMAIN"
  elif ! sh "$ROOT/machine/boot/build-webui.sh" "$WEB_HOME/site" VITE_REMOTE_AGENT=1 "VITE_API_URL=https://$WEB_DOMAIN/agent"; then
    INCOMPLETE="$INCOMPLETE
   the browser site's page did not build (see above); the next run tries again"
    return 0
  fi
  _want="PRONIS_WEB_PORT=$WEB_DOOR_PORT
PRONIS_WEB_ORIGIN=https://$WEB_DOMAIN
WEB_DOMAIN=$WEB_DOMAIN
WEB_SITE=$WEB_HOME/site
WEB_GOOGLE_CLIENT_ID=$WEB_CLIENT_ID"
  if [ "$(cat "$WEB_ENV" 2>/dev/null)" != "$_want" ]; then
    run "printf '%s\\n' '$_want' > $WEB_ENV.new && mv $WEB_ENV.new $WEB_ENV"
    # context opens its web port only at start; its door drains guest chats first.
    run "systemctl --user try-restart pronis-context.service"
    run "systemctl --user enable pronis-web-auth.service pronis-web.service && systemctl --user restart pronis-web-auth.service pronis-web.service"
  else
    run "systemctl --user enable --now pronis-web-auth.service pronis-web.service"
    # a new client secret is not in web.env: oauth2-proxy reads its file only at start
    [ "$(sha256sum < "$WEB_DIR/google-client-secret")" = "$(cat "$WEB_DIR/secret-applied" 2>/dev/null)" ] \
      || run "systemctl --user restart pronis-web-auth.service"
  fi
  run "umask 077 && sha256sum < $WEB_DIR/google-client-secret > $WEB_DIR/secret-applied"
  note "the router must forward TCP 443 to this box's port 18443 (docs/how-to/web-access.md)"
}
