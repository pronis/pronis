# Sourced by install.sh: the guest assistant in a browser (D.209, docs/how-to/web-access.md).
# Off unless ~/.config/pronis/web.json says {"on": true, "domain": ..., "google_client_id": ...}
# and the Google client's secret is in ~/.config/pronis/web/google-client-secret, or the JSON Google
# lets you download for a Web application client is at ~/.config/pronis/web/google-client.json
# (its id fills a blank google_client_id, its secret is copied to that file). Optional keys:
# "countries" (["BE"]: other countries get no answer), "rate_per_minute", "rate_burst", and
# "ddns" ({"provider": "ingram-domains"}: with a token in web/ddns-token, pronis-web-ddns.timer keeps the A records right).
# On: oauth2-proxy at a pinned, checksummed release; Caddy built here from pinned sources (Go and
# xcaddy downloaded to a cache, no sudo) with a rate limiter and a country filter; the country
# database, the blocklist and the sign-in list written (machine/install/web_lists.py); a cookie
# secret and a door secret made once; the site built as the phone app's view for that domain; web.env for context and
# both web units, which are enabled with the daily lists timer and the Sharing list watcher.
# Turned off: the units stop, and web.env, the sign-in list and the cookie and door secrets go, so context closes its web port on restart.
# Needs install.sh's run/note, DRY, ROOT, CFG, SHARE and INCOMPLETE.
CADDY_VERSION="2.11.9"
# Caddy is built, never downloaded: every input below is pinned, and the build is reproducible
# (-trimpath, no cgo, no debug flags: two builds on two days gave one sha256, checked 2026-12-19).
# Commits, because caddy-ratelimit has no release since 2023; the maxmind commit is its v1.0.3.
CADDY_RATELIMIT_REF="5625512f24f6f59d6f64fb3aafe5eecff0b286db"
CADDY_MAXMIND_REF="9066f91c9696fcf554a0230ea768301259708ff1"
XCADDY_VERSION="0.4.7"
XCADDY_SHA256="e6d2882fb751b9697cdb73b0da8b8a7393f0d7f2cb47afa79a23982c4c61d2d4"
GO_VERSION="1.27.5"
GO_SHA256="174b28eaedab04ef98bf14ee72d24122d14f66fcde618c76028b61d9f88fff91"
OAUTH2_PROXY_VERSION="7.15.6"
OAUTH2_PROXY_SHA256="91b3e86d9c2de679a516e6696704e3fd1acf67e8b8f7be77b618f086f72fb1f0"
# context's web listener (PRONIS_WEB_PORT); oauth2-proxy, Caddy's file server and its public port are in the units and Caddyfile.
WEB_DOOR_PORT=18717

