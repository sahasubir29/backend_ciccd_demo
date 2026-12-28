from django.contrib.auth import authenticate

from .base import BaseAuthProvider


class LocalAuthProvider(BaseAuthProvider):

    def authenticate(self, data):

        username = data.get('username')
        password = data.get('password')

        user = authenticate(
            username=username,
            password=password
        )

        if not user:
            return None

        return user