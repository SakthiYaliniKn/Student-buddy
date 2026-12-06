import os

from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .models import Note, Task, LearningItem, CareerGoal, GrowthLog

ALLOWED_EXT = {".pdf", ".txt", ".md"}
MAX_UPLOAD = 5 * 1024 * 1024


class SignupForm(UserCreationForm):
    class Meta:
        model = User
        fields = ("username",)


class NoteForm(forms.ModelForm):
    class Meta:
        model = Note
        fields = ("title", "subject", "content", "file")
        widgets = {"content": forms.Textarea(attrs={"rows": 4, "placeholder": "Type or paste your notes"})}

    def clean_file(self):
        f = self.cleaned_data.get("file")
        if f:
            ext = os.path.splitext(f.name)[1].lower()
            if ext not in ALLOWED_EXT:
                raise forms.ValidationError("Only PDF, TXT or MD files are allowed.")
            if f.size > MAX_UPLOAD:
                raise forms.ValidationError("File is too big. Keep it under 5 MB.")
        return f


class TaskForm(forms.ModelForm):
    class Meta:
        model = Task
        fields = ("title", "due_date")
        widgets = {"due_date": forms.DateInput(attrs={"type": "date"})}


class LearningForm(forms.ModelForm):
    class Meta:
        model = LearningItem
        fields = ("title", "link", "progress")

    def clean_progress(self):
        p = self.cleaned_data["progress"]
        if p > 100:
            raise forms.ValidationError("Progress must be between 0 and 100.")
        return p


class CareerForm(forms.ModelForm):
    class Meta:
        model = CareerGoal
        fields = ("role", "company", "skills_needed", "status")


class GrowthForm(forms.ModelForm):
    class Meta:
        model = GrowthLog
        fields = ("date", "hours", "reflection")
        widgets = {"date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def clean_hours(self):
        h = self.cleaned_data["hours"]
        if h < 0 or h > 24:
            raise forms.ValidationError("Hours must be between 0 and 24.")
        return h


from .models import UserProfile, THEMES  # noqa: E402


class ProfileForm(forms.ModelForm):
    theme = forms.ChoiceField(choices=THEMES, widget=forms.RadioSelect, label="Colour theme")

    class Meta:
        model = UserProfile
        fields = ("theme", "daily_goal_hours")
        labels = {"daily_goal_hours": "Daily study goal (hours)"}

    def clean_daily_goal_hours(self):
        h = self.cleaned_data["daily_goal_hours"]
        if h <= 0 or h > 16:
            raise forms.ValidationError("Choose a goal between 0.5 and 16 hours.")
        return h


class AiNotesForm(forms.Form):
    topic = forms.CharField(max_length=200, label="Topic",
                            widget=forms.TextInput(attrs={"placeholder": "e.g. Normalization in DBMS"}))
    subject = forms.CharField(max_length=100, label="Subject", required=False,
                              widget=forms.TextInput(attrs={"placeholder": "e.g. DBMS"}))


class QuizGenForm(forms.Form):
    topic = forms.CharField(max_length=200, required=False, label="Topic",
                            widget=forms.TextInput(attrs={"placeholder": "e.g. Operating system scheduling"}))
    note = forms.ModelChoiceField(queryset=Note.objects.none(), required=False,
                                  label="Or build the test from one of your notes", empty_label="Don't use a note")
    count = forms.ChoiceField(choices=[("5", "5 questions"), ("10", "10 questions"), ("15", "15 questions")],
                              initial="5", label="Length")
    difficulty = forms.ChoiceField(choices=[("easy", "Easy"), ("medium", "Medium"), ("hard", "Hard")], initial="medium")

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["note"].queryset = Note.objects.filter(user=user)

    def clean(self):
        data = super().clean()
        if not data.get("topic") and not data.get("note"):
            raise forms.ValidationError("Enter a topic or pick one of your notes.")
        return data
