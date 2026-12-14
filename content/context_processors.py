from urllib.parse import urlsplit

from django.urls import reverse
from django.utils.functional import SimpleLazyObject

from .models import SiteLink, SiteSettings


PLACEHOLDER_DOMAINS = ("example.com", "example.org", "example.net")
CANONICAL_ROUTES = frozenset({
    "home",
    "inquiries:wholesale",
    "content:about",
    "content:fish_guide",
    "content:delivery",
    "content:contacts",
    "catalog:category",
})


def seo_context(request):
    match = request.resolver_match
    if match is None or match.view_name not in CANONICAL_ROUTES:
        return {}
    path = reverse(match.view_name, args=match.args, kwargs=match.kwargs)
    return {"canonical_url": request.build_absolute_uri(path)}


def _public_site_links():
    links = []
    for link in SiteLink.objects.filter(settings_id=1).exclude(url=""):
        try:
            host = (urlsplit(link.url).hostname or "").rstrip(".")
        except ValueError:
            continue
        if host and not any(host == domain or host.endswith("." + domain) for domain in PLACEHOLDER_DOMAINS):
            links.append(link)
    return links


def site_settings_context(request):
    return {
        "site_settings": SiteSettings.objects.filter(pk=1).first(),
        "site_links": SimpleLazyObject(_public_site_links),
    }
