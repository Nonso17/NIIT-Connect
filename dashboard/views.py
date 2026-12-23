from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.views.decorators.cache import never_cache
from django.contrib.auth.models import User
from django.db.models import Count, Q
from django.contrib import messages
from django.http import JsonResponse, HttpResponseForbidden
from accounts.models import StudentProfile
from chats.models import Message
from chats.views import build_inbox_conversations
from posts.models import Post
import random
import string


def _is_admin(user):
    return user.is_authenticated and (user.is_staff or user.is_superuser)


@never_cache
@login_required
def dashboard_home(request):
    posts = Post.objects.all().order_by("-created_at")
    return render(request, "dashboard/dashboard.html", {"posts": posts})


@login_required
def admin_panel(request):
    if not _is_admin(request.user):
        return HttpResponseForbidden("You do not have permission to access the admin panel.")

    total_users = User.objects.count()
    active_users = User.objects.filter(is_active=True).count()
    staff_users = User.objects.filter(is_staff=True).count()

    total_programs = (
        StudentProfile.objects.exclude(program__isnull=True)
        .exclude(program="")
        .values("program")
        .distinct()
        .count()
    )
    total_posts = Post.objects.count()
    total_messages = Message.objects.filter(is_deleted=False).count()

    completed_profiles = StudentProfile.objects.filter(profile_completed=True).count()
    profile_completion_rate = (
        round((completed_profiles / total_users) * 100) if total_users else 0
    )

    recent_users = User.objects.select_related("studentprofile").order_by(
        "-date_joined"
    )[:5]
    programs_breakdown = (
        StudentProfile.objects.exclude(program__isnull=True)
        .exclude(program="")
        .values("program")
        .annotate(count=Count("id"))
        .order_by("-count")[:5]
    )
    recent_posts = Post.objects.select_related(
        "user", "user__studentprofile"
    ).order_by("-created_at")[:10]
    recent_conversations = build_inbox_conversations(
        request.user, only_exchanged=True
    )[:5]

    context = {
        "total_users": total_users,
        "active_users": active_users,
        "staff_users": staff_users,
        "total_programs": total_programs,
        "total_posts": total_posts,
        "total_messages": total_messages,
        "profile_completion_rate": profile_completion_rate,
        "recent_users": recent_users,
        "programs_breakdown": programs_breakdown,
        "recent_posts": recent_posts,
        "recent_conversations": recent_conversations,
    }

    return render(request, "dashboard/admin.html", context)


@login_required
def manage_posts(request):
    if not _is_admin(request.user):
        return HttpResponseForbidden("You do not have permission to access the admin panel.")

    search = request.GET.get("search", "").strip()
    posts_qs = Post.objects.select_related("user", "user__studentprofile").order_by(
        "-created_at"
    )

    if search:
        posts_qs = posts_qs.filter(
            Q(content__icontains=search)
            | Q(user__username__icontains=search)
            | Q(user__first_name__icontains=search)
            | Q(user__last_name__icontains=search)
            | Q(user__email__icontains=search)
        )

    return render(
        request,
        "dashboard/manage_posts.html",
        {"posts": posts_qs, "total_posts": Post.objects.count()},
    )


def admin_delete_post(request, post_id):
    if not _is_admin(request.user):
        return JsonResponse(
            {
                "success": False,
                "error": "You do not have permission to delete posts.",
            },
            status=403,
        )

    if request.method not in ("POST", "DELETE"):
        return JsonResponse(
            {"success": False, "error": "Method not allowed."},
            status=405,
        )

    post = Post.objects.filter(id=post_id).first()
    if post is None:
        return JsonResponse(
            {"success": False, "error": "Post not found."},
            status=404,
        )

    post.delete()
    return JsonResponse(
        {
            "success": True,
            "message": "Post deleted successfully.",
            "post_id": post_id,
            "total_posts": Post.objects.count(),
        }
    )


def manage_users(request):
    search = request.GET.get("search", "").strip()

    if search:
        users = User.objects.filter(
            Q(username__icontains=search) | Q(email__icontains=search)
        ).order_by("-date_joined")
    else:
        users = User.objects.all().order_by("-date_joined")

    # FIX: ensure profiles exist
    for user in users:
        StudentProfile.objects.get_or_create(user=user)

    return render(request, "dashboard/manage_users.html", {"users": users})


def delete_user(request, user_id):
    user = User.objects.get(id=user_id)
    user.delete()

    messages.success(request, "User deleted successfully")
    return redirect("/admin-panel/manage/")


def edit_user(request, user_id):
    user = get_object_or_404(User, id=user_id)
    profile, created = StudentProfile.objects.get_or_create(user=user)

    if request.method == "POST":
        user.email = request.POST["email"]
        user.save()

        profile.save()

        messages.success(request, "User updated successfully")
        return redirect("/admin-panel/manage/")

    return render(
        request, "dashboard/edit_user.html", {"user": user, "profile": profile}
    )


def reset_password(request, user_id):
    user = get_object_or_404(User, id=user_id)

    chars = string.ascii_letters + string.digits
    temp_password = "".join(random.choice(chars) for _ in range(8))

    user.set_password(temp_password)
    user.save()

    messages.success(
        request, f"{user.email}'s password reset. New password: {temp_password}"
    )

    return redirect("manage_users")
