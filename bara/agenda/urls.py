from django.contrib.auth import views as auth_views
from django.urls import path

from . import views
from .forms import LoginForm

urlpatterns = [
    path("", views.agenda_week, name="index"),
    path(
        "week/<int:year>/<int:month>/<int:day>/",
        views.agenda_week,
        name="agenda_week",
    ),
    path("events/new/", views.event_create, name="event_create"),
    path("events/<int:pk>/edit/", views.event_update, name="event_update"),
    path("events/<int:pk>/delete/", views.event_delete, name="event_delete"),
    path("chat/send/", views.chat_send, name="chat_send"),
    path("chat/clear/", views.chat_clear, name="chat_clear"),
    path(
        "login/",
        auth_views.LoginView.as_view(
            authentication_form=LoginForm,
            redirect_authenticated_user=True,
        ),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("account/", views.account, name="account"),
    path("healthz/", views.healthz, name="healthz"),
]
