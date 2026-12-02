Obtaining a certificate no longer needs the registry. `phoxtail server ssl`
and `phoxtail ssl obtain` ran certbot together with nginx and web, and web
pulled the site image first, so on a server whose registry login had expired
the request failed with `denied` before certbot ran. Certbot now runs alone
(`--no-deps`), as renewal already did. For an HTTP-challenge certificate, both
commands first check that nginx, which answers the challenge, is running, and
stop with an error if it is not: on a stopped server `server ssl` used to
bring the whole site up, and now asks you to start it first.
`phoxtail server deploy`'s closing certificate check no longer pulls the site
image a second time.
