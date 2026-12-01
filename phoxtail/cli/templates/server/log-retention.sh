#!/bin/sh
# Keep this host's logs for DAYS days, then delete them.
#
# journald becomes the only place logs are kept, with DAYS as its rule:
# Docker writes every container's output into it, the text copies under
# /var/log stop, fail2ban logs into it, and the firewall no longer
# logs the packets it blocks. Running it again rewrites the same settings.
#
# Usage (as root): sh log-retention.sh DAYS
set -eu

days="${1:-}"
case "$days" in
  '' | *[!0-9]* | 0*)
    echo "DAYS must be a whole number above 0." >&2
    exit 2
    ;;
esac

if [ ! -d /run/systemd/system ]; then
  echo "This host does not run systemd, so journald cannot keep its logs." >&2
  exit 3
fi

# Docker's log driver is set in daemon.json. A file this script did not write
# may hold other settings, so it is never overwritten.
daemon_json=/etc/docker/daemon.json
docker_driver=none
if command -v docker >/dev/null 2>&1; then
  if [ ! -e "$daemon_json" ]; then
    docker_driver=write
  elif grep -q '"log-driver": *"journald"' "$daemon_json"; then
    docker_driver=set
  else
    echo "$daemon_json exists and does not send logs to journald." >&2
    echo "Add \"log-driver\": \"journald\" to it (and remove any json-file log-opts), then run this again." >&2
    exit 4
  fi
fi

# fail2ban answers a moment after it starts, as on a server just made.
wait_for_sshd_jail() {
  tries=0
  until fail2ban-client status sshd >/dev/null 2>&1; do
    tries=$((tries + 1))
    if [ "$tries" -ge 15 ]; then
      echo "fail2ban is running without its sshd jail." >&2
      exit 6
    fi
    sleep 1
  done
}

# Once rsyslog stops, a fail2ban jail reading /var/log/auth.log would no
# longer see SSH attacks: only one that reads the journal is safe.
if systemctl is-active -q fail2ban.service; then
  wait_for_sshd_jail
fi
if systemctl is-active -q fail2ban.service \
  && ! fail2ban-client get sshd journalmatch 2>/dev/null | grep -q '='; then
  echo "fail2ban's sshd jail does not read the journal." >&2
  echo "Set backend = systemd for it, then run this again." >&2
  exit 5
fi

# journald deletes only whole archived files once their newest entry is older
# than MaxRetentionSec, so each file covers at most a day: an entry is gone
# within DAYS + 1 days. Nothing reads the syslog socket once rsyslog stops.
# Drop-ins apply in filename order across directories, and rsyslog ships
# one (syslog.conf) that turns forwarding on: this name sorts after it.
mkdir -p /etc/systemd/journald.conf.d
cat >/etc/systemd/journald.conf.d/zz-phoxtail.conf <<EOF
[Journal]
MaxRetentionSec=${days}day
MaxFileSec=1day
ForwardToSyslog=no
EOF
systemctl restart systemd-journald
journalctl --rotate >/dev/null
if ! journalctl --vacuum-time="${days}d" >/dev/null 2>&1; then
  echo "journald could not delete what is older than ${days} days." >&2
  exit 8
fi
echo "  ✓ journald set to keep ${days} days; older entries deleted"

# rsyslog only copies the journal into text files that logrotate keeps for
# weeks, and its package's dmesg.service copies each boot's kernel log, kept
# for five boots. Masking keeps a package upgrade, the socket or the next
# boot from starting them again.
for unit in rsyslog.service dmesg.service; do
  if systemctl cat "$unit" >/dev/null 2>&1; then
    systemctl mask --now "$unit" >/dev/null 2>&1 || true
    if [ "$(systemctl is-enabled "$unit" 2>/dev/null)" != masked ]; then
      echo "$unit could not be stopped; its files under /var/log are kept." >&2
      exit 7
    fi
  fi
done
systemctl mask --now syslog.socket >/dev/null 2>&1 || true
for name in syslog auth.log kern.log mail.log cron.log user.log ufw.log dmesg; do
  rm -f "/var/log/$name" /var/log/"$name".[0-9]*
done
echo "  ✓ rsyslog and dmesg copies stopped; their files under /var/log deleted"

if [ -d /etc/fail2ban ]; then
  mkdir -p /etc/fail2ban/fail2ban.d
  printf '[Definition]\nlogtarget = SYSTEMD-JOURNAL\n' >/etc/fail2ban/fail2ban.d/phoxtail.local
  if systemctl is-active -q fail2ban.service; then
    systemctl restart fail2ban.service
    wait_for_sshd_jail
  fi
  rm -f /var/log/fail2ban.log /var/log/fail2ban.log.[0-9]*
  echo "  ✓ fail2ban logs to journald"
fi

if command -v ufw >/dev/null 2>&1; then
  ufw logging off >/dev/null
  echo "  ✓ firewall logging off"
fi

# A container keeps the log driver it was created with: restarting Docker
# changes only the containers created afterwards.
if [ "$docker_driver" = write ]; then
  mkdir -p /etc/docker
  printf '{\n  "log-driver": "journald"\n}\n' >"$daemon_json"
  systemctl restart docker.service
fi
if [ "$docker_driver" != none ]; then
  echo "  ✓ Docker logs to journald"
fi
