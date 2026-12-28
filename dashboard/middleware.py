from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from rest_framework_simplejwt.tokens import AccessToken


@database_sync_to_async
def get_user_from_token(token):
    try:
        validated_token = AccessToken(token)

        user_id = validated_token["user_id"]

        User = get_user_model()

        user = User.objects.get(
            id=user_id,
            is_active=True
        )

        print(
            f"[WS AUTH] SUCCESS | "
            f"user_id={user.id} | "
            f"username={user.username} | "
            f"role={user.role.name if user.role else None}"
        )

        return user

    except Exception as e:
        print(
            f"[WS AUTH] FAILED | "
            f"{type(e).__name__}: {e}"
        )

        return AnonymousUser()


class JwtAuthMiddleware:

    def __init__(self, app):
        self.app = app

    async def __call__(
        self,
        scope,
        receive,
        send
    ):

        token = (
            self.get_token_from_query(scope)
            or self.get_token_from_headers(scope)
        )

        print(
            "[WS AUTH] Token received:",
            bool(token)
        )

        if token:

            scope["user"] = (
                await get_user_from_token(token)
            )

        else:

            print(
                "[WS AUTH] No token received"
            )

            scope["user"] = AnonymousUser()

        print(
            "[WS AUTH] Authenticated user:",
            scope["user"]
        )

        return await self.app(
            scope,
            receive,
            send
        )

    def get_token_from_query(self, scope):

        query_string = (
            scope.get(
                "query_string",
                b""
            ).decode()
        )

        query_params = parse_qs(
            query_string
        )

        token = query_params.get(
            "token",
            [None]
        )[0]

        return (
            token.strip()
            if token
            else None
        )

    def get_token_from_headers(self, scope):

        headers = dict(
            scope.get(
                "headers",
                []
            )
        )

        auth_header = headers.get(
            b"authorization"
        )

        if not auth_header:
            return None

        try:

            auth_type, token = (
                auth_header
                .decode()
                .split(" ", 1)
            )

        except ValueError:

            return None

        if auth_type.lower() != "bearer":
            return None

        return token.strip()