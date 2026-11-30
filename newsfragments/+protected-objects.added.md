`phoxtail.core.deletion.protected_objects()` lists the rows that would make
Django refuse a delete, without deleting anything, so a delete can be refused
cleanly before it is tried.
