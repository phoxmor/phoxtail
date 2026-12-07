"""``/api/streams/v1/variants`` — BlockVariant endpoints.

Endpoints:
- ``GET    /``                  — list, optional ``?block=``/``?collection=`` filters
- ``GET    /{variant_id}``      — detail by numeric PK, sets ETag header
- ``PUT    /{variant_id}``      — update by numeric PK, requires ``If-Match``
"""

from __future__ import annotations

from django.db import IntegrityError, transaction
from django.http import HttpRequest, HttpResponse
from ninja import Query
from ninja.errors import HttpError
from wagtail.images import get_image_model

from phoxtail.api.auth import guarded
from phoxtail.api.pagination import Router
from phoxtail.api.search import narrow_by_search
from phoxtail.streams.api.v1._helpers import (
    build_variant_envelope,
    etag_matches,
    resolve_variant_by_pk,
    variant_etag,
)
from phoxtail.streams.api.v1.schemas import (
    Error,
    PushPayload,
    PushResponse,
    Variant,
    VariantCreate,
    VariantSummary,
    VariantUpdate,
)
from phoxtail.streams.models import Block, BlockVariant, VariantCollection

router = Router()


def _identifier_taken(
    block: Block, collection: VariantCollection | None, identifier: str, exclude_pk: int | None = None
) -> bool:
    """Whether another variant of ``block`` in ``collection`` has ``identifier``."""
    return (
        BlockVariant.objects.filter(block=block, collection=collection, identifier=identifier)
        .exclude(pk=exclude_pk)
        .exists()
    )


def _identifier_taken_detail(block: Block, collection: VariantCollection | None, identifier: str) -> str:
    if collection is not None:
        return (
            f"Variant '{identifier}' already exists for block '{block.identifier}' "
            f"in collection '{collection.identifier}'."
        )
    return f"Variant '{identifier}' already exists for block '{block.identifier}'."


def _demote_default(block: Block, keep_pk: int | None = None) -> None:
    """Take the default from ``block``'s current default variant, so another can have it."""
    BlockVariant.objects.filter(block=block, is_default=True).exclude(pk=keep_pk).update(is_default=False)


def _default_taken_detail(block: Block) -> str:
    return f"Another variant became the default for block '{block.identifier}'. Re-fetch and retry."


# Defined before /{variant_id}/ endpoints so Django's URL resolver matches
# /push/ first — Ninja uses string-type path converters, so {variant_id}
# would otherwise capture the literal "push" and return 405.
@router.post(
    "/push/",
    response={200: PushResponse, 400: Error},
    summary="Receive a pushed BlockVariant from a remote project",
    # Six codenames, because the envelope writes three models and may
    # create or update each: the collection it names, the block it belongs
    # to, and the variant itself. guarded() requires all of them, which is
    # the honest reading — the endpoint can do every one of those things,
    # and which it does depends on a payload no decorator can see.
    #
    # A remote push is not a lesser act than doing it by hand. It arrives
    # with the token of a person on the pushing project, and that person
    # should need here what they would need if they typed it here.
    auth=guarded(
        "phoxtail_streams.add_variantcollection",
        "phoxtail_streams.change_variantcollection",
        "phoxtail_streams.add_block",
        "phoxtail_streams.change_block",
        "phoxtail_streams.add_blockvariant",
        "phoxtail_streams.change_blockvariant",
    ),
)
def push_variant(request: HttpRequest, payload: PushPayload):
    from django.core.exceptions import ValidationError

    from phoxtail.streams.services.sync import apply_variant_envelope

    envelope = payload.install.model_dump(by_alias=True)
    try:
        result = apply_variant_envelope(envelope)
    except ValidationError as exc:
        return 400, Error(detail=" ".join(exc.messages))
    return PushResponse(created=result.created, name=result.variant.name)


