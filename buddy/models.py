from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone


class Note(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    title = models.CharField(max_length=200)
    subject = models.CharField(max_length=100)
    content = models.TextField(blank=True)
    file = models.FileField(upload_to="notes/", blank=True, null=True)
    file_text = models.TextField(blank=True, editable=False)  # PDF text, extracted once at upload
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title


class Task(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    title = models.CharField(max_length=200)
    due_date = models.DateField(null=True, blank=True)
    done = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["done", "due_date", "-created_at"]

    def __str__(self):
        return self.title


class LearningItem(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    title = models.CharField(max_length=200)
    link = models.URLField(blank=True)
    progress = models.PositiveSmallIntegerField(default=0)  # 0-100
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} ({self.progress}%)"


class CareerGoal(models.Model):
    STATUS = [("planned", "Planned"), ("applied", "Applied"), ("done", "Done")]
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    role = models.CharField(max_length=200)
    company = models.CharField(max_length=200, blank=True)
    skills_needed = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default="planned")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.role


class GrowthLog(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    date = models.DateField(default=timezone.localdate)
    hours = models.DecimalField(max_digits=4, decimal_places=1)
    reflection = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.date}: {self.hours}h"


class ChatMessage(models.Model):
    ROLES = [("user", "You"), ("model", "Buddy")]
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    role = models.CharField(max_length=5, choices=ROLES)
    text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]


THEMES = [
    ("teal", "Teal"), ("indigo", "Indigo"), ("rose", "Rose"),
    ("sunset", "Sunset"), ("forest", "Forest"), ("midnight", "Midnight (dark)"),
]


class UserProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    theme = models.CharField(max_length=12, choices=THEMES, default="teal")
    daily_goal_hours = models.DecimalField(max_digits=3, decimal_places=1, default=2)

    def __str__(self):
        return f"Profile of {self.user.username}"


class Quiz(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    title = models.CharField(max_length=200)
    difficulty = models.CharField(max_length=10, default="medium")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title


class Question(models.Model):
    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name="questions")
    text = models.TextField()
    options = models.JSONField(default=list)   # exactly 4 strings
    correct = models.PositiveSmallIntegerField()  # index 0-3
    explanation = models.TextField(blank=True)

    class Meta:
        ordering = ["id"]


class Attempt(models.Model):
    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name="attempts")
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    score = models.PositiveSmallIntegerField()
    total = models.PositiveSmallIntegerField()
    percent = models.PositiveSmallIntegerField()
    answers = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
