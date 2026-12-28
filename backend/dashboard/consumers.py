from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from .services import get_dashboard_summary_for_user


class DashboardConsumer(AsyncJsonWebsocketConsumer):

    async def connect(self):
        self.user = self.scope.get("user")

        # ------------------------------------------
        # Authentication check
        # ------------------------------------------
        if not self.user or self.user.is_anonymous:
            await self.close(code=4001)
            return

        # ------------------------------------------
        # Determine role-based WebSocket group
        # ------------------------------------------
        self.group_name = await self.get_user_group()

        if not self.group_name:
            await self.close(code=4003)
            return

        # Debug
        print(
            f"Dashboard WebSocket user={self.user.id}, "
            f"username={self.user.username}, "
            f"role={await self.get_user_role()}, "
            f"group={self.group_name}"
        )

        # ------------------------------------------
        # Join role-specific group
        # ------------------------------------------
        await self.channel_layer.group_add(
            self.group_name,
            self.channel_name
        )

        await self.accept()

        # ------------------------------------------
        # Send initial dashboard data
        # ------------------------------------------
        await self.send_json({
            "type": "dashboard_connected",
            "message": "Connected to dashboard WebSocket",
            "role": await self.get_user_role(),
            "summary": await self.get_summary(),
        })

    async def disconnect(self, close_code):

        group_name = getattr(
            self,
            "group_name",
            None
        )

        if group_name:
            await self.channel_layer.group_discard(
                group_name,
                self.channel_name
            )

    async def receive_json(self, content, **kwargs):

        action = content.get("action")

        if action in {"ping", "heartbeat"}:

            await self.send_json({
                "type": "pong"
            })

            return

        if action in {"refresh", "get_summary"}:

            await self.send_json({
                "type": "dashboard_summary",
                "role": await self.get_user_role(),
                "summary": await self.get_summary(),
            })

            return

        await self.send_json({
            "type": "error",
            "message": (
                "Unsupported action. "
                "Use ping, refresh, or get_summary."
            ),
        })

    async def dashboard_update(self, event):

        await self.send_json({
            "type": "dashboard_update",
            "event": event.get("event"),
            "message": event.get(
                "message",
                "Dashboard updated"
            ),
            "role": await self.get_user_role(),
            "summary": await self.get_summary(),
        })

    # ==========================================
    # ROLE / GROUP
    # ==========================================

    @database_sync_to_async
    def get_user_role(self):

        if not self.user or self.user.is_anonymous:
            return None

        role = getattr(
            self.user,
            "role",
            None
        )

        if not role:
            return None

        return str(
            role.name
        ).strip().lower()

    @database_sync_to_async
    def get_user_group(self):

        if not self.user or self.user.is_anonymous:
            return None

        role = getattr(
            self.user,
            "role",
            None
        )

        if not role:
            return None

        role_name = str(
            role.name
        ).strip().lower()

        # --------------------------------------
        # ADMIN / SUPERADMIN
        # --------------------------------------
        if role_name in {
            "admin",
            "superadmin"
        }:
            return "dashboard_admin"

        # --------------------------------------
        # AUDITOR
        # --------------------------------------
        if role_name == "auditor":
            return (
                f"dashboard_auditor_{self.user.id}"
            )

        # --------------------------------------
        # AUDITEE / USER
        # --------------------------------------
        if role_name == "user" or "auditee":
            return (
                f"dashboard_auditee_{self.user.id}"
            )

        return None

    # ==========================================
    # DASHBOARD SUMMARY
    # ==========================================

    @database_sync_to_async
    def get_summary(self):

        return get_dashboard_summary_for_user(
            self.user
        )