A single select search field in a prefixed form, such as a formset's row, now
keeps its row's names: each search, pick and clear sends the form's prefix as
`form-prefix`, and the view builds the form with it (`get_prefix()`, as Django's
form views name it). A view whose `get_form` drops the prefix now says so.