@router.get(
    "/",
    response={200: list[VariantSummary]},
    summary="List BlockVariants",
    auth=guarded("phoxtail_streams.view_blockvariant"),
)
def list_variants(
    request: HttpRequest,
    block: str | None = Query(None, description="Filter by block identifier."),
    collection: str | None = Query(None, description="Filter by collection identifier."),
    search: str | None = Query(None, description="Prefix search on variant name and identifier."),
):
    qs = (
        BlockVariant.objects.select_related(
            "block",
            "collection",
            "preview_image_desktop",
            "preview_image_desktop_dark",
            "preview_image_tablet",
            "preview_image_tablet_dark",
            "preview_image_mobile",
            "preview_image_mobile_dark",
        )
        .prefetch_related("block__page_types")
        .all()
    )
    if block:
        qs = qs.filter(block__identifier=block)
    if collection:
        qs = qs.filter(collection__identifier=collection)
    if search:
        qs = narrow_by_search(qs, search)
    return qs


@router.post(
    "/",
    response={201: Variant, 400: Error, 404: Error, 409: Error},
    summary="Create a BlockVariant",
    auth=guarded("phoxtail_streams.add_blockvariant"),
)
def create_variant(
    request: HttpRequest,
    response: HttpResponse,
    payload: VariantCreate,
):
    try:
        block = Block.objects.get(pk=payload.block_id)
    except Block.DoesNotExist:
        raise HttpError(404, f"Block {payload.block_id} not found.")

    collection = None
    if payload.collection_id is not None:
        try:
            collection = VariantCollection.objects.get(pk=payload.collection_id)
        except VariantCollection.DoesNotExist:
            raise HttpError(404, f"Collection {payload.collection_id} not found.")

    taken = f"Variant '{payload.identifier}' already exists for block {payload.block_id}."
    if _identifier_taken(block, collection, payload.identifier):
        raise HttpError(409, taken)

    # Another request can take the identifier between the check and the
    # save, or make another variant the default between demoting the old one
    # and the save. The database refuses either, nothing is written, and
    # asking again once the save has rolled back tells the two apart.
    try:
        with transaction.atomic():
            if payload.is_default:
                _demote_default(block)
            v = BlockVariant.objects.create(
                identifier=payload.identifier,
                name=payload.name,
                block=block,
                collection=collection,
                description=payload.description,
                html=payload.html,
                css=payload.css,
                javascript=payload.javascript,
                is_default=payload.is_default,
            )
    except IntegrityError:
        if _identifier_taken(block, collection, payload.identifier):
            raise HttpError(409, taken)
        if payload.is_default:
            raise HttpError(409, _default_taken_detail(block))
        raise
    response["ETag"] = variant_etag(v)
    return 201, v


@router.get(
    "/{variant_id}/",
    response={200: Variant, 404: Error},
    summary="Show a BlockVariant by numeric ID",
    auth=guarded("phoxtail_streams.view_blockvariant"),
)
def get_variant_by_id(
    request: HttpRequest,
    response: HttpResponse,
    variant_id: int,
):
    v = resolve_variant_by_pk(variant_id)
    response["ETag"] = variant_etag(v)
    return v


