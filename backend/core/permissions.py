from rest_framework.permissions import BasePermission

from .models import User


class IsManager(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        return isinstance(user, User) and user.is_authenticated and user.role == User.Role.MANAGER
