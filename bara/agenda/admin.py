from django.contrib import admin

from .models import Event


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("date", "start_time", "end_time", "user", "description")
    list_filter = ("date",)
    search_fields = ("description", "user__username")
