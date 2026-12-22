from django.db.models.signals import post_delete, pre_save
from django.dispatch import receiver

from .models import Post


@receiver(pre_save, sender=Post)
def delete_replaced_post_image(sender, instance, **kwargs):
    """Remove the previous post image from storage when replaced or cleared."""
    if not instance.pk:
        return
    try:
        old = Post.objects.get(pk=instance.pk)
    except Post.DoesNotExist:
        return
    old_file = old.image
    new_file = instance.image
    if old_file and old_file.name and (not new_file or old_file.name != new_file.name):
        old_file.storage.delete(old_file.name)


@receiver(post_delete, sender=Post)
def delete_post_image_on_delete(sender, instance, **kwargs):
    """Remove post image from storage when a Post is deleted."""
    if instance.image and instance.image.name:
        instance.image.storage.delete(instance.image.name)
