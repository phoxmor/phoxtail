A snippet's or a user's Delete, single or bulk, now refuses with a message when
Django would refuse the delete, instead of a server error. Wagtail refuses on
its own only for protected links it has indexed. A restricted link, a link from
a model that isn't indexed, or a protected link reached through a cascade now
names what still uses the item.
