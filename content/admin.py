from django.contrib import admin
from unfold.admin import ModelAdmin, StackedInline

from .models import (
    ConsentRevision,
    ContentPage,
    SiteSettings,
    SiteLink,
)


@admin.register(ContentPage)
class ContentPageAdmin(ModelAdmin):
    list_display = ("page_name", "title", "updated_at")
    search_fields = ("title", "body", "seo_title", "seo_description")
    readonly_fields = ("key", "created_at", "updated_at")
    ordering = ("key",)
    fieldsets = (
        ("Страница", {"fields": ("key", "title", "created_at", "updated_at")}),
        ("Для поисковых систем", {"fields": ("seo_title", "seo_description"), "classes": ("tab",)}),
    )

    @admin.display(description="Страница", ordering="key")
    def page_name(self, obj):
        return obj.get_key_display()

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).exclude(key=ContentPage.Key.CONTACTS)

    def get_fieldsets(self, request, obj=None):
        if obj and obj.key != ContentPage.Key.PRIVACY:
            description = (
                "Этот текст отображается в разделе «О компании» на главной странице."
                if obj.key == ContentPage.Key.HOME else "Введите текст для этой страницы."
            )
            return (
                ("Содержимое страницы", {
                    "fields": ("body",),
                    "description": description + " Переносы строк и абзацы сохраняются.",
                }),
                ("Заголовок и поиск", {
                    "fields": ("title", "seo_title", "seo_description"),
                    "classes": ("collapse",),
                }),
            )
        return super().get_fieldsets(request, obj)

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        if obj and obj.key == ContentPage.Key.PRIVACY:
            if "title" in form.base_fields:
                form.base_fields["title"].help_text = "Текст политики берётся из Markdown и редактируется разработчиком после юридической проверки."
            if "seo_title" in form.base_fields:
                form.base_fields["seo_title"].help_text = "Можно изменить заголовок страницы; сам юридический текст здесь не редактируется."
        return form


class SingletonAdmin(ModelAdmin):
    field_help_texts = {}

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).filter(pk=1)

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        for name, help_text in self.field_help_texts.items():
            if name in form.base_fields:
                form.base_fields[name].help_text = help_text
        return form


class SiteLinkInline(StackedInline):
    model = SiteLink
    fields = ("name", "url", "image")
    extra = 0

    def has_add_permission(self, request, obj=None):
        return request.user.has_perm("content.change_sitesettings")

    def has_change_permission(self, request, obj=None):
        return request.user.has_perm("content.change_sitesettings")

    def has_delete_permission(self, request, obj=None):
        return request.user.has_perm("content.change_sitesettings")

    def has_view_permission(self, request, obj=None):
        return request.user.has_perm("content.view_sitesettings") or self.has_change_permission(request, obj)

    def get_formset(self, request, obj=None, **kwargs):
        formset = super().get_formset(request, obj, **kwargs)
        formset.form.base_fields["url"].help_text = "Пустая ссылка не отображается на сайте. Для внешнего сайта укажите полный адрес https://…"
        formset.form.base_fields["image"].help_text = "Необязательный логотип: PNG, WebP или JPEG. Без изображения показывается название."
        return formset


@admin.register(SiteSettings)
class SiteSettingsAdmin(SingletonAdmin):
    inlines = (SiteLinkInline,)
    field_help_texts = {
        "opening_hours": "Переносы строк сохраняются. Пустое поле не показывает график.",
        "footer_notice": "Пустое поле скрывает дополнительную подпись.",
    }
    fieldsets = (
        ("Контакты", {"fields": ("phone_primary", "email", "address", "opening_hours")}),
        ("Подвал сайта", {"fields": ("footer_notice",)}),
    )


@admin.register(ConsentRevision)
class ConsentRevisionAdmin(ModelAdmin):
    list_display = ("revision_id", "registered_at", "sha256")
    search_fields = ("revision_id", "sha256")
    readonly_fields = tuple(field.name for field in ConsentRevision._meta.fields)
    fields = readonly_fields
    ordering = ("-registered_at", "-pk")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and request.user.has_perm("content.view_consentrevision")

    def has_delete_permission(self, request, obj=None):
        return False
