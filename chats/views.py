from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db.models import Q
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Message


def _get_display_name(user):
    full_name = f"{user.first_name} {user.last_name}".strip()
    if full_name:
        return full_name
    profile = getattr(user, "studentprofile", None)
    if profile and profile.full_name:
        return profile.full_name
    return user.username


def _get_avatar_url(user):
    profile = getattr(user, "studentprofile", None)
    if profile and profile.profile_picture:
        return profile.profile_picture.url
    return None


def _conversation_filter(user_a, user_b):
    return Q(sender=user_a, receiver=user_b) | Q(sender=user_b, receiver=user_a)


def build_inbox_conversations(current_user, only_exchanged=False):
    """Return sorted conversation summaries with unread counts for current_user."""
    users = (
        User.objects.exclude(id=current_user.id)
        .select_related("studentprofile")
        .order_by("first_name", "username")
    )

    conversations = []
    for other_user in users:
        thread_qs = Message.objects.filter(
            _conversation_filter(current_user, other_user),
            is_deleted=False,
        )
        last_message = thread_qs.order_by("-timestamp").first()
        if only_exchanged and last_message is None:
            continue

        unread_count = Message.objects.filter(
            sender=other_user,
            receiver=current_user,
            is_read=False,
            is_deleted=False,
        ).count()

        conversations.append(
            {
                "user": other_user,
                "display_name": _get_display_name(other_user),
                "avatar_url": _get_avatar_url(other_user),
                "last_message": last_message,
                "unread_count": unread_count,
            }
        )

    epoch = timezone.now().replace(year=1970, month=1, day=1)
    conversations.sort(
        key=lambda item: item["last_message"].timestamp if item["last_message"] else epoch,
        reverse=True,
    )
    return conversations


# ----------------------------
# CHAT ROOM
# ----------------------------
@login_required
def chat_room(request, user_id):
    other_user = get_object_or_404(
        User.objects.select_related("studentprofile"),
        id=user_id,
    )

    if other_user == request.user:
        return HttpResponseBadRequest("You cannot start a conversation with yourself.")

    if request.method == "POST":
        content = (request.POST.get("content") or "").strip()

        if content:
            msg = Message.objects.create(
                sender=request.user,
                receiver=other_user,
                content=content,
            )
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse(
                    {
                        "success": True,
                        "message": {
                            "id": msg.id,
                            "sender": msg.sender.username,
                            "sender_name": _get_display_name(msg.sender),
                            "sender_avatar": _get_avatar_url(msg.sender),
                            "content": msg.content,
                            "time": msg.timestamp.strftime("%H:%M"),
                            "edited": msg.edited,
                            "is_read": msg.is_read,
                        },
                    }
                )

        return redirect("chat_room", user_id=other_user.id)

    # Mark incoming messages from other_user as read when opening the conversation
    Message.objects.filter(
        sender=other_user,
        receiver=request.user,
        is_read=False,
        is_deleted=False,
    ).update(is_read=True)

    messages = (
        Message.objects.filter(
            _conversation_filter(request.user, other_user),
            is_deleted=False,
        )
        .select_related("sender", "sender__studentprofile")
        .order_by("timestamp")
    )

    return render(
        request,
        "chats/chat_room.html",
        {
            "other_user": other_user,
            "other_display_name": _get_display_name(other_user),
            "messages": messages,
        },
    )


# ----------------------------
# DELETE MESSAGE (ONLY OWNER)
# ----------------------------
@login_required
@require_POST
def delete_message(request, message_id):
    message = get_object_or_404(Message, id=message_id)

    if message.sender != request.user:
        return JsonResponse({"error": "Not allowed"}, status=403)

    message.delete()

    return JsonResponse({"id": message_id})


# ----------------------------
# EDIT MESSAGE (ONLY OWNER)
# ----------------------------
@login_required
@require_POST
def edit_message(request, message_id):
    message = get_object_or_404(Message, id=message_id)

    if message.sender != request.user:
        return JsonResponse({"error": "Not allowed"}, status=403)

    new_content = (request.POST.get("content") or "").strip()
    if not new_content:
        return JsonResponse({"error": "Message content cannot be empty"}, status=400)

    message.content = new_content
    message.edited = True
    message.edited_at = timezone.now()
    message.save()

    return JsonResponse(
        {"id": message.id, "content": message.content, "edited": message.edited}
    )


# ----------------------------
# INBOX
# ----------------------------
@login_required
def inbox(request):
    inbox_users = build_inbox_conversations(request.user, only_exchanged=False)
    total_unread = sum(item["unread_count"] for item in inbox_users)

    return render(
        request,
        "chats/inbox.html",
        {
            "inbox_users": inbox_users,
            "total_unread": total_unread,
        },
    )


# ----------------------------
# FETCH MESSAGES (AJAX)
# ----------------------------
@login_required
def fetch_messages(request, user_id):
    other_user = get_object_or_404(
        User.objects.select_related("studentprofile"),
        id=user_id,
    )

    if other_user == request.user:
        return JsonResponse({"error": "Invalid conversation"}, status=400)

    # Mark incoming unread messages as read when the recipient fetches the thread
    Message.objects.filter(
        sender=other_user,
        receiver=request.user,
        is_read=False,
        is_deleted=False,
    ).update(is_read=True)

    messages = (
        Message.objects.filter(
            _conversation_filter(request.user, other_user),
            is_deleted=False,
        )
        .select_related("sender", "sender__studentprofile")
        .order_by("timestamp")
    )

    data = [
        {
            "id": m.id,
            "sender": m.sender.username,
            "sender_name": _get_display_name(m.sender),
            "sender_avatar": _get_avatar_url(m.sender),
            "content": m.content,
            "time": m.timestamp.strftime("%H:%M"),
            "edited": m.edited,
            "is_read": m.is_read,
        }
        for m in messages
    ]

    return JsonResponse(data, safe=False)
