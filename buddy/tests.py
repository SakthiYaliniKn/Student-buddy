from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Note, Task, LearningItem, ChatMessage


class BuddyTests(TestCase):
    def setUp(self):
        self.a = User.objects.create_user("alice", password="pass12345")
        self.b = User.objects.create_user("bob", password="pass12345")

    def test_pages_require_login(self):
        for name in ["dashboard", "notes", "tasks", "learning", "career", "growth", "ai_chat"]:
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 302, name)

    def test_all_pages_load_when_logged_in(self):
        self.client.login(username="alice", password="pass12345")
        for name in ["dashboard", "notes", "tasks", "learning", "career", "growth", "ai_chat"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_signup_and_login(self):
        r = self.client.post(reverse("signup"), {"username": "newbie", "password1": "Str0ngPass!9", "password2": "Str0ngPass!9"})
        self.assertRedirects(r, reverse("dashboard"))

    def test_users_cannot_see_or_delete_others_data(self):
        t = Task.objects.create(user=self.a, title="secret")
        self.client.login(username="bob", password="pass12345")
        self.assertNotContains(self.client.get(reverse("tasks")), "secret")
        self.client.post(reverse("delete_item", args=["task", t.pk]))
        self.assertTrue(Task.objects.filter(pk=t.pk).exists())
        self.assertEqual(self.client.post(reverse("task_done", args=[t.pk])).status_code, 404)

    def test_task_done_needs_post(self):
        t = Task.objects.create(user=self.a, title="x")
        self.client.login(username="alice", password="pass12345")
        self.assertEqual(self.client.get(reverse("task_done", args=[t.pk])).status_code, 405)
        self.client.post(reverse("task_done", args=[t.pk]))
        t.refresh_from_db()
        self.assertTrue(t.done)

    def test_bad_progress_does_not_crash(self):
        self.client.login(username="alice", password="pass12345")
        r = self.client.post(reverse("learning"), {"title": "Django", "progress": "abc"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(LearningItem.objects.count(), 0)

    def test_upload_rejects_bad_extension(self):
        self.client.login(username="alice", password="pass12345")
        f = SimpleUploadedFile("evil.exe", b"MZ")
        r = self.client.post(reverse("notes"), {"title": "t", "subject": "s", "file": f})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Note.objects.count(), 0)

    @override_settings(GEMINI_API_KEY="x")
    def test_ai_chat_success_and_history(self):
        self.client.login(username="alice", password="pass12345")
        with mock.patch("buddy.views._ask_gemini", return_value="Hello student"):
            r = self.client.post(reverse("ai_chat"), data='{"message": "hi"}', content_type="application/json")
        self.assertEqual(r.json()["reply"], "Hello student")
        self.assertEqual(ChatMessage.objects.filter(user=self.a).count(), 2)

    def test_ai_chat_failure_hides_details(self):
        self.client.login(username="alice", password="pass12345")
        with mock.patch("buddy.views._ask_gemini", return_value=None):
            r = self.client.post(reverse("ai_chat"), data='{"message": "hi"}', content_type="application/json")
        self.assertEqual(r.status_code, 503)
        self.assertIn("busy", r.json()["reply"])

    def test_ai_chat_length_limit(self):
        self.client.login(username="alice", password="pass12345")
        r = self.client.post(reverse("ai_chat"), data='{"message": "%s"}' % ("a" * 1500), content_type="application/json")
        self.assertIn("under", r.json()["reply"])


import json as _json
from .models import Attempt, GrowthLog, Question, Quiz, UserProfile

SAMPLE_QUIZ = _json.dumps({"questions": [
    {"question": f"Q{i}?", "options": ["a", "b", "c", "d"], "answer": i % 4, "explanation": "because"} for i in range(5)]})


class FeatureTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("sakthi", password="pass12345")
        self.client.login(username="sakthi", password="pass12345")

    def test_new_pages_load(self):
        for name in ["tests", "focus", "settings", "dashboard", "growth", "notes", "ai_chat"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_theme_saved_and_applied(self):
        r = self.client.post(reverse("settings"), {"theme": "rose", "daily_goal_hours": "3"})
        self.assertRedirects(r, reverse("settings"))
        self.assertEqual(UserProfile.objects.get(user=self.u).theme, "rose")
        self.assertContains(self.client.get(reverse("dashboard")), 'data-theme="rose"')

    def test_invalid_theme_rejected(self):
        r = self.client.post(reverse("settings"), {"theme": "hacker", "daily_goal_hours": "3"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(UserProfile.objects.get(user=self.u).theme, "teal")

    def test_generate_take_and_score_quiz(self):
        with mock.patch("buddy.views._ask_gemini", return_value=SAMPLE_QUIZ):
            r = self.client.post(reverse("tests"), {"topic": "DBMS", "count": "5", "difficulty": "easy"})
        quiz = Quiz.objects.get(user=self.u)
        self.assertRedirects(r, reverse("quiz_take", args=[quiz.pk]))
        self.assertEqual(quiz.questions.count(), 5)
        # answer first 3 right, rest wrong
        data = {}
        for i, q in enumerate(quiz.questions.all()):
            data[f"q{q.id}"] = q.correct if i < 3 else (q.correct + 1) % 4
        r = self.client.post(reverse("quiz_take", args=[quiz.pk]), data)
        attempt = Attempt.objects.get()
        self.assertEqual((attempt.score, attempt.total, attempt.percent), (3, 5, 60))
        self.assertContains(self.client.get(reverse("quiz_result", args=[attempt.pk])), "3 / 5")
        self.assertContains(self.client.get(reverse("tests")), "sakthi")  # leaderboard

    def test_quiz_failure_is_friendly(self):
        with mock.patch("buddy.views._ask_gemini", return_value=None):
            r = self.client.post(reverse("tests"), {"topic": "x", "count": "5", "difficulty": "easy"})
        self.assertContains(r, "could not make a test")
        self.assertEqual(Quiz.objects.count(), 0)

    def test_quiz_needs_topic_or_note(self):
        r = self.client.post(reverse("tests"), {"topic": "", "count": "5", "difficulty": "easy"})
        self.assertContains(r, "Enter a topic")

    def test_bad_json_from_ai_ignored(self):
        with mock.patch("buddy.views._ask_gemini", return_value="not json at all"):
            self.client.post(reverse("tests"), {"topic": "x", "count": "5", "difficulty": "easy"})
        self.assertEqual(Quiz.objects.count(), 0)

    def test_other_user_cannot_open_my_quiz_or_result(self):
        q = Quiz.objects.create(user=self.u, title="mine")
        Question.objects.create(quiz=q, text="?", options=list("abcd"), correct=0)
        a = Attempt.objects.create(quiz=q, user=self.u, score=1, total=1, percent=100, answers=[0])
        User.objects.create_user("other", password="pass12345")
        self.client.login(username="other", password="pass12345")
        self.assertEqual(self.client.get(reverse("quiz_take", args=[q.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("quiz_result", args=[a.pk])).status_code, 404)

    def test_ai_notes_generated_and_saved(self):
        with mock.patch("buddy.views._ask_gemini", return_value="Heading\n- point"):
            self.client.post(reverse("notes_ai"), {"topic": "Normalization", "subject": "DBMS"})
        n = Note.objects.get(user=self.u)
        self.assertEqual((n.title, n.subject), ("Normalization", "DBMS"))
        self.assertIn("point", n.content)

    def test_save_chat_answer_to_notes(self):
        ChatMessage.objects.create(user=self.u, role="user", text="What is a deadlock?")
        m = ChatMessage.objects.create(user=self.u, role="model", text="A deadlock is...")
        r = self.client.post(reverse("ai_chat_save", args=[m.pk]))
        self.assertEqual(r.json(), {"ok": True})
        n = Note.objects.get(user=self.u)
        self.assertEqual(n.title, "What is a deadlock?")
        self.assertEqual(self.client.get(reverse("ai_chat_save", args=[m.pk])).status_code, 405)

    def test_focus_log_adds_hours_and_streak(self):
        for _ in range(2):
            r = self.client.post(reverse("focus_log"), data='{"minutes": 30}', content_type="application/json")
        self.assertTrue(r.json()["ok"])
        self.assertEqual(str(GrowthLog.objects.get(user=self.u).hours), "1.0")
        self.assertContains(self.client.get(reverse("dashboard")), "day study streak")
        bad = self.client.post(reverse("focus_log"), data='{"minutes": 9999}', content_type="application/json")
        self.assertEqual(bad.status_code, 400)

    def test_notes_search(self):
        Note.objects.create(user=self.u, title="Graphs", subject="DSA", content="BFS and DFS")
        Note.objects.create(user=self.u, title="Cooking", subject="Misc", content="rice")
        r = self.client.get(reverse("notes") + "?q=bfs")
        self.assertContains(r, "Graphs")
        self.assertNotContains(r, "Cooking")


class GeminiRestTests(TestCase):
    @override_settings(GEMINI_API_KEY="k", GEMINI_MODELS=["m1"])
    def test_ask_gemini_parses_reply_without_sdk(self):
        import io, json
        from buddy import views
        payload = json.dumps({"candidates": [{"content": {"parts": [{"text": "Hi "}, {"text": "there"}]}}]}).encode()
        fake = mock.MagicMock()
        fake.__enter__.return_value = io.BytesIO(payload)
        with mock.patch("urllib.request.urlopen", return_value=fake) as m:
            self.assertEqual(views._ask_gemini("hello"), "Hi there")
            self.assertEqual(m.call_args[0][0].get_header("X-goog-api-key"), "k")

    @override_settings(GEMINI_API_KEY="")
    def test_ask_gemini_without_key_returns_none(self):
        from buddy import views
        self.assertIsNone(views._ask_gemini("hello"))
