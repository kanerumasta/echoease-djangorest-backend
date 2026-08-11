from django.contrib import admin
from .models import Notification
class NotificationAdmin(admin.ModelAdmin):
    list_display=['public_id','user','notification_type','booking', 'is_read']
    list_display_links = ['public_id','user','notification_type','booking', 'is_read']
    readonly_fields = [field.name for field in Notification._meta.fields]

admin.site.register(Notification, NotificationAdmin)