@router.put(
    "/{variant_id}/",
    response={200: Variant, 404: Error, 409: Error, 412: Error, 428: Error},
    summary="Update a BlockVariant by numeric ID (optimistic concurrency)",
    auth=guarded("phoxtail_streams.change_blockvariant"),
)
def update_variant_by_id(
    request: HttpRequest,
    response: HttpResponse,
    variant_id: int,
    payload: VariantUpdate,
):
    """Update a variant's fields, guarded by ``If-Match``."""
    if_match = request.headers.get("If-Match")
    if not if_match:
        raise HttpError(
            428,
            "If-Match header is required. Send the ETag from your most recent GET of this variant.",
        )

    v = resolve_variant_by_pk(variant_id)
    current = variant_etag(v)
    if not etag_matches(if_match, current):
        raise HttpError(
            412,
            "ETag mismatch: the variant has changed since you last read it. Re-fetch and retry.",
        )

    collection_id_set = "collection_id" in payload.model_fields_set
    new_collection = v.collection
    if collection_id_set:
        if payload.collection_id is None:
            new_collection = None
        else:
            try:
                new_collection = VariantCollection.objects.get(pk=payload.collection_id)
            except VariantCollection.DoesNotExist:
                raise HttpError(404, f"Collection {payload.collection_id} not found.")
        v.collection = new_collection

    new_identifier = payload.identifier if payload.identifier is not None else v.identifier
    if payload.identifier is not None:
        v.identifier = payload.identifier

    # Check uniqueness of (block, collection, identifier) if either changed.
    if payload.identifier is not None or collection_id_set:
        if _identifier_taken(v.block, new_collection, new_identifier, exclude_pk=v.pk):
            raise HttpError(409, _identifier_taken_detail(v.block, new_collection, new_identifier))

    if payload.name is not None:
        v.name = payload.name
    if payload.description is not None:
        v.description = payload.description
    if payload.html is not None:
        v.html = payload.html
    if payload.css is not None:
        v.css = payload.css
    if payload.javascript is not None:
        v.javascript = payload.javascript

    _image_slots = [
        ("preview_image_desktop_id", "preview_image_desktop"),
        ("preview_image_desktop_dark_id", "preview_image_desktop_dark"),
        ("preview_image_tablet_id", "preview_image_tablet"),
        ("preview_image_tablet_dark_id", "preview_image_tablet_dark"),
        ("preview_image_mobile_id", "preview_image_mobile"),
        ("preview_image_mobile_dark_id", "preview_image_mobile_dark"),
    ]
    for payload_field, model_field in _image_slots:
        if payload_field in payload.model_fields_set:
            image_id = getattr(payload, payload_field)
            if image_id is None:
                setattr(v, model_field, None)
            else:
                Image = get_image_model()
                try:
                    setattr(v, model_field, Image.objects.get(pk=image_id))
                except Image.DoesNotExist:
                    raise HttpError(404, f"Image {image_id} not found.")

    # Another request can take the identifier between the check above and
    # the save, or make another variant the default between demoting the old
    # one and the save. The database refuses either, nothing is written, and
    # asking again once the save has rolled back tells the two apart.
    try:
        with transaction.atomic():
            if payload.is_default is True:
                _demote_default(v.block, keep_pk=v.pk)
                v.is_default = True
            elif payload.is_default is False:
                v.is_default = False
            v.save()
    except IntegrityError:
        if _identifier_taken(v.block, new_collection, new_identifier, exclude_pk=v.pk):
            raise HttpError(409, _identifier_taken_detail(v.block, new_collection, new_identifier))
        if payload.is_default is True:
            raise HttpError(409, _default_taken_detail(v.block))
        raise

    response["ETag"] = variant_etag(v)
    return v


@router.delete(
    "/{variant_id}/",
    response={204: None, 404: Error},
    summary="Delete a BlockVariant by numeric ID",
    auth=guarded("phoxtail_streams.delete_blockvariant"),
)
def delete_variant(request: HttpRequest, variant_id: int):
    v = resolve_variant_by_pk(variant_id)
    v.delete()
    return 204, None


@router.get(
    "/{variant_id}/pull/",
    summary="Pull a BlockVariant install payload",
    # A read, and only of the variant: the block and collection travel
    # inside the envelope as fields of it, not as rows the caller could
    # have asked for separately. Naming view_block as well would charge for
    # a door this endpoint never opens.
    auth=guarded("phoxtail_streams.view_blockvariant"),
)
def pull_variant(request: HttpRequest, variant_id: int):
    """Return the full install envelope for cross-project variant sync.

    Consumed by StreamsSyncService.pull() on the pulling project.
    """
    try:
        v = (
            BlockVariant.objects.select_related("block", "collection")
            .prefetch_related("block__page_types")
            .get(pk=variant_id)
        )
    except BlockVariant.DoesNotExist:
        raise HttpError(404, f"Variant {variant_id} not found.")

    return {
        "title": v.name,
        "description": v.description,
        "install": build_variant_envelope(v),
    }