web_resolve() {
  WEB_JSON="$CFG/web.json"
  WEB_DIR="$CFG/web"
  WEB_ENV="$CFG/web.env"
  WEB_HOME="$SHARE/web"
  WEB_CONF="$WEB_HOME/conf"
  WEB_STATE="${XDG_STATE_HOME:-$HOME/.local/state}/pronis/web"
  WEB_CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/pronis/web-build"
  # One line: on, domain, client id, requests a minute, burst, countries; a missing file reads as
  # off, a file that does not parse reads as off and says so. A setting that is present but wrong
  # reads "bad", never as its default.
  set -- $(python3 -c 'import json, re, sys
try: c = json.load(open(sys.argv[1]))
except OSError: c = {}
except ValueError: c = None
if not isinstance(c, dict):
    print("   WARNING: " + sys.argv[1] + " could not be read (it must be a JSON object), so the browser site is off", file=sys.stderr)
    c = {}
ok = lambda v, p: v if isinstance(v, str) and re.fullmatch(p, v) else ""
def count(key):
    if key not in c: return "-"
    v = c[key]
    return str(v) if type(v) is int and 0 < v <= 1000000 else "bad"
dd = c.get("ddns", "-")
if dd != "-":
    good = isinstance(dd, dict) and dd.get("provider") in ("ingram-domains",) and ("ttl" not in dd or (type(dd["ttl"]) is int and 60 <= dd["ttl"] <= 86400))
    dd = dd["provider"] if good else "bad"
cc = c.get("countries", "-")
if cc != "-": cc = ",".join(cc) if isinstance(cc, list) and cc and all(isinstance(x, str) and re.fullmatch("[A-Z]{2}", x) for x in cc) else "bad"
print("on" if c.get("on") is True else "off",
      ok(c.get("domain"), r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+") or "-",
      ok(c.get("google_client_id"), r"[A-Za-z0-9._-]+\.apps\.googleusercontent\.com") or "-",
      count("rate_per_minute"), count("rate_burst"), cc, dd)' "$WEB_JSON")
  WEB="$1"; WEB_DOMAIN="${2#-}"; WEB_CLIENT_ID="${3#-}"
  WEB_RATE_PER_MINUTE="$4"; WEB_RATE_BURST="$5"; WEB_COUNTRIES="$6"; WEB_DDNS="$7"
}

# $1 url, $2 sha256, $3 file to write; the file exists only when the checksum matched.
web_get() {
  _tmp="$(mktemp -d)"
  if ! curl -fsSL --max-time 300 -o "$_tmp/a" "$1"; then
    rm -rf "$_tmp"; note "WARNING: could not download $1"; return 1
  fi
  _got="$(sha256sum "$_tmp/a" | cut -d' ' -f1)"
  if [ "$_got" != "$2" ]; then
    rm -rf "$_tmp"; note "WARNING: sha256 of $1 is $_got, pinned $2 — nothing installed"; return 1
  fi
  mv "$_tmp/a" "$3"; rm -rf "$_tmp"
}

# $1 name, $2 url, $3 sha256, $4 member of the tarball; installs $WEB_HOME/bin/$1 once per version.
web_fetch() {
  _stamp="$WEB_HOME/bin/.$1-version"
  [ -x "$WEB_HOME/bin/$1" ] && [ "$(cat "$_stamp" 2>/dev/null)" = "$2" ] && return 0
  if [ "$DRY" = 1 ]; then echo "   would: download $2, check sha256 $3, install $WEB_HOME/bin/$1"; return 0; fi
  _dl="$(mktemp -d)"
  web_get "$2" "$3" "$_dl/a.tgz" || { rm -rf "$_dl"; return 1; }
  run "mkdir -p $WEB_HOME/bin && tar -xzf $_dl/a.tgz -C $_dl $4 && install -m 755 $_dl/$4 $WEB_HOME/bin/$1 && printf '%s\\n' '$2' > $_stamp"
  rm -rf "$_dl"
}

# Go and xcaddy at their pinned checksums, into the cache; $1 is the tool, set $WEB_TOOL to its path.
web_tool() {
  case "$1" in
    go) _dir="$WEB_CACHE/go-$GO_VERSION"; _url="https://go.dev/dl/go$GO_VERSION.linux-amd64.tar.gz"; _sha="$GO_SHA256"; _bin="$_dir/go/bin/go" ;;
    xcaddy) _dir="$WEB_CACHE/xcaddy-$XCADDY_VERSION"; _url="https://github.com/caddyserver/xcaddy/releases/download/v$XCADDY_VERSION/xcaddy_${XCADDY_VERSION}_linux_amd64.tar.gz"; _sha="$XCADDY_SHA256"; _bin="$_dir/xcaddy" ;;
  esac
  WEB_TOOL="$_bin"
  [ -x "$_bin" ] && return 0
  _dl="$(mktemp -d)"
  web_get "$_url" "$_sha" "$_dl/a.tgz" || { rm -rf "$_dl"; return 1; }
  # Extracted aside and moved in whole: a cache folder that exists is a complete one.
  if mkdir -p "$_dir.new" && tar -xzf "$_dl/a.tgz" -C "$_dir.new" && rm -rf "$_dir" && mv "$_dir.new" "$_dir"; then
    rm -rf "$_dl"
  else
    rm -rf "$_dl" "$_dir.new"; note "WARNING: could not unpack $1"; return 1
  fi
}

