from .public_categories import SMOKED_CATEGORY_SLUG, public_categories, public_smoking_categories


def navigation_categories(request):
    """Expose the top-level sections with public products."""
    categories = getattr(request, "navigation_categories", None)
    if categories is None:
        if request.path_info.startswith("/admin/") or request.path_info == "/sitemap.xml":
            return {}
        categories = public_categories(top_level=True)
    return {
        "navigation_categories": categories,
        "smoked_category_slug": SMOKED_CATEGORY_SLUG,
        "smoking_navigation_categories": public_smoking_categories(),
    }
