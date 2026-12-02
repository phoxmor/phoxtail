Re-running `phoxtail server ssl` now renews an expired certificate. When the
certificate already held every name, the command reported it as existing and
never asked certbot, so a certificate whose renewal had failed stayed expired.
It now always asks certbot, which renews the certificate only when it is due
and otherwise leaves it as it is. Since certbot may renew, such a rerun now
also needs nginx running, and stops with an error when it is not.
