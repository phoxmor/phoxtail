An edited block, variant or shared block no longer stays stale where more
than one process serves or edits the site, nor does a shared block after a
page it links to is published, unpublished or deleted. The cache is now
cleared once the save is committed, not before, so no other process can cache
the old version in between. A save that is rolled back clears nothing.
Changing which page types a block is limited to now clears the cache too, so
editors offer the block where it is newly allowed and no longer where it is not.
