#!/usr/bin/env bash
# Installs or updates RINAAZ on an Ubuntu 24.04 server that is reachable from the internet (docs/VPS.md).
#   first time:  sudo bash ops/linux/install.sh shop.example.in
#   update:      sudo bash ops/linux/install.sh            (the address is remembered)
# Safe to repeat: it never regenerates the secret and never touches existing data, and an update that does not come up
# healthy puts the previous program (and database, when it was upgraded) back.
set -euo pipefail

BASE=/opt/rinaaz DATA=/var/lib/rinaaz LOGS=/var/log/rinaaz ENV_FILE=/etc/rinaaz/rinaaz.env
DOMAIN_FILE=/etc/rinaaz/domain CADDYFILE=/etc/caddy/Caddyfile MARK='# RINAAZ (written by ops/linux/install.sh)'
REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)

ok()   { echo "[ok]   $*"; }
fail() { echo "[FAIL] $*" >&2; exit 1; }
healthy() { for _ in $(seq 30); do curl -fsS -o /dev/null http://127.0.0.1:8000/api/health 2>/dev/null && return 0; sleep 1; done; return 1; }

[ "$(id -u)" = 0 ] || fail 'run this with sudo'
. /etc/os-release
[ "$ID" = ubuntu ] && dpkg --compare-versions "$VERSION_ID" ge 24.04 || fail 'Ubuntu 24.04 or newer is needed (choose it in the Hostinger panel)'
DOMAIN=${1:-$(cat "$DOMAIN_FILE" 2>/dev/null || true)}
[[ "$DOMAIN" =~ ^[a-z0-9-]+(\.[a-z0-9-]+)+$ ]] || fail 'give the web address without https://, for example: sudo bash ops/linux/install.sh shop.example.in'
[ -f "$REPO/backend/requirements.txt" ] || fail "the program was not found in $REPO"
if [ -f "$CADDYFILE" ] && ! grep -qF "$MARK" "$CADDYFILE" && ! grep -q '/usr/share/caddy' "$CADDYFILE"; then
    fail "$CADDYFILE already serves something else; this script is for a server used only for RINAAZ"
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3-venv tzdata curl gnupg xz-utils ufw unattended-upgrades debian-keyring debian-archive-keyring apt-transport-https >/dev/null
if ! command -v caddy >/dev/null; then       # the web server that provides https; its own repository gets security updates
    curl -fsSL https://dl.cloudsmith.io/public/caddy/stable/gpg.key | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
    curl -fsSL https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt -o /etc/apt/sources.list.d/caddy-stable.list
    chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg /etc/apt/sources.list.d/caddy-stable.list
    apt-get update -qq && apt-get install -y -qq caddy >/dev/null
fi
printf 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n' > /etc/apt/apt.conf.d/20auto-upgrades
ok 'system packages (security updates install themselves)'

id rinaaz >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin rinaaz
install -d -o root -g rinaaz -m 750 /etc/rinaaz
install -d -o rinaaz -g rinaaz -m 700 "$DATA" "$DATA/backups" "$LOGS"
install -d -m 755 "$BASE" "$BASE/releases"

# ---- the new program, built beside the running one
REL=$BASE/releases/$(date +%Y%m%d-%H%M%S)
WORK=$(mktemp -d "$BASE/build.XXXXXX"); trap 'rm -rf "$WORK"' EXIT          # not /tmp: some servers forbid running programs there
cp -r "$REPO/backend" "$WORK/backend" && rm -rf "$WORK/backend/tests"
mkdir "$WORK/frontend" && tar -C "$REPO/frontend" --exclude=./node_modules --exclude=./dist --exclude=./test-results -cf - . | tar -C "$WORK/frontend" -xf -
case $(uname -m) in x86_64) ARCH=x64;; aarch64) ARCH=arm64;; *) fail "unsupported processor $(uname -m)";; esac
curl -fsSL https://nodejs.org/dist/latest-v22.x/SHASUMS256.txt | grep "linux-$ARCH.tar.xz\$" > "$WORK/sum"      # Node.js only builds the pages
NODE=$(awk '{print $2}' "$WORK/sum")
curl -fsSL "https://nodejs.org/dist/latest-v22.x/$NODE" -o "$WORK/$NODE"
(cd "$WORK" && sha256sum --quiet -c sum && tar -xf "$NODE")
export PATH="$WORK/${NODE%.tar.xz}/bin:$PATH"
(cd "$WORK/frontend" && npm ci --no-audit --no-fund --loglevel=error && npm run build) > "$WORK/build.log" 2>&1 \
    || { tail -n 20 "$WORK/build.log"; fail 'building the web pages failed; nothing was changed'; }
