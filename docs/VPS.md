# RINAAZ on an internet server (VPS)

The whole program and its database run on one Ubuntu server; everybody uses it in a browser at `https://your-address`.
SQLite is a file, not a server: it stays beside the program, never on a different machine. Without internet at the shop
nobody can work, so keep paper slips for such a day.

## 1. Buy and prepare

1. A **VPS** with **Ubuntu 24.04** (plain system, no control panel). Shared "web hosting" cannot run RINAAZ.
2. A **domain name**. In its DNS settings make an **A record**, for example `shop` pointing to the server's IP address.
   Remove any AAAA record of the same name unless it is this server's IPv6 address.
3. A long root password, or better an SSH key. If the hosting panel has its own firewall, allow ports 22, 80 and 443.

## 2. Install

From PowerShell on your PC: `ssh root@SERVER-IP`. Then on the server:

```bash
apt-get update && apt-get install -y git
git clone https://github.com/abdulrahman826/REW-dashboard.git /root/rinaaz
cd /root/rinaaz
bash ops/linux/install.sh shop.example.in
```

It asks for the owner's name and password (at least 14 characters), and ends with `ready: https://shop.example.in`.
It sets up: the program as an own user without rights, automatic start and restart, HTTPS with a certificate that renews
itself (Caddy), a firewall (ssh, 80, 443), system security updates, a nightly backup at 22:00 and Indian time.

Give every worker a long password too (Settings > Users): anybody on the internet can reach the login page.

## 3. Bring over the data of a shop PC

Stop RINAAZ on the PC first (`stop.ps1`) and do not use it there again: two copies cannot be merged. Make a backup, then
copy **both** files of it (`rinaaz-DATE-TIME.db` and the small manifest with the same name) from
`%LOCALAPPDATA%\rew-dashboard\backups`:

```powershell
scp "$env:LOCALAPPDATA\rew-dashboard\backups\rinaaz-DATE-TIME*" root@SERVER-IP:/tmp/
```

```bash
install -o rinaaz -g rinaaz -m 600 /tmp/rinaaz-DATE-TIME* /var/lib/rinaaz/backups/
systemctl stop rinaaz && rinaaz restore rinaaz-DATE-TIME.db --yes; systemctl start rinaaz; rm /tmp/rinaaz-DATE-TIME*
```

The users and passwords are then those of the shop PC: change the short ones at once.

## 4. Backups outside the server

The nightly backups are on the server itself. **Copy them to a PC at least once a week** (or press Download on the
Backups page), and turn on the hosting company's own backups if the plan has them:

```powershell
scp "root@SERVER-IP:/var/lib/rinaaz/backups/*" D:\rinaaz-backups\
```

## 5. Daily commands (on the server)

| | |
|---|---|
| Is it running? | `systemctl status rinaaz caddy` |
| What went wrong? | `journalctl -u rinaaz -n 50` |
| Backup now, list | `rinaaz backup`, `rinaaz list-backups` |
| Go back to a backup | `systemctl stop rinaaz && rinaaz restore FILE --yes; systemctl start rinaaz` |
| Update | `cd /root/rinaaz && git pull && bash ops/linux/install.sh` |

An update makes a backup first and puts the previous version back when the new one does not start.
JARVIS works by typing; its microphone needs the voice program on the same computer as the browser, started with
`--origin https://your-address` (not tested with a server).

Tested on 2026-12-23 in a disposable Ubuntu 24.04 container: install, HTTPS with a local certificate, wrong passwords,
crash, reboot, restore, update and a broken update. Not tested: a real VPS, a public certificate, a database upgrade
during an update.
