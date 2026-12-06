"""``/api/streams/v1/blocks`` — Block endpoints."""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import HttpRequest, HttpResponse
from ninja import Query
from ninja.errors import HttpError

from phoxtail.api.auth import guarded
from phoxtail.api.pagination import Router
from phoxtail.api.search import narrow_by_search
from phoxtail.streams.api.v1._helpers import (
    block_etag,
    etag_matches,
    resolve_block_by_pk,
    resolve_page_types,
)
from phoxtail.streams.api.v1.schemas import (
    Block,
    BlockCreate,
    BlockSummary,
    BlockUpdate,
    Error,
)
from phoxtail.streams.models import Block as BlockModel

router = Router()


@router.get(
    "/",
    response={200: list[BlockSummary]},
    summary="List Blocks",
    auth=guarded("phoxtail_streams.view_block"),
)
def list_blocks(
    request: HttpRequest,
    search: str | None = Query(None, description="Prefix search on block name and identifier."),
):
    qs = BlockModel.objects.annotate(variant_count=Count("variants", distinct=True)).order_by("group", "name")
    if search:
        qs = narrow_by_search(qs, search)
    return qs


@router.get(
    "/{block_id}/",
    response={200: Block, 404: Error},
    summary="Show a Block by numeric ID",
    auth=guarded("phoxtail_streams.view_block"),
)
def get_block_by_id(request: HttpRequest, response: HttpResponse, block_id: int):
    b = resolve_block_by_pk(block_id)
    response["ETag"] = block_etag(b)
    return b


@router.patch(
    "/{block_id}/",
    response={200: Block, 400: Error, 404: Error, 409: Error, 412: Error, 428: Error},
    summary="Update a Block by numeric ID",
    auth=guarded("phoxtail_streams.change_block"),
)
def update_block_by_id(
    request: HttpRequest,
    response: HttpResponse,
    block_id: int,
    payload: BlockUpdate,
):
    if_match = request.headers.get("If-Match")
    if not if_match:
        raise HttpError(
            428,
            "If-Match header is required. Send the ETag from your most recent GET of this block.",
        )

    b = resolve_block_by_pk(block_id)
    current = block_etag(b)

    if not etag_matches(if_match, current):
        raise HttpError(
            412,
            "ETag mismatch: the block has changed since you last read it. Re-fetch and retry.",
        )

    if payload.identifier is not None:
        if BlockModel.objects.filter(identifier=payload.identifier).exclude(pk=b.pk).exists():
            raise HttpError(
                409,
                f"A block with identifier '{payload.identifier}' already exists.",
            )
        b.identifier = payload.identifier
    if payload.name is not None:
        if BlockModel.objects.filter(name=payload.name).exclude(pk=b.pk).exists():
            raise HttpError(
                409,
                f"A block with name '{payload.name}' already exists.",
            )
        b.name = payload.name
    if payload.description is not None:
        b.description = payload.description
    if payload.icon is not None:
        b.icon = payload.icon
    if payload.group is not None:
        b.group = payload.group
    if payload.is_shared is not None:
        b.is_shared = payload.is_shared
    if payload.site_slot is not None:
        b.site_slot = payload.site_slot
    if payload.slot_order is not None:
        b.slot_order = payload.slot_order
    if payload.render_in_preview is not None:
        b.render_in_preview = payload.render_in_preview
    if payload.block_schema is not None:
        b.schema = payload.block_schema
    if payload.sort_order is not None:
        b.sort_order = payload.sort_order

    try:
        b.full_clean()
    except ValidationError as exc:
        detail = _format_validation_error(exc)
        raise HttpError(400, detail)

    page_types = resolve_page_types(payload.page_types) if payload.page_types is not None else None

    with transaction.atomic():
        try:
            b.save()
        except IntegrityError:
            raise HttpError(409, "A block with this identifier or name already exists.")
        if page_types is not None:
            b.page_types.set(page_types)

    b = resolve_block_by_pk(block_id)
    response["ETag"] = block_etag(b)
    return b


@router.post(
    "/",
    response={201: Block, 400: Error, 409: Error},
    summary="Create a Block",
    auth=guarded("phoxtail_streams.add_block"),
)
def create_block(request: HttpRequest, response: HttpResponse, payload: BlockCreate):
    if BlockModel.objects.filter(Q(identifier=payload.identifier) | Q(name=payload.name)).exists():
        raise HttpError(409, "A block with this identifier or name already exists.")

    b = BlockModel(
        identifier=payload.identifier,
        name=payload.name,
        description=payload.description,
        icon=payload.icon,
        group=payload.group,
        is_shared=payload.is_shared,
        site_slot=payload.site_slot,
        slot_order=payload.slot_order,
        render_in_preview=payload.render_in_preview,
        schema=payload.block_schema,
        sort_order=payload.sort_order,
    )

    try:
        b.full_clean()
    except ValidationError as exc:
        detail = _format_validation_error(exc)
        raise HttpError(400, detail)

    with transaction.atomic():
        try:
            b.save()
        except IntegrityError:
            raise HttpError(409, "A block with this identifier or name already exists.")

        if payload.page_types:
            b.page_types.set(resolve_page_types(payload.page_types))

    b = resolve_block_by_pk(b.pk)
    response["ETag"] = block_etag(b)
    return 201, b


@router.delete(
    "/{block_id}/",
    response={204: None, 404: Error},
    summary="Delete a Block by numeric ID",
    auth=guarded("phoxtail_streams.delete_block"),
)
def delete_block(request: HttpRequest, block_id: int):
    b = resolve_block_by_pk(block_id)
    b.delete()
    return 204, None


def _format_validation_error(exc: ValidationError) -> str:
    """Extract a human-readable string from a Django ``ValidationError``."""
    if hasattr(exc, "message_dict"):
        return "; ".join(
            f"{k}: {', '.join(v)}" if isinstance(v, list) else f"{k}: {v}" for k, v in exc.message_dict.items()
        )
    return "; ".join(exc.messages) if hasattr(exc, "messages") else str(exc)