mkdir "$REL" && cp -r "$WORK/backend" "$REL/backend" && cp -r "$WORK/frontend/dist" "$REL/dist"
python3 -m venv "$REL/venv" && "$REL/venv/bin/pip" install -q --disable-pip-version-check -r "$REL/backend/requirements.txt"
chmod -R go+rX "$REL"
ok "program built in $REL"

if [ ! -f "$ENV_FILE" ]; then
    (umask 077; cat > "$ENV_FILE" <<EOF
# RINAAZ configuration. Contains a secret: do not share, copy or commit this file.
RINAAZ_DB=sqlite:///$DATA/rinaaz.db
RINAAZ_SECRET=$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')
RINAAZ_SESSION_HOURS=12
RINAAZ_BACKUP_DIR=$DATA/backups
RINAAZ_LOG_DIR=$LOGS
RINAAZ_FRONTEND_DIST=$BASE/current/dist
RINAAZ_HOST=127.0.0.1
RINAAZ_PORT=8000
RINAAZ_HTTPS=1
EOF
    )
    chown root:rinaaz "$ENV_FILE"; chmod 640 "$ENV_FILE"
    ok 'configuration written (new secret generated)'
fi
echo "$DOMAIN" > "$DOMAIN_FILE"

# TZ: the program dates entries by the server's clock, and servers run on UTC (5 h 30 min behind the shop)
cat > /usr/local/bin/rinaaz <<EOF
#!/bin/sh
# sudo rinaaz backup | list-backups | restore <file> | create-user <name> owner | doctor
cd $BASE/current/backend && exec runuser -u rinaaz -- env RINAAZ_ENV_FILE=$ENV_FILE TZ=Asia/Kolkata PYTHONDONTWRITEBYTECODE=1 $BASE/current/venv/bin/python -m rinaaz.cli "\$@"
EOF
chmod 755 /usr/local/bin/rinaaz

