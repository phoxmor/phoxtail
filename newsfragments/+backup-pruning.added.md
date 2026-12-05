`phoxtail db backups prune` deletes this project's database backups in
`db-backups/` made more than 30 days ago (`--days N` for another period,
`--days 0` for all of them, `--dry-run` to see what it would delete). A
backup's age is the time in its name; any other file is left alone.
`phoxtail db backups list` shows every file in `db-backups/` and which ones
prune manages, `--json` for scripts. Nothing is deleted unasked: after
`db backups create` and `db pull` the command only says how many local
backups are older than 30 days. On a server, `phoxtail server backups setup
<ip> [--days N]` sets up a nightly job that backs up the database into the
server's `db-backups/` and then prunes it inside the site's own image, logging
to the journal (`journalctl -t phoxtail-backups-<slug>`); `server deploy` warns
while a server has none, or when the deployed image cannot run it.
