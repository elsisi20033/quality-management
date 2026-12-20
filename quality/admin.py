from django.contrib import admin

from django.utils.html import format_html

from .models import Branch, Evaluation, EvaluationLine, Item, ItemScope, LinePhoto


@admin.register(Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display = ["order", "name", "type", "active"]
    list_display_links = ["name"]
    list_editable = ["order", "type", "active"]
    list_filter = ["type", "active"]
    search_fields = ["name"]


class ScopeInline(admin.TabularInline):
    model = ItemScope
    extra = 0


@admin.register(Item)
class ItemAdmin(admin.ModelAdmin):
    list_display = ["order", "section", "name", "types", "active"]
    list_display_links = ["name"]
    list_editable = ["order", "active"]
    list_filter = ["section", "scopes__location_type", "active"]
    search_fields = ["name", "section"]
    inlines = [ScopeInline]

    @admin.display(description="يظهر في")
    def types(self, obj):
        return "، ".join(f"{s.get_location_type_display()} ({s.max_score.normalize()})" for s in obj.scopes.all())


class LineInline(admin.TabularInline):
    model = EvaluationLine
    extra = 0
    fields = ["section", "item_name", "max_score", "rating", "note"]
    readonly_fields = ["section", "item_name", "max_score"]


@admin.register(Evaluation)
class EvaluationAdmin(admin.ModelAdmin):
    list_display = ["date", "branch", "percent", "created_by"]
    list_filter = ["branch", "date"]
    date_hierarchy = "date"
    inlines = [LineInline]

    @admin.display(description="النسبة %")
    def percent(self, obj):
        return obj.totals()[2]


@admin.register(LinePhoto)
class LinePhotoAdmin(admin.ModelAdmin):
    list_display = ["preview", "line_info", "kb", "original_kb", "created_at"]
    list_filter = ["line__evaluation__branch", "created_at"]
    readonly_fields = ["preview", "width", "height", "size_bytes", "original_bytes"]

    @admin.display(description="الصورة")
    def preview(self, obj):
        return format_html('<img src="{}" style="height:60px;border-radius:6px">', obj.image.url) if obj.image else ""

    @admin.display(description="التقييم / البند")
    def line_info(self, obj):
        return f"{obj.line.evaluation} — {obj.line.item_name}"

    @admin.display(description="الحجم KB")
    def kb(self, obj):
        return round(obj.size_bytes / 1024)

    @admin.display(description="الأصلي KB")
    def original_kb(self, obj):
        return round(obj.original_bytes / 1024)