unit() {    # hardening shared by the server and the nightly backup
    cat <<EOF
User=rinaaz
WorkingDirectory=$BASE/current/backend
Environment=RINAAZ_ENV_FILE=$ENV_FILE TZ=Asia/Kolkata PYTHONDONTWRITEBYTECODE=1
UMask=0077
NoNewPrivileges=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectHome=yes
ProtectSystem=strict
ReadWritePaths=$DATA $LOGS
EOF
}
cat > /etc/systemd/system/rinaaz.service <<EOF
[Unit]
Description=RINAAZ
After=network.target
[Service]
$(unit)
ExecStart=$BASE/current/venv/bin/python -m rinaaz.cli serve
Restart=always
RestartSec=3
[Install]
WantedBy=multi-user.target
EOF
cat > /etc/systemd/system/rinaaz-backup.service <<EOF
[Unit]
Description=RINAAZ nightly backup
[Service]
Type=oneshot
$(unit)
ExecStart=$BASE/current/venv/bin/python -m rinaaz.cli backup
ExecStart=$BASE/current/venv/bin/python -m rinaaz.cli prune
EOF
cat > /etc/systemd/system/rinaaz-backup.timer <<EOF
[Unit]
Description=RINAAZ nightly backup
[Timer]
OnCalendar=*-*-* 22:00:00 Asia/Kolkata
Persistent=true
[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload

# ---- switch over
OLD=$(readlink "$BASE/current" 2>/dev/null || true)
use() { ln -sfn "$1" "$BASE/current.new" && mv -T "$BASE/current.new" "$BASE/current"; }
if [ -n "$OLD" ] && [ -f "$DATA/rinaaz.db" ]; then
    rinaaz backup || fail 'the safety backup failed, so the running program was not changed'
    systemctl stop rinaaz
    use "$REL"
    PRE='' GOOD=no
    if OUT=$(rinaaz migrate --yes 2>&1); then
        PRE=$(sed -n 's/^pre-migration backup //p' <<< "$OUT")
        systemctl start rinaaz && healthy && GOOD=yes
    fi
    echo "$OUT"
    if [ $GOOD = no ]; then
        systemctl stop rinaaz || true
        use "$OLD"
        [ -z "$PRE" ] || rinaaz restore "$PRE" --yes || echo "[FAIL] run: sudo rinaaz restore $PRE --yes" >&2
        systemctl start rinaaz
        healthy && fail 'the new version did not start; the previous one is running again and your data is unchanged'
        fail 'the update failed and the previous version did not start: see journalctl -u rinaaz'
    fi
else
    use "$REL"
    rinaaz init-db
    systemctl start rinaaz
    healthy || fail 'the server did not start: see journalctl -u rinaaz'
fi
systemctl enable -q rinaaz
systemctl enable -q --now rinaaz-backup.timer
{ ls -d "$BASE"/releases/* | grep -vxF -e "$REL" -e "${OLD:-$REL}" || true; } | xargs -r rm -rf          # keeps this program and the one before
ok 'server running, starts by itself, nightly backup at 22:00'

# ---- owner account, before the address is opened to the internet
if [ "$("$REL/venv/bin/python" -c "import sqlite3; print(sqlite3.connect('file:$DATA/rinaaz.db?mode=ro', uri=True).execute(\"select count(*) from users where role = 'owner'\").fetchone()[0])")" = 0 ]; then
    read -rp 'Owner user name: ' OWNER
    while :; do
        read -rsp 'Owner password (at least 14 characters; several words are good): ' P1; echo
        read -rsp 'Repeat the password: ' P2; echo
        [ "$P1" = "$P2" ] || { echo 'the two passwords differ, try again'; continue; }
        [ "${#P1}" -ge 14 ] || { echo 'too short: anyone on the internet can try to guess it'; continue; }
        printf '%s\n' "$P1" | rinaaz create-user "$OWNER" owner --password-stdin && break
        read -rp 'Owner user name: ' OWNER
    done
    unset P1 P2
fi

# ---- https and firewall
cat > "$CADDYFILE" <<EOF
$MARK
$DOMAIN {
	encode gzip
	request_body {
		max_size 10MB
	}
	header Strict-Transport-Security "max-age=31536000"
	reverse_proxy 127.0.0.1:8000
}
EOF
caddy validate --config "$CADDYFILE" --adapter caddyfile >/dev/null 2>&1 || fail 'the web server configuration is not valid'
systemctl enable -q caddy
systemctl restart caddy
SSH_PORTS=$({ sshd -T 2>/dev/null || true; } | awk '$1 == "port" {print $2}')
for p in ${SSH_PORTS:-22} 80 443; do ufw allow "$p/tcp" >/dev/null; done                    # ssh first, or you lock yourself out
ufw --force enable >/dev/null
ok 'https and firewall (only ssh, 80 and 443 are open)'

for _ in $(seq 30); do curl -fsS -o /dev/null "https://$DOMAIN/api/health" 2>/dev/null && { ok "ready: https://$DOMAIN"; exit 0; }; sleep 2; done
echo "[WARN] RINAAZ is running, but https://$DOMAIN does not answer yet. Check that the address points to this server (its IP address is in the Hostinger panel), wait a few minutes and open it. Details: journalctl -u caddy"
