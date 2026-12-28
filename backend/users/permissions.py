from rest_framework.permissions import (
    BasePermission
)


class BaseRolePermission(BasePermission):

    allowed_role = None

    def has_permission(self, request, view):

        return (

            request.user and

            request.user.is_authenticated and

            request.user.role and

            request.user.role.name.lower()
            == self.allowed_role
        )


class IsAdmin(BaseRolePermission):

    allowed_role = 'admin'


class IsAuditee(BaseRolePermission):

    allowed_role = 'auditee'


class IsAuditor(BaseRolePermission):

    allowed_role = 'auditor'