from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer


def notify_dashboard_update(
    event,
    message="Dashboard updated",
    users=None,
):
    channel_layer = get_channel_layer()

    if channel_layer is None or not users:
        return

    sent_groups = set()

    for user in users:
        if not user or not user.is_active:
            continue

        role = (
            user.role.name.lower()
            if user.role
            else None
        )

        if role in {"admin", "superadmin"}:
            group_name = "dashboard_admin"

        elif role == "auditor":
            group_name = f"dashboard_auditor_{user.id}"

        elif role == "user":
            group_name = f"dashboard_auditee_{user.id}"

        else:
            continue

        if group_name in sent_groups:
            continue

        sent_groups.add(group_name)

        async_to_sync(
            channel_layer.group_send
        )(
            group_name,
            {
                "type": "dashboard.update",
                "event": event,
                "message": message,
            },
        )