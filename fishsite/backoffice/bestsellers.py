from django import forms
from django.contrib import admin, messages
from django.contrib.admin.models import CHANGE, LogEntry
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from catalog.models import Product


class BestsellerForm(forms.Form):
    product = forms.ModelChoiceField(label="Товар", queryset=Product.objects.none(), empty_label="Выберите товар")


@require_http_methods(["GET", "POST"])
def homepage_bestsellers(request):
    can_edit = request.user.has_perm("content.change_homepagerecommendation")
    if not can_edit and (request.method == "POST" or not request.user.has_perm("content.view_homepagerecommendation")):
        raise PermissionDenied

    selected = Product.objects.homepage_bestsellers()
    available = Product.objects.published().exclude(pk__in=selected.values("pk")).order_by("name", "pk")
    form = BestsellerForm()
    form.fields["product"].queryset = available
    if request.method == "POST":
        action = request.POST.get("action")
        if action not in ("add", "remove"):
            return HttpResponseBadRequest("Неизвестное действие.")
        adding = action == "add"
        with transaction.atomic():
            form = BestsellerForm(request.POST)
            choices = available if adding else selected
            form.fields["product"].queryset = choices.select_for_update(of=("self",))
            if form.is_valid():
                product = form.cleaned_data["product"]
                Product.objects.filter(pk=product.pk).update(homepage_bestseller=adding)
                message = "Товар добавлен в хиты продаж." if adding else "Товар убран из хитов продаж."
                LogEntry.objects.log_actions(request.user.pk, [product], CHANGE, message)
                messages.success(request, message)
                return redirect("admin:content_homepagerecommendation_changelist")
        form.fields["product"].queryset = available

    return render(request, "admin/content/homepage_recommendations.html", {
        **admin.site.each_context(request),
        "title": "Хиты продаж",
        "selected": list(selected),
        "form": form,
        "can_edit": can_edit,
    })
