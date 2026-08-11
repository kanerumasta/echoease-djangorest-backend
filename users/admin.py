from django.contrib import admin
from .models import (
    UserAccount,
    Profile,
    BusinessBoost
)

class ProfileAdmin(admin.ModelAdmin):
    list_display=('pk','__str__','gender','phone','province','municipality','brgy','street','zipcode' )
    list_display_links = ('pk', '__str__')

class UserAccountAdmin(admin.ModelAdmin):
    list_display = (
        'pk', '__str__', 'email', 'role', 'is_active', 'is_staff', 'is_suspended'
    )
    list_display_links = ('__str__',)
    list_filter = ('role', 'is_active', 'is_staff', 'is_suspended', 'is_deactivated')
    search_fields = ('email', 'first_name', 'last_name', 'public_id')
    readonly_fields = ('public_id', 'last_login', 'joined', 'modified')
    exclude = (
        'password',
        'doc_image1', 'doc_image2', 'doc_image3', 'doc_image4', 'doc_image5',
        'business_permit', 'government_id', 'government_id_back',
    )
    actions = ['suspend','unsuspend']

    def suspend(self, request,queryset):
        queryset.filter(is_superuser=False).update(is_suspended=True)

    def unsuspend(self, request, queryset):
        queryset.update(is_suspended=False)

admin.site.register(Profile,ProfileAdmin)
admin.site.register(UserAccount, UserAccountAdmin)
admin.site.register(BusinessBoost)
