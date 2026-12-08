A site starts again with wagtail-color-panel 2.0: the design API checked colors
with that library's own pattern, whose new `\Z` the API's schema cannot read, so
`runserver`, `migrate` and every other Django command stopped at startup. The
API now has its own hex color pattern.
