from django.contrib import admin
from .models import Conversation, ConversationBlock, ConversationState, Message, WebSocketTicket

class CustomAdminModel (admin.ModelAdmin):
    list_display = ['pk','created_at']
    list_display_links = ['pk','created_at']
    ordering = ['created_at']

class MessageAdminModel(admin.ModelAdmin):
    list_display = ['public_id','created_at', 'author','kind', 'is_read']
    list_display_links = ['public_id','created_at']
    ordering = ['-created_at']
    readonly_fields = [field.name for field in Message._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

class ConversationAdmin(admin.ModelAdmin):
    list_display = ('pk','get_participants')

    def get_participants(self, obj):
        return ' AND '.join([participant.email for participant in obj.participants.all()])

    get_participants.short_description = "Participants"


admin.site.register(Conversation, ConversationAdmin)
admin.site.register(Message, MessageAdminModel)
admin.site.register(ConversationBlock)
admin.site.register(ConversationState)
admin.site.register(WebSocketTicket)
