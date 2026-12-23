import tempfile
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Post


class AdminPostDeletionTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_user(
            username="admin1",
            email="admin@niit.edu",
            password="Password123!",
            is_staff=True,
        )
        self.student_user = User.objects.create_user(
            username="student1",
            email="student@niit.edu",
            password="Password123!",
            is_staff=False,
        )
        self.other_student = User.objects.create_user(
            username="student2",
            email="student2@niit.edu",
            password="Password123!",
            is_staff=False,
        )
        self.post = Post.objects.create(
            user=self.student_user,
            content="Student announcement post",
        )

    def test_unauthenticated_user_cannot_delete_post_via_admin_endpoint(self):
        url = reverse("admin_delete_post", args=[self.post.id])
        response = self.client.post(url)
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Post.objects.filter(id=self.post.id).exists())

    def test_non_admin_user_receives_403_even_for_own_post(self):
        self.client.login(username="student1", password="Password123!")
        url = reverse("admin_delete_post", args=[self.post.id])
        response = self.client.post(url)
        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.json()["success"])
        self.assertTrue(Post.objects.filter(id=self.post.id).exists())

    def test_non_admin_cannot_access_admin_panel_or_manage_posts(self):
        self.client.login(username="student1", password="Password123!")
        self.assertEqual(self.client.get(reverse("admin_panel")).status_code, 403)
        self.assertEqual(self.client.get(reverse("manage_posts")).status_code, 403)

    def test_admin_get_request_returns_405(self):
        self.client.login(username="admin1", password="Password123!")
        url = reverse("admin_delete_post", args=[self.post.id])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 405)
        self.assertTrue(Post.objects.filter(id=self.post.id).exists())

    def test_admin_can_delete_student_post_and_cleanup_media(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(
                STORAGES={
                    "default": {
                        "BACKEND": "django.core.files.storage.FileSystemStorage",
                    },
                    "staticfiles": {
                        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
                    },
                },
                MEDIA_ROOT=tmp_media,
            ):
                image = SimpleUploadedFile(
                    "test_post_img.png",
                    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR",
                    content_type="image/png",
                )
                media_post = Post.objects.create(
                    user=self.student_user,
                    content="Post with image",
                    image=image,
                )
                image_name = media_post.image.name
                storage = media_post.image.storage
                self.assertTrue(storage.exists(image_name))

                self.client.login(username="admin1", password="Password123!")
                url = reverse("admin_delete_post", args=[media_post.id])
                response = self.client.post(url)

                self.assertEqual(response.status_code, 200)
                data = response.json()
                self.assertTrue(data["success"])
                self.assertEqual(data["post_id"], media_post.id)
                self.assertFalse(Post.objects.filter(id=media_post.id).exists())
                self.assertFalse(storage.exists(image_name))

    def test_admin_deleting_nonexistent_post_returns_404(self):
        self.client.login(username="admin1", password="Password123!")
        url = reverse("admin_delete_post", args=[999999])
        response = self.client.post(url)
        self.assertEqual(response.status_code, 404)

    @override_settings(
        STORAGES={
            "default": {
                "BACKEND": "django.core.files.storage.FileSystemStorage",
            },
            "staticfiles": {
                "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
            },
        }
    )
    def test_admin_pages_render_delete_buttons_and_modal(self):
        self.client.login(username="admin1", password="Password123!")

        admin_resp = self.client.get(reverse("admin_panel"))
        self.assertEqual(admin_resp.status_code, 200)
        self.assertContains(admin_resp, "admin-delete-post-btn")
        self.assertContains(admin_resp, "adminDeletePostModal")

        manage_resp = self.client.get(reverse("manage_posts"))
        self.assertEqual(manage_resp.status_code, 200)
        self.assertContains(manage_resp, "admin-delete-post-btn")
        self.assertContains(manage_resp, "adminDeletePostModal")

    def test_existing_user_own_post_delete_still_works(self):
        self.client.login(username="other_nonexistent", password="x")
        self.client.login(username="student2", password="Password123!")
        forbidden_resp = self.client.post(reverse("delete_post", args=[self.post.id]))
        self.assertEqual(forbidden_resp.status_code, 403)

        self.client.login(username="student1", password="Password123!")
        ok_resp = self.client.post(reverse("delete_post", args=[self.post.id]))
        self.assertEqual(ok_resp.status_code, 200)
        self.assertFalse(Post.objects.filter(id=self.post.id).exists())
