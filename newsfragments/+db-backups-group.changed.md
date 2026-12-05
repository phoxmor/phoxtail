`phoxtail db backup` is now `phoxtail db backups create` (`db backup <ip>` is
`db backups create <ip>`); the old spelling is gone, so scripts that call it
must change. The safety copies `db pull`, `db push` and `db restore` take now
carry the time too, `<slug>_<env>_<UTC time>_before-<step>.sql`, so each run
keeps its own copy until pruning removes it, and `db restore` accepts any of
them. Copies named the old way (`<slug>_<env>_before-<step>.sql`, and dumps
named only by date) are not pruned: delete them by hand.