# Caddy with the rate limiter and the country filter, built from the pinned sources by the pinned
# Go and xcaddy. The stamp holds every input and the binary's own sha256, so a run with nothing
# changed builds nothing, and a binary swapped by hand is built again. Prints the sha256 it ended on.
web_build_caddy() {
  _inputs="caddy $CADDY_VERSION ratelimit $CADDY_RATELIMIT_REF maxmind $CADDY_MAXMIND_REF xcaddy $XCADDY_VERSION $XCADDY_SHA256 go $GO_VERSION $GO_SHA256"
  _out="$WEB_HOME/bin/caddy"; _stamp="$WEB_HOME/bin/.caddy-build"
  if [ -x "$_out" ] && [ "$(sed -n 1p "$_stamp" 2>/dev/null)" = "$_inputs" ] \
    && [ "$(sed -n 2p "$_stamp")" = "$(sha256sum < "$_out" | cut -d' ' -f1)" ]; then
    return 0
  fi
  if [ "$DRY" = 1 ]; then echo "   would: build Caddy $CADDY_VERSION with xcaddy $XCADDY_VERSION and Go $GO_VERSION (pinned, checksummed) into $_out"; return 0; fi
  note "building Caddy $CADDY_VERSION with its rate limiter and country filter (a few minutes the first time)"
  web_tool go && _go="$WEB_TOOL" && web_tool xcaddy && _xc="$WEB_TOOL" || return 1
  mkdir -p "$WEB_HOME/bin" "$WEB_CACHE" || return 1
  # No cgo, so the result does not depend on a C compiler; GOTOOLCHAIN=local, so Go fetches no other
  # toolchain; no XCADDY_DEBUG, which switches trimpath off and makes every build differ.
  if ! env PATH="$(dirname "$_go"):$PATH" GOTOOLCHAIN=local GOPATH="$WEB_CACHE/gopath" GOCACHE="$WEB_CACHE/gocache" GOFLAGS= CGO_ENABLED=0 \
    "$_xc" build "v$CADDY_VERSION" \
    --with "github.com/mholt/caddy-ratelimit@$CADDY_RATELIMIT_REF" \
    --with "github.com/porech/caddy-maxmind-geolocation@$CADDY_MAXMIND_REF" \
    --output "$_out.new" >"$WEB_CACHE/build.log" 2>&1; then
    rm -f "$_out.new"; note "WARNING: Caddy did not build (log: $WEB_CACHE/build.log)"; return 1
  fi
  chmod 755 "$_out.new" && mv "$_out.new" "$_out" || return 1
  _sum="$(sha256sum < "$_out" | cut -d' ' -f1)"
  printf '%s\n%s\n' "$_inputs" "$_sum" > "$_stamp"
  note "Caddy built, sha256 $_sum"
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
    # The job's status file outlives web.env: a box that has one has a timer to stop, whatever else is gone.
    if [ -e "$WEB_STATE/ddns.json" ]; then
      run "systemctl --user disable --now pronis-web-ddns.timer || true"
      [ "$DRY" = 1 ] || rm -f "$WEB_STATE/ddns.json"
    fi
    # Only a box that had it on has anything to stop.
    [ -e "$WEB_ENV" ] || return 0
    run "systemctl --user disable --now pronis-web.service pronis-web-auth.service pronis-web-lists.timer pronis-web-emails.path pronis-web-ddns.timer || true"
    # The sign-in list holds friends' addresses and the cookie secret signs their sessions; neither
    # has a use while the site is off, and a later "on" makes both again. The Google client secret is the owner's own input and stays.
    run "rm -f $WEB_ENV $WEB_DIR/authenticated-emails $WEB_DIR/cookie-secret $WEB_DIR/door-secret $WEB_DIR/secret-applied $WEB_DIR/edge-applied"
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
  _bad=""
  [ "$WEB_RATE_PER_MINUTE" != bad ] || _bad="$_bad rate_per_minute (a whole number above 0),"
  [ "$WEB_RATE_BURST" != bad ] || _bad="$_bad rate_burst (a whole number above 0),"
  [ "$WEB_COUNTRIES" != bad ] || _bad="$_bad countries (a list of two-letter codes such as [\"BE\"], or left out),"
  if [ -n "$_bad" ]; then
    note "WARNING: web.json has a wrong${_bad%,}; the browser site stays as it is (docs/how-to/web-access.md)"
    INCOMPLETE="$INCOMPLETE
   web.json has a wrong${_bad%,}, so the browser site was not set up"
    return 0
  fi
  [ "$WEB_RATE_PER_MINUTE" != - ] || WEB_RATE_PER_MINUTE=300
  [ "$WEB_RATE_BURST" != - ] || WEB_RATE_BURST=60
  web_build_caddy || { INCOMPLETE="$INCOMPLETE
   Caddy did not build, so the browser site is down (the next run tries again)"; return 0; }
  web_fetch oauth2-proxy "https://github.com/oauth2-proxy/oauth2-proxy/releases/download/v$OAUTH2_PROXY_VERSION/oauth2-proxy-v$OAUTH2_PROXY_VERSION.linux-amd64.tar.gz" \
    "$OAUTH2_PROXY_SHA256" "oauth2-proxy-v$OAUTH2_PROXY_VERSION.linux-amd64/oauth2-proxy" || { INCOMPLETE="$INCOMPLETE
   oauth2-proxy did not install, so the browser site is down (the next run tries again)"; return 0; }
  # The country database, the blocklist and the two snippets Caddy imports, then the sign-in list.
  # A failure here leaves the site as it was: with countries set, never an open door.
  _lists=unchanged
  if [ "$DRY" = 1 ]; then
    echo "   would: write the country database, the blocklist and the sign-in list under $WEB_CONF and $WEB_DIR"
  else
    mkdir -p "$WEB_CONF" "$WEB_STATE" && chmod 700 "$WEB_STATE" || return 0
    _lists="$(WEB_CONF="$WEB_CONF" python3 "$ROOT/machine/install/web_lists.py" refresh --config "$CFG" --conf "$WEB_CONF" --no-reload)" || {
      INCOMPLETE="$INCOMPLETE
   the browser site's country database or blocklist could not be written (see above), so it was not started"; return 0; }
    python3 "$ROOT/machine/install/web_lists.py" emails --config "$CFG" >/dev/null || {
      INCOMPLETE="$INCOMPLETE
   the browser site's sign-in list could not be written, so it was not started"; return 0; }
  fi
  # 32 bytes for AES-256; made once, so a re-run keeps everyone signed in.
  [ -s "$WEB_DIR/cookie-secret" ] \
    || run "umask 077 && mkdir -p $WEB_DIR && python3 -c 'import secrets;print(secrets.token_hex(16), end=\"\")' > $WEB_DIR/cookie-secret"
  # What Caddy adds to every request and context requires on its web port (X-Door-Secret), so a request that
  # reached context's port without passing Caddy and oauth2-proxy is refused; made once, kept across runs.
  [ -s "$WEB_DIR/door-secret" ] \
    || run "umask 077 && mkdir -p $WEB_DIR && python3 -c 'import secrets;print(secrets.token_hex(32), end=\"\")' > $WEB_DIR/door-secret"
  # The phone app's view, calling the door on the site's own origin.
  if [ "$DRY" = 1 ]; then
    echo "   would: build the site into $WEB_HOME/site for https://$WEB_DOMAIN"
  elif ! PRONIS_PUBLIC_BUILD=1 sh "$ROOT/machine/boot/build-webui.sh" "$WEB_HOME/site" VITE_REMOTE_AGENT=1 "VITE_API_URL=https://$WEB_DOMAIN/agent"; then
    INCOMPLETE="$INCOMPLETE
   the browser site's page did not build (see above); the next run tries again"
    return 0
  fi
  _want="PRONIS_WEB_PORT=$WEB_DOOR_PORT
PRONIS_WEB_ORIGIN=https://$WEB_DOMAIN
WEB_DOMAIN=$WEB_DOMAIN
WEB_SITE=$WEB_HOME/site
WEB_GOOGLE_CLIENT_ID=$WEB_CLIENT_ID
WEB_CONF=$WEB_CONF
WEB_STATE=$WEB_STATE
WEB_RATE_PER_MINUTE=$WEB_RATE_PER_MINUTE
WEB_RATE_BURST=$WEB_RATE_BURST"
  # The secret joins web.env inside the shell and the written file, never as a command-line argument (a process list shows those).
  _door="$(cat "$WEB_DIR/door-secret" 2>/dev/null)"
  _full="$_want
PRONIS_WEB_DOOR_SECRET=$_door"
  # an earlier release wrote it readable by others; tightened even when Caddy rejects its file below
  [ ! -e "$WEB_ENV" ] || run "chmod 600 $WEB_ENV"
  # Caddy's own check of the Caddyfile with these settings and these list files, before anything restarts:
  # a rejected file leaves the running site as it is. Each KEY=value line is exported by itself in a subshell,
  # quoted, so a value with a space or a glob character (a home folder name) arrives as written.
  if [ "$DRY" != 1 ] && ! _verdict="$( (
    while IFS= read -r _line; do export "$_line"; done <<EOF
$_full
EOF
    XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"; export XDG_RUNTIME_DIR
    exec "$WEB_HOME/bin/caddy" validate --adapter caddyfile --config "$ROOT/machine/install/web/Caddyfile" 2>&1 ) )"; then
    note "WARNING: Caddy rejects its Caddyfile: $(printf '%s\n' "$_verdict" | tail -n 1)"
    INCOMPLETE="$INCOMPLETE
   Caddy rejects the browser site's Caddyfile (see above), so it was not started or restarted"
    return 0
  fi
  # A Caddyfile or unit a sync brought in applies only when the edge restarts.
  _edge="$(cat "$ROOT/machine/install/web/Caddyfile" "$ROOT/machine/boot/units/pronis-web.service" \
    "$ROOT/machine/boot/units/pronis-web-auth.service" 2>/dev/null | sha256sum)"
  if [ "$(cat "$WEB_ENV" 2>/dev/null)" != "$_full" ]; then
    run "umask 077 && { printf '%s\\n' '$_want'; printf 'PRONIS_WEB_DOOR_SECRET=%s\\n' \"\$(cat $WEB_DIR/door-secret)\"; } > $WEB_ENV.new && mv $WEB_ENV.new $WEB_ENV"
    # context opens its web port only at start; its door drains guest chats first.
    run "systemctl --user try-restart pronis-context.service"
    run "systemctl --user enable pronis-web-auth.service pronis-web.service && systemctl --user restart pronis-web-auth.service pronis-web.service"
  else
    run "systemctl --user enable --now pronis-web-auth.service pronis-web.service"
    [ "$_edge" = "$(cat "$WEB_DIR/edge-applied" 2>/dev/null)" ] \
      || run "systemctl --user daemon-reload && systemctl --user restart pronis-web-auth.service pronis-web.service"
    # new list files apply by a reload, which keeps the chats that are open
    [ "$_lists" != changed ] || run "systemctl --user try-reload-or-restart pronis-web.service"
    # a new client secret is not in web.env: oauth2-proxy reads its file only at start
    [ "$(sha256sum < "$WEB_DIR/google-client-secret")" = "$(cat "$WEB_DIR/secret-applied" 2>/dev/null)" ] \
      || run "systemctl --user restart pronis-web-auth.service"
  fi
  # the daily lists refresh and the watcher that rewrites the sign-in list when the Sharing list changes
  run "systemctl --user enable --now pronis-web-lists.timer pronis-web-emails.path"
  run "umask 077 && sha256sum < $WEB_DIR/google-client-secret > $WEB_DIR/secret-applied"
  run "umask 077 && printf '%s\\n' '$_edge' > $WEB_DIR/edge-applied"
  # The dynamic-DNS job acts on its own, so it is on only for a box that asked (a ddns setting) and gave a token.
  if [ "$WEB_DDNS" = - ]; then
    run "systemctl --user disable --now pronis-web-ddns.timer || true"
    [ "$DRY" = 1 ] || rm -f "$WEB_STATE/ddns.json"
  elif [ "$WEB_DDNS" = bad ]; then
    # A typo here never takes the site down: only the job stays off.
    run "systemctl --user disable --now pronis-web-ddns.timer || true"
    note "WARNING: web.json has a wrong ddns setting (it must be an object with provider ingram-domains and, if set, a ttl from 60 to 86400); dynamic DNS stays off"
    INCOMPLETE="$INCOMPLETE
   web.json has a wrong ddns setting, so dynamic DNS is off"
  elif [ -s "$WEB_DIR/ddns-token" ] && case "$(stat -c %a "$WEB_DIR/ddns-token")" in *00) false;; *) true;; esac; then
    # The same rule as web_ddns.py: any group or other permission and the token is not used.
    run "systemctl --user disable --now pronis-web-ddns.timer || true"
    note "WARNING: $WEB_DIR/ddns-token is readable by others and is not used; run chmod 600 on it"
    INCOMPLETE="$INCOMPLETE
   $WEB_DIR/ddns-token is readable by others, so dynamic DNS is off (chmod 600 it)"
  elif [ -s "$WEB_DIR/ddns-token" ]; then
    run "systemctl --user enable --now pronis-web-ddns.timer"
  else
    run "systemctl --user disable --now pronis-web-ddns.timer || true"
    note "WARNING: web.json asks for dynamic DNS but $WEB_DIR/ddns-token is missing; it stays off (docs/how-to/web-access.md)"
    INCOMPLETE="$INCOMPLETE
   dynamic DNS is switched on in web.json but has no token in $WEB_DIR/ddns-token, so it is off"
  fi
  note "the router must forward TCP 443 to this box's port 18443 (docs/how-to/web-access.md)"
  # A firewall with a default deny (ufw on Ubuntu) drops the forwarded port. `limit` also refuses an address
  # opening 6 connections in 30 s, before TLS, which the rate limit inside Caddy cannot do; IPv4 only, as no
  # AAAA record is published. Root is needed, and its rules cannot be read without it, so this is always said.
  if command -v ufw >/dev/null 2>&1; then
    note "if ufw is on, once, as root: sudo ufw limit proto tcp from 0.0.0.0/0 to any port 18443 comment pronis-web"
  fi
}
