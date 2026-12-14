from django.contrib import admin

from imports.models import ImportJob, ImportRow, ImportValidationError, PublishPlanItem


class ImportRowInline(admin.TabularInline):
    model = ImportRow
    extra = 0


@admin.register(ImportJob)
class ImportJobAdmin(admin.ModelAdmin):
    list_display = ("kind", "status", "stage", "template", "workspace", "created_at")
    list_filter = ("kind", "status")
    readonly_fields = ("id", "created_at", "updated_at")
    inlines = [ImportRowInline]


@admin.register(PublishPlanItem)
class PublishPlanItemAdmin(admin.ModelAdmin):
    list_display = ("job", "action", "status", "issue_type_name", "local_key", "sort_order")


@admin.register(ImportValidationError)
class ImportValidationErrorAdmin(admin.ModelAdmin):
    list_display = ("job", "severity", "code", "field")
