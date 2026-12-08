A single select search field is no longer a hidden field to Django: its pick
travels in the new `PickInput`, so a template that prints a form's hidden fields
(a formset's row, Django's own form templates) no longer prints a second, stale
copy of the pick, which a save kept even after the pick was cleared.
