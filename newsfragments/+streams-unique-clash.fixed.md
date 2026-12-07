Creating or updating a block category or a variant, and updating a variant
collection, through the streams API now answers 409 when another request takes
the same slug, identifier or name at the same moment, instead of a server error.
When two requests make different variants of a block its default at once, the
later one gets the same answer.
