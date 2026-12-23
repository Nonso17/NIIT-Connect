from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Message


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
class AdminAndStudentMessagingTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="admin_user",
            email="admin@niit.edu",
            first_name="Admin",
            last_name="User",
            password="Password123!",
            is_staff=True,
        )
        self.student = User.objects.create_user(
            username="student_user",
            email="student@niit.edu",
            first_name="Ada",
            last_name="Lovelace",
            password="Password123!",
            is_staff=False,
        )
        self.alumnus = User.objects.create_user(
            username="alumnus_user",
            email="alumnus@niit.edu",
            first_name="Grace",
            last_name="Hopper",
            password="Password123!",
            is_staff=False,
        )

    def test_unauthenticated_user_redirected_from_chats(self):
        resp = self.client.get(reverse("chat_inbox"))
        self.assertEqual(resp.status_code, 302)

    def test_admin_can_initiate_and_exchange_messages_with_student(self):
        self.client.login(username="admin_user", password="Password123!")

        # Admin sees student and alumnus in inbox
        inbox_resp = self.client.get(reverse("chat_inbox"))
        self.assertEqual(inbox_resp.status_code, 200)
        self.assertContains(inbox_resp, "Ada Lovelace")
        self.assertContains(inbox_resp, "Grace Hopper")

        # Admin sends a message to student
        send_resp = self.client.post(
            reverse("chat_room", args=[self.student.id]),
            {"content": "Hello Ada, please check your portal."},
        )
        self.assertEqual(send_resp.status_code, 302)

        msg = Message.objects.get(sender=self.admin, receiver=self.student)
        self.assertFalse(msg.is_read)

        # Student logs in and sees unread badge count = 1
        self.client.login(username="student_user", password="Password123!")
        student_inbox = self.client.get(reverse("chat_inbox"))
        self.assertEqual(student_inbox.status_code, 200)
        self.assertEqual(student_inbox.context["total_unread"], 1)
        self.assertEqual(student_inbox.context["unread_messages_count"], 1)

        # Student opens chat room -> message marked as read
        room_resp = self.client.get(reverse("chat_room", args=[self.admin.id]))
        self.assertEqual(room_resp.status_code, 200)
        msg.refresh_from_db()
        self.assertTrue(msg.is_read)

        # Student replies to admin
        self.client.post(
            reverse("chat_room", args=[self.admin.id]),
            {"content": "Thank you, I have checked it!"},
        )

        # Admin checks admin dashboard -> sees conversation and unread count = 1
        self.client.login(username="admin_user", password="Password123!")
        admin_resp = self.client.get(reverse("admin_panel"))
        self.assertEqual(admin_resp.status_code, 200)
        self.assertEqual(admin_resp.context["unread_messages_count"], 1)
        self.assertContains(admin_resp, "Ada Lovelace")
        self.assertContains(admin_resp, "Thank you, I have checked it!")

        # Admin fetches messages -> unread reply marked as read
        fetch_resp = self.client.get(reverse("fetch_messages", args=[self.student.id]))
        self.assertEqual(fetch_resp.status_code, 200)
        data = fetch_resp.json()
        self.assertEqual(len(data), 2)
        self.assertEqual(data[0]["sender_name"], "Admin User")
        self.assertEqual(data[1]["sender_name"], "Ada Lovelace")

        # Unread count is now 0
        admin_resp_after = self.client.get(reverse("admin_panel"))
        self.assertEqual(admin_resp_after.context["unread_messages_count"], 0)

    def test_conversation_isolation_and_edit_delete_authorization(self):
        # Private message between admin and student
        private_msg = Message.objects.create(
            sender=self.admin,
            receiver=self.student,
            content="Confidential admin-student note",
        )

        # Alumnus cannot see admin<->student messages when fetching messages with student
        self.client.login(username="alumnus_user", password="Password123!")
        fetch_resp = self.client.get(reverse("fetch_messages", args=[self.student.id]))
        self.assertEqual(fetch_resp.status_code, 200)
        self.assertEqual(fetch_resp.json(), [])

        # Alumnus cannot edit or delete admin's message
        edit_resp = self.client.post(
            reverse("edit_message", args=[private_msg.id]),
            {"content": "Hacked"},
        )
        self.assertEqual(edit_resp.status_code, 403)

        del_resp = self.client.post(reverse("delete_message", args=[private_msg.id]))
        self.assertEqual(del_resp.status_code, 403)
        self.assertTrue(Message.objects.filter(id=private_msg.id).exists())

    def test_student_to_student_messaging_still_works(self):
        self.client.login(username="student_user", password="Password123!")
        self.client.post(
            reverse("chat_room", args=[self.alumnus.id]),
            {"content": "Hi Grace!"},
        )
        msg = Message.objects.get(sender=self.student, receiver=self.alumnus)

        # Sender can edit
        edit_resp = self.client.post(
            reverse("edit_message", args=[msg.id]),
            {"content": "Hi Grace, updated!"},
        )
        self.assertEqual(edit_resp.status_code, 200)
        msg.refresh_from_db()
        self.assertEqual(msg.content, "Hi Grace, updated!")
        self.assertTrue(msg.edited)

        # Sender can delete
        del_resp = self.client.post(reverse("delete_message", args=[msg.id]))
        self.assertEqual(del_resp.status_code, 200)
        self.assertFalse(Message.objects.filter(id=msg.id).exists())
