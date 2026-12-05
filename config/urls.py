"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.contrib import admin
from django.urls import path

from polls.views import (
    AccountView,
    LoginView,
    LogoutView,
    MyPollsView,
    PollCreateView,
    RegistrationView,
    cast_vote,
    cast_tiebreak,
    delete_poll,
    home,
    poll_detail,
)

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", home, name="home"),
    path("polls/<int:pk>/", poll_detail, name="poll-detail"),
    path("polls/<int:pk>/vote/", cast_vote, name="cast-vote"),
    path("polls/<int:pk>/tiebreak/", cast_tiebreak, name="cast-tiebreak"),
    path("polls/<int:pk>/delete/", delete_poll, name="poll-delete"),
    path("polls/create/", PollCreateView.as_view(), name="poll-create"),
    path("my-polls/", MyPollsView.as_view(), name="my-polls"),
    path("accounts/register/", RegistrationView.as_view(), name="register"),
    path("accounts/login/", LoginView.as_view(), name="login"),
    path("accounts/logout/", LogoutView.as_view(), name="logout"),
    path("accounts/", AccountView.as_view(), name="account"),
]
