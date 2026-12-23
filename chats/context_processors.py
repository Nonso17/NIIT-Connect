from .models import Message


def unread_messages_count(request):
    """Provide total unread incoming message count for authenticated users."""
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {"unread_messages_count": 0}

    count = Message.objects.filter(
        receiver=request.user,
        is_read=False,
        is_deleted=False,
    ).count()
    return {"unread_messages_count": count}
