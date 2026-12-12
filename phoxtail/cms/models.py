from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import models
from django.utils.safestring import mark_safe
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy
from modelcluster.fields import ParentalKey
from modelcluster.models import ClusterableModel
from wagtail.admin.panels import FieldPanel, InlinePanel, MultiFieldPanel
from wagtail.admin.panels.group import ObjectList, TabbedInterface
from wagtail.contrib.settings.models import BaseSiteSetting, register_setting
from wagtail.models import Orderable, Page

from phoxtail.design import css as design_css
from phoxtail.design.models import SHADES

from . import pwa
from .streams import BodyStreamField


class SitePage(Page):
    is_creatable = False

    body = BodyStreamField

    template = "phoxtail_cms/pages/page.html"

    def get_template(self, request, *args, **kwargs):
        cls = type(self)
        # Wagtail's PageBase metaclass stamps cls.template = "{app}/{model}.html" on
        # every subclass whose class body does not explicitly declare template. We
        # detect that auto-generated value and fall back to the shared CMS template,
        # so SitePage subclasses work without boilerplate. A subclass that explicitly
        # declares template = "..." in its own class body will have a different value
        # and its choice is respected.
        from wagtail.coreutils import camelcase_to_underscore

        auto = f"{cls._meta.app_label}/{camelcase_to_underscore(cls.__name__)}.html"
        if cls.template == auto:
            return "phoxtail_cms/pages/page.html"
        return cls.template

    content_panels = Page.content_panels + [
        FieldPanel("body"),
    ]

    promote_panels = [
        MultiFieldPanel(
            [
                FieldPanel("slug"),
                FieldPanel("seo_title"),
                FieldPanel("search_description"),
            ],
            heading=_("For search engines"),
        ),
    ]

    class Meta:
        verbose_name = _("Page")
        verbose_name_plural = _("Pages")


