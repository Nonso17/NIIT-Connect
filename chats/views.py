import logging
import mimetypes
import os

from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db.models import Q
from django.http import (
    Http404,
    HttpResponse,
    HttpResponseBadRequest,
    HttpResponseForbidden,
    JsonResponse,
)
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Message

logger = logging.getLogger(__name__)

MAX_VOICE_FILE_SIZE = 10 * 1024 * 1024  # 10 MB

ALLOWED_AUDIO_MIME_TYPES = {
    "audio/webm",
    "video/webm",
    "audio/ogg",
    "application/ogg",
    "audio/mp4",
    "audio/m4a",
    "audio/x-m4a",
    "audio/mpeg",
    "audio/mp3",
    "audio/wav",
    "audio/x-wav",
    "audio/wave",
    "audio/aac",
    "audio/opus",
}

ALLOWED_AUDIO_EXTENSIONS = {
    ".webm",
    ".ogg",
    ".opus",
    ".mp4",
    ".m4a",
    ".mp3",
    ".wav",
    ".aac",
}

AUDIO_MIME_ALIASES = {
    "video/webm": "audio/webm",
    "audio/opus": "audio/ogg",
    "application/ogg": "audio/ogg",
    "audio/mp3": "audio/mpeg",
    "audio/m4a": "audio/x-m4a",
    "audio/x-wav": "audio/wav",
    "audio/wave": "audio/wav",
}


def _normalize_audio_content_type(raw_content_type):
    base = (raw_content_type or "").split(";")[0].strip().lower()
    return AUDIO_MIME_ALIASES.get(base, base)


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


def _serialize_message(m):
    return {
        "id": m.id,
        "sender": m.sender.username,
        "sender_name": _get_display_name(m.sender),
        "sender_avatar": _get_avatar_url(m.sender),
        "content": m.content or "",
        "message_type": m.message_type,
        "audio_url": reverse("voice_message_audio", args=[m.id]) if m.audio else None,
        "audio_duration": m.audio_duration,
        "time": m.timestamp.strftime("%H:%M"),
        "edited": m.edited,
        "is_read": m.is_read,
    }


def _validate_audio_upload(uploaded_file):
    if not uploaded_file:
        return "No audio file provided."

    if uploaded_file.size == 0:
        return "Uploaded audio file is empty."

    if uploaded_file.size > MAX_VOICE_FILE_SIZE:
        return "Audio file is too large (maximum size is 10 MB)."

    raw_ct = (getattr(uploaded_file, "content_type", "") or "").split(";")[0].strip().lower()
    _, ext = os.path.splitext((uploaded_file.name or "").lower())

    if raw_ct and raw_ct not in ALLOWED_AUDIO_MIME_TYPES:
        return f"Unsupported audio format: {raw_ct}."

    if ext and ext not in ALLOWED_AUDIO_EXTENSIONS:
        return f"Unsupported audio file extension: {ext}."

    if not raw_ct and not ext:
        return "Could not determine audio file format."

    return None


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
                message_type=Message.MESSAGE_TYPE_TEXT,
            )
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"success": True, "message": _serialize_message(msg)})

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
# SEND VOICE MESSAGE
# ----------------------------
@login_required
@require_POST
def send_voice_message(request, user_id):
    other_user = get_object_or_404(
        User.objects.select_related("studentprofile"),
        id=user_id,
    )

    if other_user == request.user:
        return JsonResponse(
            {"success": False, "error": "You cannot send a voice message to yourself."},
            status=400,
        )

    audio_file = request.FILES.get("audio")
    validation_error = _validate_audio_upload(audio_file)
    if validation_error:
        return JsonResponse({"success": False, "error": validation_error}, status=400)

    # Normalize MIME type (e.g. strip ';codecs=opus') so cloud storage accepts it
    normalized_ct = _normalize_audio_content_type(getattr(audio_file, "content_type", ""))
    if normalized_ct:
        audio_file.content_type = normalized_ct

    duration = None
    raw_duration = request.POST.get("duration")
    if raw_duration is not None and str(raw_duration).strip() != "":
        try:
            parsed = int(float(raw_duration))
            if parsed >= 0:
                duration = parsed
        except (ValueError, TypeError):
            duration = None

    try:
        msg = Message.objects.create(
            sender=request.user,
            receiver=other_user,
            content="",
            message_type=Message.MESSAGE_TYPE_VOICE,
            audio=audio_file,
            audio_duration=duration,
        )
    except Exception:
        logger.exception("Failed to save voice message for sender=%s receiver=%s", request.user.id, other_user.id)
        return JsonResponse(
            {"success": False, "error": "Failed to store voice message audio. Please try again."},
            status=500,
        )

    return JsonResponse({"success": True, "message": _serialize_message(msg)}, status=201)


# ----------------------------
# STREAM VOICE MESSAGE AUDIO (PARTICIPANTS ONLY)
# ----------------------------
@login_required
def voice_message_audio(request, message_id):
    message = get_object_or_404(Message, id=message_id, is_deleted=False)

    if request.user not in (message.sender, message.receiver):
        return HttpResponseForbidden("You do not have permission to access this voice message.")

    if not message.audio or not message.audio.name:
        raise Http404("Voice message audio not found.")

    guessed_type, _ = mimetypes.guess_type(message.audio.name)
    content_type = guessed_type or "audio/webm"

    try:
        with message.audio.open("rb") as audio_handle:
            audio_bytes = audio_handle.read()
    except FileNotFoundError:
        raise Http404("Voice message audio file not found.")

    response = HttpResponse(audio_bytes, content_type=content_type)
    response["Content-Length"] = len(audio_bytes)
    response["Accept-Ranges"] = "bytes"
    return response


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
# EDIT MESSAGE (ONLY OWNER, TEXT ONLY)
# ----------------------------
@login_required
@require_POST
def edit_message(request, message_id):
    message = get_object_or_404(Message, id=message_id)

    if message.sender != request.user:
        return JsonResponse({"error": "Not allowed"}, status=403)

    if message.message_type == Message.MESSAGE_TYPE_VOICE:
        return JsonResponse({"error": "Voice messages cannot be edited"}, status=400)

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

    data = [_serialize_message(m) for m in messages]

    return JsonResponse(data, safe=False)
