"""Approved product identities from docs/moysklad/MoySklad-catalog-review.md."""

from uuid import UUID

from integrations.models import MoySkladProduct


# Only these five sizes share a storefront card. Names and article codes can change.
_EEL = UUID("db98e0de-56b7-11f1-0a80-04f5001cebf8")
CONSOLIDATED_SIZES = {
    UUID("c3727dd8-56b7-11f1-0a80-1948001e10bd"): _EEL,
    UUID("32e322b0-a1f1-11f1-0a80-0cd10022173b"): _EEL,
    UUID("f35b460d-56b7-11f1-0a80-08cf001c7e38"): _EEL,
    UUID("724eddc6-9663-11f1-0a80-0cb0001e5570"): UUID("250755b5-9665-11f1-0a80-0cb0001e92e0"),  # корюшка
    UUID("0ffa90ba-b354-11f1-0a80-1163001418e4"): UUID("72208bdb-adf3-11f1-0a80-0d36001bb1a6"),  # окунь
}


def consolidated_product_id(product_id):
    products = MoySkladProduct.objects.filter(entity_type="product")
    source = products.filter(product_id=product_id).values("account_id", "external_id").first()
    if not source or source["external_id"] not in CONSOLIDATED_SIZES:
        return None
    return products.filter(
        account_id=source["account_id"], external_id=CONSOLIDATED_SIZES[source["external_id"]],
    ).values_list("product_id", flat=True).first()