@register_setting(icon="language")
class SiteSetting(ClusterableModel, BaseSiteSetting):
    # Branding
    logo = models.ForeignKey(
        settings.WAGTAILIMAGES_IMAGE_MODEL,
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
        verbose_name=_("Logo"),
        help_text=_("Site logo for light mode."),
    )
    logo_dark = models.ForeignKey(
        settings.WAGTAILIMAGES_IMAGE_MODEL,
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
        verbose_name=_("Logo (Dark)"),
        help_text=_("Site logo for dark mode."),
    )
    favicon = models.ForeignKey(
        settings.WAGTAILIMAGES_IMAGE_MODEL,
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
        verbose_name=_("Favicon"),
        help_text=_("Browser favicon for light mode."),
    )
    favicon_dark = models.ForeignKey(
        settings.WAGTAILIMAGES_IMAGE_MODEL,
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
        verbose_name=_("Favicon (Dark)"),
        help_text=_("Browser favicon for dark mode."),
    )

    # Open Graph
    og_image = models.ForeignKey(
        settings.WAGTAILIMAGES_IMAGE_MODEL,
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
        verbose_name=_("Open Graph Image"),
        help_text=_("Image displayed when sharing on social media in light mode. Recommended size: 1200x630px"),
    )
    og_image_dark = models.ForeignKey(
        settings.WAGTAILIMAGES_IMAGE_MODEL,
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
        verbose_name=_("Open Graph Image (Dark)"),
        help_text=_("Image displayed when sharing on social media in dark mode. Recommended size: 1200x630px"),
    )

    # Admin Branding
    logo_admin = models.ForeignKey(
        settings.WAGTAILIMAGES_IMAGE_MODEL,
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
        verbose_name=_("Admin Logo"),
        help_text=_("Used as the main logo in the admin interface (light mode)."),
    )
    logo_admin_dark = models.ForeignKey(
        settings.WAGTAILIMAGES_IMAGE_MODEL,
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
        verbose_name=_("Admin Logo (Dark)"),
        help_text=_("Used as the main logo in the admin interface (dark mode)."),
    )
    symbol_admin = models.ForeignKey(
        settings.WAGTAILIMAGES_IMAGE_MODEL,
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
        verbose_name=_("Admin Symbol"),
        help_text=_("Displayed as the small icon in admin areas like the sidebar (light mode)."),
    )
    symbol_admin_dark = models.ForeignKey(
        settings.WAGTAILIMAGES_IMAGE_MODEL,
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
        verbose_name=_("Admin Symbol (Dark)"),
        help_text=_("Displayed as the small icon in admin areas like the sidebar (dark mode)."),
    )

    # Theming
    font = models.ForeignKey(
        "phoxtail_design.FontFamily",
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
        help_text=_("Select a font for the site."),
        verbose_name=_("font"),
    )

    # App: the site as installed on a phone or computer (phoxtail.cms.pwa).
    pwa_name = models.CharField(
        max_length=255,
        blank=True,
        verbose_name=_("app name"),
        help_text=_("Shown with the app's icon and in its window. Defaults to the site name."),
    )
    pwa_short_name = models.CharField(
        max_length=255,
        blank=True,
        verbose_name=_("app short name"),
        help_text=_("Used where the name does not fit, such as under a phone icon. Defaults to the app name."),
    )
    pwa_start_page = models.ForeignKey(
        "wagtailcore.Page",
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
        verbose_name=_("app start page"),
        help_text=_("The page the app opens on. Defaults to the home page."),
    )
    pwa_start_internal_link = models.ForeignKey(
        "phoxtail_core.InternalLink",
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
        verbose_name=_("app start link"),
        help_text=_("Opens the app on a screen that is not a page, such as the dashboard. Use this or a start page."),
    )
    pwa_icon = models.ForeignKey(
        settings.WAGTAILIMAGES_IMAGE_MODEL,
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
        verbose_name=_("app icon"),
        help_text=_(
            "Square, at least 512 pixels, not SVG. The site can be installed as an app once this is set. "
            "Some devices show transparent areas as black."
        ),
    )
    pwa_icon_maskable = models.ForeignKey(
        settings.WAGTAILIMAGES_IMAGE_MODEL,
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
        verbose_name=_("app icon (maskable)"),
        help_text=_(
            "Optional. For devices that crop icons to their own shape: fill the whole square, "
            "and keep the logo inside the middle 80%."
        ),
    )
    # Colors name a palette role and a shade, as the site's CSS does, so a
    # palette swapped in on the Theme tab reaches the app too.
    pwa_theme_role = models.ForeignKey(
        "phoxtail_design.PaletteRole",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
        verbose_name=_("app theme role"),
        help_text=_(
            "The bars around the app, such as the status bar and the window's title bar, "
            "take this role's palette on this site. Left to the browser when empty, or when the Theme tab "
            "gives this role no palette."
        ),
    )
    pwa_theme_shade = models.PositiveSmallIntegerField(
        choices=[(shade, str(shade)) for shade in SHADES],
        null=True,
        blank=True,
        verbose_name=_("app theme shade"),
    )
    pwa_background_role = models.ForeignKey(
        "phoxtail_design.PaletteRole",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
        verbose_name=_("app background role"),
        help_text=_(
            "The screen shown while the app opens takes this role's palette on this site. "
            "Usually white when empty, or when the Theme tab gives this role no palette: set it for a dark site."
        ),
    )
    pwa_background_shade = models.PositiveSmallIntegerField(
        choices=[(shade, str(shade)) for shade in SHADES],
        null=True,
        blank=True,
        verbose_name=_("app background shade"),
    )

    edit_handler = TabbedInterface(
        [
            ObjectList(
                [
                    MultiFieldPanel(
                        [
                            FieldPanel("logo"),
                            FieldPanel("logo_dark"),
                        ],
                        heading=_("Logo"),
                    ),
                    MultiFieldPanel(
                        [
                            FieldPanel("favicon"),
                            FieldPanel("favicon_dark"),
                        ],
                        heading=_("Favicon"),
                        help_text=_("Favicons are small icons displayed in browser tabs and bookmarks."),
                    ),
                ],
                heading=_("Branding"),
            ),
            ObjectList(
                [
                    MultiFieldPanel(
                        [
                            FieldPanel("og_image"),
                            FieldPanel("og_image_dark"),
                        ],
                        heading=_("Open Graph"),
                        help_text=_(
                            "Open Graph images are displayed when your site is shared on social media platforms."
                        ),
                    ),
                ],
                heading=_("Social"),
            ),
            ObjectList(
                [
                    MultiFieldPanel(
                        [
                            FieldPanel("logo_admin"),
                            FieldPanel("logo_admin_dark"),
                            FieldPanel("symbol_admin"),
                            FieldPanel("symbol_admin_dark"),
                        ],
                        heading=_("Admin Branding"),
                    ),
                ],
                heading=pgettext_lazy("admin area", "Admin"),
            ),
            ObjectList(
                [
                    InlinePanel(
                        "fonts",
                        label=_("Font"),
                        heading=_("Typography"),
                        help_text=_("Assign fonts to semantic roles (e.g. heading, body, mono)."),
                    ),
                    InlinePanel(
                        "palettes",
                        label=_("Palette"),
                        heading=_("Color Palettes"),
                        help_text=_("Assign palettes to semantic roles (e.g. surface, primary, accent)."),
                    ),
                ],
                heading=_("Theme"),
            ),
            ObjectList(
                [
                    MultiFieldPanel(
                        [
                            FieldPanel("pwa_name"),
                            FieldPanel("pwa_short_name"),
                        ],
                        heading=_("Name"),
                    ),
                    MultiFieldPanel(
                        [
                            FieldPanel("pwa_start_page"),
                            FieldPanel("pwa_start_internal_link"),
                        ],
                        heading=_("Start"),
                    ),
                    MultiFieldPanel(
                        [
                            FieldPanel("pwa_icon"),
                            FieldPanel("pwa_icon_maskable"),
                        ],
                        heading=_("Icon"),
                    ),
                    MultiFieldPanel(
                        [
                            FieldPanel("pwa_theme_role"),
                            FieldPanel("pwa_theme_shade"),
                            FieldPanel("pwa_background_role"),
                            FieldPanel("pwa_background_shade"),
                        ],
                        heading=_("Colors"),
                    ),
                ],
                heading=_("App"),
            ),
        ]
    )

    def clean(self):
        super().clean()
        errors = {}
        if self.pwa_start_page_id and self.pwa_start_internal_link_id:
            errors["pwa_start_internal_link"] = _("Choose a start page or a start link, not both.")
        page = self._chosen("pwa_start_page")
        if page is not None and not pwa.on_site(page, self.site):
            errors["pwa_start_page"] = _("Choose a page of this site.")
        for field in ("pwa_icon", "pwa_icon_maskable"):
            image = self._chosen(field)
            if image is not None and (problem := pwa.icon_problem(image)):
                errors[field] = problem
        for role, shade in pwa.COLOR_FIELDS.values():
            if getattr(self, f"{role}_id") and getattr(self, shade) is None:
                errors[shade] = _("Choose a shade for the role.")
            elif getattr(self, shade) is not None and not getattr(self, f"{role}_id"):
                errors[role] = _("Choose a role for the shade.")
        if errors:
            raise ValidationError(errors)

    def _chosen(self, field):
        """The row a foreign key names, or ``None``; a missing row is clean_fields' to report."""
        try:
            return getattr(self, field)
        except ObjectDoesNotExist:
            return None

    # Both are written into a <style> on every page: each value in them is
    # escaped where it is built (phoxtail.design.css), so neither contains "<".
    @property
    def css_variables(self):
        """Generate CSS custom properties for all configured design tokens."""
        css = []
        for sp in self.palettes.select_related("palette", "role").all():
            css.append(sp.get_css_variables())
        for sf in self.fonts.select_related("font_family", "role").all():
            css.append(sf.get_css_variables())
        return mark_safe("\n".join(css))

    @property
    def font_face_declarations(self):
        """Generate @font-face declarations for configured fonts."""
        declarations = []
        for sf in self.fonts.select_related("font_family").all():
            declarations.append(sf.font_family.get_css_font_face_all())
        return mark_safe("\n".join(declarations))

    class Meta:
        verbose_name = pgettext_lazy("website", "Site")
        constraints = [
            models.CheckConstraint(
                condition=models.Q(pwa_start_page__isnull=True) | models.Q(pwa_start_internal_link__isnull=True),
                name="one_sitesetting_pwa_start",
            ),
            models.CheckConstraint(
                condition=models.Q(pwa_theme_role__isnull=True, pwa_theme_shade__isnull=True)
                | models.Q(pwa_theme_role__isnull=False, pwa_theme_shade__isnull=False),
                name="both_sitesetting_pwa_theme",
            ),
            models.CheckConstraint(
                condition=models.Q(pwa_background_role__isnull=True, pwa_background_shade__isnull=True)
                | models.Q(pwa_background_role__isnull=False, pwa_background_shade__isnull=False),
                name="both_sitesetting_pwa_background",
            ),
        ]


