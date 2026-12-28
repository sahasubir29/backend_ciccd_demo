from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny

from .models import Role


class RoleListView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        roles = Role.objects.exclude(
            name__iexact='Admin'
        ).order_by('id').values(
            'id',
            'name'
        )

        return Response(list(roles), status=200)