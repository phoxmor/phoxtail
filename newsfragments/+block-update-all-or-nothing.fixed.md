Updating a block through the streams API with a page type that does not exist
no longer saves the other changes in the same request: the update is refused
as a whole, and the block stays as it was.
