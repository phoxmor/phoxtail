The certificate renewal cron now runs twice a day, at 03:14 and 15:14, instead
of on the 1st and 15th of the month. certbot does nothing until a certificate
is due, and a failed attempt is now retried within hours instead of weeks; this
also keeps renewal in time as Let's Encrypt shortens certificate lifetimes. On
each server, the next `phoxtail server ssl` shows the old line and the new one
and asks before replacing it.
