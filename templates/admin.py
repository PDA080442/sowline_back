from django.contrib import admin

from templates.models import (
    ImportTemplate,
    LookupEntry,
    LookupTable,
    TemplateFieldMapping,
    TemplateRule,
    TemplateVersion,
)


class TemplateFieldMappingInline(admin.TabularInline):
    model = TemplateFieldMapping
    extra = 0


class TemplateRuleInline(admin.TabularInline):
    model = TemplateRule
    extra = 0
    fk_name = "version"


class TemplateVersionInline(admin.TabularInline):
    model = TemplateVersion
    extra = 0
    fields = ("version_number", "status", "note", "published_at", "created_at")
    readonly_fields = ("created_at",)
    show_change_link = True


@admin.register(ImportTemplate)
class ImportTemplateAdmin(admin.ModelAdmin):
    list_display = ("name", "workspace", "jira_connection", "is_active", "updated_at")
    list_filter = ("is_active", "source_type")
    search_fields = ("name",)
    readonly_fields = ("id", "created_at", "updated_at", "created_by")
    inlines = [TemplateVersionInline]


@admin.register(TemplateVersion)
class TemplateVersionAdmin(admin.ModelAdmin):
    list_display = ("template", "version_number", "status", "published_at")
    list_filter = ("status",)
    readonly_fields = ("id", "created_at", "updated_at")
    inlines = [TemplateRuleInline]


class LookupEntryInline(admin.TabularInline):
    model = LookupEntry
    extra = 0


@admin.register(LookupTable)
class LookupTableAdmin(admin.ModelAdmin):
    list_display = ("name", "workspace", "is_active", "updated_at")
    list_filter = ("is_active",)
    search_fields = ("name",)
    inlines = [LookupEntryInline]


@admin.register(TemplateRule)
class TemplateRuleAdmin(admin.ModelAdmin):
    list_display = ("name", "version", "position", "issue_type_name")
    inlines = [TemplateFieldMappingInline]
