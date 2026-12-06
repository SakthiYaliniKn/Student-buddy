from django.urls import path
from django.contrib.auth import views as auth_views
from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("login/", auth_views.LoginView.as_view(template_name="buddy/login.html", redirect_authenticated_user=True), name="login"),
    path("signup/", views.signup_view, name="signup"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("dashboard/", views.dashboard_view, name="dashboard"),
    path("notes/", views.notes_view, name="notes"),
    path("notes/ai/", views.notes_ai, name="notes_ai"),
    path("notes/<int:pk>/file/", views.note_file, name="note_file"),
    path("tasks/", views.tasks_view, name="tasks"),
    path("tasks/<int:pk>/done/", views.task_done, name="task_done"),
    path("learning/", views.learning_view, name="learning"),
    path("career/", views.career_view, name="career"),
    path("growth/", views.growth_view, name="growth"),
    path("tests/", views.tests_view, name="tests"),
    path("tests/<int:pk>/", views.quiz_take, name="quiz_take"),
    path("tests/result/<int:pk>/", views.quiz_result, name="quiz_result"),
    path("focus/", views.focus_view, name="focus"),
    path("focus/log/", views.focus_log, name="focus_log"),
    path("settings/", views.settings_view, name="settings"),
    path("delete/<str:kind>/<int:pk>/", views.delete_item, name="delete_item"),
    path("ai-chat/", views.ai_chat_view, name="ai_chat"),
    path("ai-chat/save/<int:pk>/", views.ai_chat_save, name="ai_chat_save"),
    path("ai-chat/clear/", views.ai_chat_clear, name="ai_chat_clear"),
]
