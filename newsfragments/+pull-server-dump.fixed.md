`phoxtail db pull` no longer leaves a copy of the production database in the
project folder on the server when the download fails: the dump the server made
for the pull is removed whether the pull succeeds or not.
