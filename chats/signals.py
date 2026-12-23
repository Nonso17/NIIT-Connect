from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import Message


@receiver(post_delete, sender=Message)
def delete_voice_message_audio_on_delete(sender, instance, **kwargs):
    """Remove voice message audio file from storage when a Message is deleted."""
    if instance.audio and instance.audio.name:
        instance.audio.storage.delete(instance.audio.name)
