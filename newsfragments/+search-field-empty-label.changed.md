A single select search field with nothing picked now says what empty means, as
Django's `Select` does: the form field's `empty_label` (`---------` unless the
form field sets its own words), required fields included, with the label floated
over it. A `trigger_placeholder` passed to the field still wins; an outlined field
now shows it while closed too.
