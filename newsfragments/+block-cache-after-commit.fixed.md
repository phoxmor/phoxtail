An edited block, variant or shared block no longer stays stale where more
than one process serves or edits the site, nor does a shared block after a
page it links to is published, unpublished or deleted. The cache is now
cleared once the save is committed, not before, so no other process can cache
the old version in between. A save that is rolled back clears nothing.
