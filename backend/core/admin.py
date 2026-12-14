from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from . import models

admin.site.register(models.User, UserAdmin)
admin.site.register(
    [
        models.Outlet,
        models.Product,
        models.Quest,
        models.ShelfAudit,
        models.AuditItem,
        models.MpesaTransaction,
        models.RewardClaim,
    ]
)
