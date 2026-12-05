from django.contrib import admin

from .models import Option, Poll, Vote


class OptionInline(admin.TabularInline):
    model = Option
    extra = 2
    min_num = 2
    max_num = 5
    validate_min = True
    validate_max = True


@admin.register(Poll)
class PollAdmin(admin.ModelAdmin):
    list_display = ("title", "user", "created_at")
    inlines = (OptionInline,)


@admin.register(Option)
class OptionAdmin(admin.ModelAdmin):
    list_display = ("text", "poll")
    list_filter = ("poll",)


@admin.register(Vote)
class VoteAdmin(admin.ModelAdmin):
    list_display = ("option", "user", "created_at")
    list_filter = ("created_at",)
    readonly_fields = ("created_at",)
