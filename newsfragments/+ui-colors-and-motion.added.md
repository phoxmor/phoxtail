Core's styles define their UI colors (`--phx-text`, `--phx-line`, `--phx-brand`,
`--phx-danger` and others, each a shade of a palette role that turns for a dark
page), a field corner, an easing and a duration scale once, page-wide, in place
of the borrowed `--md-sys-*` names form fields used. Every movement in core's
stylesheets takes its length from the duration scale, and asking for reduced
motion ends them at once.
