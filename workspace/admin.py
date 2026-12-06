from django.contrib import admin

from .models import Activity, Membership, Organization, Project, ProjectAccess

admin.site.register([Organization, Membership, Project, ProjectAccess])


@admin.register(Activity)
class ActivityAdmin(admin.ModelAdmin):
    list_display = ["created_at", "organization", "actor", "action"]
    readonly_fields = ["created_at", "organization", "actor", "action"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
