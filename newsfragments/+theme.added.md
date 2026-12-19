The admin, the portal and the authentication pages follow the theme a person chose in their account (Light, Dark or System), not only the device's setting, and the browser's own controls and scrollbars follow it too. Core gains the `{% theme_attributes %}` and `{% themed_image %}` tags and the `.phx-light-only` and `.phx-dark-only` classes, so a page or an image can follow the same choice.

Projects that override core's sidebar templates: the cms `{% brand %}` tag now draws the sidebar's logo row itself (`row_class`), and the logo row is gone when the site has no logo for the theme shown.