class SiteSettingFont(Orderable, models.Model):
    """Links a FontFamily to a SiteSetting with a semantic role."""

    config = ParentalKey(SiteSetting, on_delete=models.CASCADE, related_name="fonts", verbose_name=_("config"))
    font_family = models.ForeignKey(
        "phoxtail_design.FontFamily", on_delete=models.CASCADE, related_name="+", verbose_name=_("font family")
    )
    role = models.ForeignKey(
        "phoxtail_design.FontRole",
        on_delete=models.PROTECT,
        related_name="+",
        help_text=_("Semantic role this font serves (e.g., heading, body)."),
        verbose_name=_("role"),
    )

    class Meta(Orderable.Meta):
        verbose_name = _("site font")
        verbose_name_plural = _("site fonts")
        constraints = [
            models.UniqueConstraint(
                fields=["config", "role"],
                name="unique_sitesetting_font_role",
            )
        ]

    def __str__(self):
        return f"{self.font_family} ({self.role.name})"

    def get_css_variables(self):
        """Generate CSS variables using the role identifier as namespace."""
        identifier = self.role.identifier
        css = [f"--font-{design_css.name(identifier)}: {self.font_family.get_css_font_family()};"]
        css.append(self.font_family.get_weight_variables(identifier))
        return "\n".join(css)


class SiteSettingPalette(Orderable, models.Model):
    """Links a Palette to a SiteSetting with a semantic role."""

    config = ParentalKey(SiteSetting, on_delete=models.CASCADE, related_name="palettes", verbose_name=_("config"))
    palette = models.ForeignKey(
        "phoxtail_design.Palette", on_delete=models.CASCADE, related_name="+", verbose_name=_("palette")
    )
    role = models.ForeignKey(
        "phoxtail_design.PaletteRole",
        on_delete=models.PROTECT,
        related_name="+",
        help_text=_("Semantic role this palette serves (e.g., surface, primary, accent)."),
        verbose_name=_("role"),
    )

    class Meta(Orderable.Meta):
        verbose_name = _("site palette")
        verbose_name_plural = _("site palettes")
        constraints = [
            models.UniqueConstraint(
                fields=["config", "role"],
                name="unique_sitesetting_role",
            )
        ]

    def __str__(self):
        return f"{self.palette} ({self.role.name})"

    def get_css_variables(self):
        """Generate CSS variables using the role identifier as namespace."""
        return self.palette.get_css_variables(self.role.identifier)
