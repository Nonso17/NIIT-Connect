from django.contrib.auth.models import User
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver
from .models import StudentProfile


@receiver(post_save, sender=User)
def create_profile(sender, instance, created, **kwargs):
    if kwargs.get("raw"):
        return
    if created:
        StudentProfile.objects.get_or_create(user=instance)


@receiver(post_save, sender=User)
def save_profile(sender, instance, **kwargs):
    if kwargs.get("raw"):
        return
    # safer check (prevents attribute errors in edge cases)
    if hasattr(instance, "studentprofile"):
        instance.studentprofile.save()


@receiver(pre_save, sender=StudentProfile)
def delete_replaced_profile_picture(sender, instance, **kwargs):
    """Remove the previous profile picture from storage when replaced or cleared."""
    if not instance.pk:
        return
    try:
        old = StudentProfile.objects.get(pk=instance.pk)
    except StudentProfile.DoesNotExist:
        return
    old_file = old.profile_picture
    new_file = instance.profile_picture
    if old_file and old_file.name and (not new_file or old_file.name != new_file.name):
        old_file.storage.delete(old_file.name)


@receiver(post_delete, sender=StudentProfile)
def delete_profile_picture_on_delete(sender, instance, **kwargs):
    """Remove profile picture from storage when the StudentProfile is deleted."""
    if instance.profile_picture and instance.profile_picture.name:
        instance.profile_picture.storage.delete(instance.profile_picture.name)
