from django.urls import path

from notifications.views import NotificationListView, NotificationPreferenceView, NotificationReadView

urlpatterns = [
    path("notifications/", NotificationListView.as_view(), name="notification-list"),
    path("notification-preferences/", NotificationPreferenceView.as_view(), name="notification-preferences"),
    path("notifications/<uuid:pk>/read/", NotificationReadView.as_view(), name="notification-read"),
]
