A `{% formset %}` tag draws a Django formset as inline rows: one card, each row
under its numbered label with a Remove button named after its row (for example
"Remove: Book 2", so a screen reader tells the rows apart), and Add at the
card's foot. Rows are added and removed in the page, and one Save posts them
all. Add follows the formset's `max_num` (`max_num=0` for rows nobody adds to),
Remove its `min_num` and delete box. A removal the app refuses
(`phoxtail.core.formsets.refuse_removal`) brings its row back with the error. A
formset with `can_order` is refused until rows draw ordering. A system check
(`phoxtail_core.E004`) reports at startup a `{% formset %}` call with an
unknown option, without `row_template` or `row_title`, or with a row template
that does not load.
