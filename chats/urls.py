from django.urls import path
from . import views

urlpatterns = [
    path("", views.inbox, name="chat_inbox"),
    path("<int:user_id>/", views.chat_room, name="chat_room"),
    path("messages/<int:user_id>/", views.fetch_messages, name="fetch_messages"),
    path("voice/<int:user_id>/", views.send_voice_message, name="send_voice_message"),
    path(
        "voice/file/<int:message_id>/",
        views.voice_message_audio,
        name="voice_message_audio",
    ),
    # NEW
    path("delete/<int:message_id>/", views.delete_message, name="delete_message"),
    path("edit/<int:message_id>/", views.edit_message, name="edit_message"),
]
