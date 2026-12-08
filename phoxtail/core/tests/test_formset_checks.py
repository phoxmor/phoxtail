"""The system check reads every template's `{% formset %}` calls at startup."""

from django.conf import settings
from django.test import override_settings

from phoxtail.core.checks import tag_calls

LOAD = "{% load phoxtail_core_tags %}\n"
ROW = 'row_template="testapp/book_row.html"'


def test_a_correct_call_passes(site_template):
    source = LOAD + f'{{% formset books {ROW} title=_("Books") icon="layers" row_title=_("Book") add_label=add %}}'

    assert site_template(source) == []


def test_a_misspelled_option_is_reported_with_its_place(site_template):
    [(id, msg)] = site_template(LOAD + f'\n{{% formset books {ROW} row_titel="Book" %}}')

    assert id == "phoxtail_core.E004"
    assert "page.html, line 3" in msg
    assert "got row_titel" in msg


def test_a_missing_row_title_is_reported(site_template):
    """The page calls no {% field %}: the check reads it all the same."""
    [(id, msg)] = site_template(LOAD + f"{{% formset books {ROW} %}}")

    assert id == "phoxtail_core.E004"
    assert "needs row_title" in msg


def test_an_empty_row_template_is_reported(site_template):
    [(_, msg)] = site_template(LOAD + '{% formset books row_template="" row_title="Book" %}')

    assert "needs row_template" in msg


def test_a_row_template_that_does_not_load_is_reported(site_template):
    [(id, msg)] = site_template(LOAD + '{% formset books row_template="testapp/bok_row.html" row_title="Book" %}')

    assert id == "phoxtail_core.E004"
    assert "there is no row template 'testapp/bok_row.html'" in msg


def test_a_project_row_template_names_the_renderer_that_loads_it(tmp_path):
    """Django's default form renderer reads only the apps' folders."""
    (tmp_path / "row.html").write_text("")
    (tmp_path / "page.html").write_text(LOAD + '{% formset books row_template="row.html" row_title="Book" %}')

    with override_settings(TEMPLATES=[{**settings.TEMPLATES[0], "DIRS": [tmp_path]}]):
        [error] = tag_calls(None)

    assert error.id == "phoxtail_core.E004"
    assert "TemplatesSetting" in error.hint


@override_settings(FORM_RENDERER="django.forms.renderers.TemplatesSetting")
def test_a_renderer_that_reads_the_project_folders_gets_no_hint(tmp_path):
    (tmp_path / "page.html").write_text(LOAD + '{% formset books row_template="rwo.html" row_title="Book" %}')

    with override_settings(TEMPLATES=[{**settings.TEMPLATES[0], "DIRS": [tmp_path]}]):
        [error] = tag_calls(None)

    assert "there is no row template 'rwo.html'" in error.msg
    assert error.hint is None


@override_settings(FORM_RENDERER="django.forms.renderers.TemplatesSetting")
def test_a_row_template_that_does_not_compile_is_reported(site_template, tmp_path):
    """Reported as an error, not a traceback that stops every other check."""
    (tmp_path / "broken_row.html").write_text("{% if %}")

    [(id, msg)] = site_template(LOAD + '{% formset books row_template="broken_row.html" row_title="Book" %}')

    assert id == "phoxtail_core.E004"
    assert "the row template 'broken_row.html'" in msg


def test_values_held_in_variables_are_left_to_the_draw(site_template):
    assert site_template(LOAD + "{% formset books row_template=row row_title=title|upper %}") == []


def test_the_formset_given_by_keyword_is_not_an_option(site_template):
    assert site_template(LOAD + f'{{% formset formset=books {ROW} row_title="Book" %}}') == []
