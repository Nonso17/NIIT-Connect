from django.contrib.auth.models import User
from django.db import models


class Message(models.Model):
    MESSAGE_TYPE_TEXT = "text"
    MESSAGE_TYPE_VOICE = "voice"
    MESSAGE_TYPE_CHOICES = [
        (MESSAGE_TYPE_TEXT, "Text"),
        (MESSAGE_TYPE_VOICE, "Voice"),
    ]

    sender = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="sent_messages"
    )

    receiver = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="received_messages"
    )

    content = models.TextField(blank=True, default="")
    message_type = models.CharField(
        max_length=10, choices=MESSAGE_TYPE_CHOICES, default=MESSAGE_TYPE_TEXT
    )
    audio = models.FileField(upload_to="voice_messages/", blank=True, null=True)
    audio_duration = models.PositiveIntegerField(blank=True, null=True)

    timestamp = models.DateTimeField(auto_now_add=True)

    edited = models.BooleanField(default=False)
    edited_at = models.DateTimeField(null=True, blank=True)

    is_read = models.BooleanField(default=False)
    is_deleted = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.sender} -> {self.receiver}"
