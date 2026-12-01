`phoxtail server logs setup <ip>` keeps a server's logs 14 days (`--days` to
change it), then deletes them: journald becomes the only log store, every
container logs into it, the text copies under `/var/log` and the firewall's
log of blocked packets stop, and fail2ban logs to the journal. The first run
deletes the logs already older than that, restarts Docker and recreates the
project's containers, so the site is down for about half a minute.
`server provision` sets this up on new servers.
