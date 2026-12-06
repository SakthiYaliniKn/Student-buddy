import json
import logging
import re
import urllib.error
import urllib.request
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db.models import Avg, Count, Max, Sum
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.html import escape
from django.utils.safestring import mark_safe

from django.views.decorators.http import require_POST
from pypdf import PdfReader

from .forms import (AiNotesForm, CareerForm, GrowthForm, LearningForm,
                    NoteForm, ProfileForm, QuizGenForm, SignupForm, TaskForm)
from .models import (Attempt, CareerGoal, ChatMessage, GrowthLog,
                     LearningItem, Note, Question, Quiz, Task, UserProfile)

log = logging.getLogger(__name__)

MAX_QUESTION_LEN = 1000
RATE_LIMIT = 10          # AI requests per user per minute (chat + notes + quizzes together)
HISTORY_TURNS = 6
CONTEXT_CHARS = 12000


# ---------- helpers ----------

def _profile(user):
    return UserProfile.objects.get_or_create(user=user)[0]


def _rate_limit_ok(user):
    key = f"ai-rate-{user.pk}"
    count = cache.get(key, 0)
    if count >= RATE_LIMIT:
        return False
    cache.set(key, count + 1, 60)
    return True


def _streak(user):
    days = set(GrowthLog.objects.filter(user=user, hours__gt=0).values_list("date", flat=True))
    d = timezone.localdate()
    if d not in days:
        d -= timedelta(days=1)
    n = 0
    while d in days:
        n += 1
        d -= timedelta(days=1)
    return n
_last = {"err": ""}


def _why():
    return f" [{_last['err']}]" if settings.DEBUG and _last["err"] else ""


def _ask_gemini(prompt, as_json=False):
    _last["err"] = ""
    if not settings.GEMINI_API_KEY:
        _last["err"] = "GEMINI_API_KEY is empty - check the .env file and restart the server"
        log.error("GEMINI_API_KEY is not set")
        print("GEMINI ERROR: GEMINI_API_KEY is empty. Check your .env file.")
        return None
    body = {"contents": [{"parts": [{"text": prompt}]}]}
    if as_json:
        body["generationConfig"] = {"responseMimeType": "application/json"}
    data = json.dumps(body).encode("utf-8")
    for model_name in settings.GEMINI_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
        for attempt in range(2):
            try:
                req = urllib.request.Request(url, data=data, method="POST", headers={
                    "Content-Type": "application/json",
                    "x-goog-api-key": settings.GEMINI_API_KEY,
                })
                with urllib.request.urlopen(req, timeout=60) as resp:
                    result = json.loads(resp.read().decode("utf-8"))
                parts = result["candidates"][0]["content"]["parts"]
                text = "".join(p.get("text", "") for p in parts)
                if text.strip():
                    return text
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "ignore")[:300]
                log.warning("Gemini %s attempt %d failed: %s %s", model_name, attempt + 1, e.code, detail)
                try:
                    short = json.loads(detail)["error"]["message"][:160]
                except Exception:
                    short = detail[:160]
                _last["err"] = f"{model_name}: HTTP {e.code} {short}"
                print(f"GEMINI ERROR [{model_name}]: HTTP {e.code} {detail}")
                if e.code in (400, 401, 403):
                    break
            except Exception as e:
                log.warning("Gemini %s attempt %d failed: %s", model_name, attempt + 1, e)
                _last["err"] = f"{model_name}: {e}"
                print(f"GEMINI ERROR [{model_name}]: {e}")
    return None

def _build_notes_context(user):
    parts, used = [], 0
    for n in Note.objects.filter(user=user):
        chunk = f"--- Note: {n.title} ({n.subject}) ---\n{n.content[:2000]}\n"
        if n.file_text:
            chunk += f"File content:\n{n.file_text[:3000]}\n"
        if used + len(chunk) > CONTEXT_CHARS:
            break
        parts.append(chunk)
        used += len(chunk)
    return "\n".join(parts)


# ---------- auth ----------

def home(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    return render(request, "buddy/landing.html")


def signup_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, "Welcome to Student Buddy!")
        return redirect("dashboard")
    return render(request, "buddy/signup.html", {"form": form})


# ---------- dashboard ----------

@login_required
def dashboard_view(request):
    u = request.user
    today = timezone.localdate()
    logs = GrowthLog.objects.filter(user=u)
    total = logs.aggregate(t=Sum("hours"))["t"] or 0
    week = logs.filter(date__gte=today - timedelta(days=6)).aggregate(t=Sum("hours"))["t"] or 0
    today_hours = logs.filter(date=today).aggregate(t=Sum("hours"))["t"] or 0
    goal = _profile(u).daily_goal_hours
    attempts = Attempt.objects.filter(user=u)
    ctx = {
        "notes_count": Note.objects.filter(user=u).count(),
        "pending": Task.objects.filter(user=u, done=False)[:6],
        "pending_count": Task.objects.filter(user=u, done=False).count(),
        "learning": LearningItem.objects.filter(user=u).exclude(progress=100)[:4],
        "goals_count": CareerGoal.objects.filter(user=u).exclude(status="done").count(),
        "total_hours": total,
        "week_hours": week,
        "today_hours": today_hours,
        "goal": goal,
        "goal_pct": min(int(float(today_hours) / float(goal) * 100), 100) if goal else 0,
        "streak": _streak(u),
        "quiz_avg": round(attempts.aggregate(a=Avg("percent"))["a"] or 0),
        "quiz_count": attempts.count(),
        "last_attempt": attempts.first(),
    }
    return render(request, "buddy/dashboard.html", ctx)


# ---------- notes ----------

def _extract_pdf_text(path, max_pages=20, max_chars=20000):
    try:
        reader = PdfReader(path)
        text = "".join((p.extract_text() or "") + "\n" for p in reader.pages[:max_pages])
        return text[:max_chars]
    except Exception:
        log.exception("PDF extraction failed")
        return ""


@login_required
def notes_view(request):
    form = NoteForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        note = form.save(commit=False)
        note.user = request.user
        note.save()
        if note.file and note.file.name.lower().endswith(".pdf"):
            note.file_text = _extract_pdf_text(note.file.path)
            note.save(update_fields=["file_text"])
        elif note.file:
            try:
                note.file.open("rb")
                note.file_text = note.file.read(20000).decode("utf-8", errors="ignore")
                note.file.close()
                note.save(update_fields=["file_text"])
            except Exception:
                log.exception("Text file read failed")
        messages.success(request, "Note saved.")
        return redirect("notes")
    q = request.GET.get("q", "").strip()
    notes = Note.objects.filter(user=request.user)
    if q:
        from django.db.models import Q
        notes = notes.filter(Q(title__icontains=q) | Q(subject__icontains=q) | Q(content__icontains=q))
    return render(request, "buddy/notes.html", {"form": form, "notes": notes, "q": q, "ai_form": AiNotesForm()})


@login_required
@require_POST
def notes_ai(request):
    form = AiNotesForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Enter a topic to generate notes.")
        return redirect("notes")
    if not _rate_limit_ok(request.user):
        messages.error(request, "You're asking too fast. Wait a minute and try again.")
        return redirect("notes")
    topic = form.cleaned_data["topic"]
    subject = form.cleaned_data["subject"] or "AI Notes"
    prompt = f"""Write clear, concise study notes for a college student on: {topic}
Use short headings, bullet points, key definitions and one example. Plain text only, no ### or ** symbols.
Keep it under 400 words."""
    text = _ask_gemini(prompt)
    if not text:
        messages.error(request, "Buddy is busy right now. Please try again in a little while.")
        return redirect("notes")
    Note.objects.create(user=request.user, title=topic[:200], subject=subject[:100], content=text)
    messages.success(request, f"AI notes on \"{topic}\" saved.")
    return redirect("notes")


@login_required
def note_file(request, pk):
    note = get_object_or_404(Note, pk=pk, user=request.user)
    if not note.file:
        raise Http404
    return FileResponse(note.file.open("rb"), as_attachment=True, filename=note.file.name.split("/")[-1])


# ---------- tasks ----------

@login_required
def tasks_view(request):
    form = TaskForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        task = form.save(commit=False)
        task.user = request.user
        task.save()
        return redirect("tasks")
    return render(request, "buddy/tasks.html", {"form": form, "tasks": Task.objects.filter(user=request.user)})


@login_required
@require_POST
def task_done(request, pk):
    task = get_object_or_404(Task, pk=pk, user=request.user)
    task.done = not task.done
    task.save(update_fields=["done"])
    return redirect("tasks")


# ---------- learning / career / growth ----------

@login_required
def learning_view(request):
    form = LearningForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        item = form.save(commit=False)
        item.user = request.user
        item.save()
        return redirect("learning")
    return render(request, "buddy/learning.html", {"form": form, "items": LearningItem.objects.filter(user=request.user)})


@login_required
def career_view(request):
    form = CareerForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        goal = form.save(commit=False)
        goal.user = request.user
        goal.save()
        return redirect("career")
    return render(request, "buddy/career.html", {"form": form, "goals": CareerGoal.objects.filter(user=request.user)})


@login_required
def growth_view(request):
    form = GrowthForm(request.POST or None, initial={"date": timezone.localdate()})
    if request.method == "POST" and form.is_valid():
        entry = form.save(commit=False)
        entry.user = request.user
        entry.save()
        return redirect("growth")
    qs = GrowthLog.objects.filter(user=request.user)
    total = qs.aggregate(t=Sum("hours"))["t"] or 0
    today = timezone.localdate()
    days = []
    for i in range(6, -1, -1):
        d = today - timedelta(days=i)
        h = qs.filter(date=d).aggregate(t=Sum("hours"))["t"] or 0
        days.append({"label": d.strftime("%a"), "hours": h, "pct": min(int(float(h) / 8 * 100), 100)})
    return render(request, "buddy/growth.html",
                  {"form": form, "logs": qs[:14], "total_hours": total, "days": days, "streak": _streak(request.user)})


# ---------- focus timer ----------

@login_required
def focus_view(request):
    today = timezone.localdate()
    today_hours = GrowthLog.objects.filter(user=request.user, date=today).aggregate(t=Sum("hours"))["t"] or 0
    return render(request, "buddy/focus.html", {"today_hours": today_hours, "streak": _streak(request.user)})


@login_required
@require_POST
def focus_log(request):
    try:
        minutes = int(json.loads(request.body).get("minutes", 0))
    except (ValueError, TypeError, AttributeError):
        return JsonResponse({"ok": False}, status=400)
    if not 1 <= minutes <= 180:
        return JsonResponse({"ok": False}, status=400)
    entry, _ = GrowthLog.objects.get_or_create(
        user=request.user, date=timezone.localdate(), reflection="Focus timer sessions",
        defaults={"hours": Decimal("0.0")})
    entry.hours = (entry.hours + Decimal(minutes) / Decimal(60)).quantize(Decimal("0.1"))
    entry.save(update_fields=["hours"])
    total = GrowthLog.objects.filter(user=request.user, date=timezone.localdate()).aggregate(t=Sum("hours"))["t"]
    return JsonResponse({"ok": True, "today": str(total)})


# ---------- tests (AI quizzes) ----------

def _parse_questions(raw, count):
    if not raw:
        return []
    raw = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.MULTILINE).strip()
    try:
        data = json.loads(raw)
    except ValueError:
        return []
    items = data.get("questions", []) if isinstance(data, dict) else data
    good = []
    for it in items if isinstance(items, list) else []:
        try:
            opts = [str(o)[:300] for o in it["options"]]
            ans = int(it["answer"])
            text = str(it["question"]).strip()
        except (KeyError, TypeError, ValueError):
            continue
        if len(opts) == 4 and 0 <= ans <= 3 and text:
            good.append({"text": text[:500], "options": opts, "correct": ans,
                         "explanation": str(it.get("explanation", ""))[:500]})
    return good[:count]


@login_required
def tests_view(request):
    form = QuizGenForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        if not _rate_limit_ok(request.user):
            form.add_error(None, "You're asking too fast. Wait a minute and try again.")
        else:
            cd = form.cleaned_data
            count = int(cd["count"])
            note = cd.get("note")
            topic = cd.get("topic") or (note.title if note else "")
            source = ""
            if note:
                source = f"\nBase the questions on these notes:\n{note.title}\n{note.content[:3000]}\n{note.file_text[:5000]}\n"
            prompt = f"""Create a {cd['difficulty']} multiple-choice test with exactly {count} questions on: {topic}.{source}
Return ONLY JSON in this exact shape:
{{"questions":[{{"question":"...","options":["A","B","C","D"],"answer":0,"explanation":"one short sentence"}}]}}
Rules: exactly 4 options per question, "answer" is the index (0-3) of the correct option, only one option is correct, spread the correct answers across positions."""
            questions = _parse_questions(_ask_gemini(prompt, as_json=True), count)
            if len(questions) < 3:
                form.add_error(None, "Buddy could not make a test right now. Try again in a little while.")
            else:
                quiz = Quiz.objects.create(user=request.user, title=topic[:200], difficulty=cd["difficulty"])
                Question.objects.bulk_create([Question(quiz=quiz, **q) for q in questions])
                return redirect("quiz_take", pk=quiz.pk)

    attempts = Attempt.objects.filter(user=request.user)
    stats = attempts.aggregate(best=Max("percent"), avg=Avg("percent"), n=Count("id"))
    recent = list(attempts.select_related("quiz")[:10])[::-1]
    quizzes = Quiz.objects.filter(user=request.user).annotate(n_q=Count("questions", distinct=True),
                                                              best=Max("attempts__percent"))
    board = (Attempt.objects.values("user__username").annotate(avg=Avg("percent"), n=Count("id"))
             .order_by("-avg", "-n")[:5])
    return render(request, "buddy/tests.html", {
        "form": form, "quizzes": quizzes, "recent": recent, "best": stats["best"], "n": stats["n"],
        "avg": round(stats["avg"] or 0), "board": board})


@login_required
def quiz_take(request, pk):
    quiz = get_object_or_404(Quiz, pk=pk, user=request.user)
    questions = list(quiz.questions.all())
    if not questions:
        raise Http404
    if request.method == "POST":
        answers, score = [], 0
        for q in questions:
            try:
                a = int(request.POST.get(f"q{q.id}", -1))
            except ValueError:
                a = -1
            answers.append(a)
            if a == q.correct:
                score += 1
        attempt = Attempt.objects.create(quiz=quiz, user=request.user, score=score, total=len(questions),
                                         percent=round(score * 100 / len(questions)), answers=answers)
        return redirect("quiz_result", pk=attempt.pk)
    return render(request, "buddy/quiz_take.html", {"quiz": quiz, "questions": questions})


@login_required
def quiz_result(request, pk):
    attempt = get_object_or_404(Attempt.objects.select_related("quiz"), pk=pk, user=request.user)
    rows = []
    for q, chosen in zip(attempt.quiz.questions.all(), attempt.answers):
        rows.append({
            "q": q, "chosen": chosen, "right": chosen == q.correct,
            "options": [{"text": t, "is_correct": i == q.correct, "is_chosen": i == chosen}
                        for i, t in enumerate(q.options)],
        })
    p = attempt.percent
    verdict = ("Excellent work." if p >= 80 else "Good, a bit more revision will get you there."
               if p >= 50 else "Keep going. Review the explanations and try again.")
    previous = (Attempt.objects.filter(quiz=attempt.quiz, user=request.user, created_at__lt=attempt.created_at)
                .order_by("-created_at").first())
    return render(request, "buddy/quiz_result.html",
                  {"attempt": attempt, "rows": rows, "verdict": verdict, "previous": previous})


# ---------- settings ----------

@login_required
def settings_view(request):
    profile = _profile(request.user)
    form = ProfileForm(request.POST or None, instance=profile)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Settings saved.")
        return redirect("settings")
    return render(request, "buddy/settings.html", {"form": form})


# ---------- delete ----------

DELETABLE = {"note": Note, "task": Task, "learning": LearningItem, "career": CareerGoal,
             "growth": GrowthLog, "quiz": Quiz}
BACK = {"note": "notes", "task": "tasks", "learning": "learning", "career": "career",
        "growth": "growth", "quiz": "tests"}


@login_required
@require_POST
def delete_item(request, kind, pk):
    model = DELETABLE.get(kind)
    if not model:
        raise Http404
    get_object_or_404(model, pk=pk, user=request.user).delete()
    return redirect(BACK[kind])


# ---------- AI chat ----------

@login_required
def ai_chat_view(request):
    if request.method != "POST":
        history = ChatMessage.objects.filter(user=request.user).order_by("-id")[:30]
        return render(request, "buddy/ai_chat.html", {"history": reversed(list(history))})

    try:
        data = json.loads(request.body)
    except (ValueError, TypeError):
        return JsonResponse({"reply": "Something went wrong. Please try again."}, status=400)
    question = str(data.get("message", "")).strip()
    if not question:
        return JsonResponse({"reply": "Please type a question."})
    if len(question) > MAX_QUESTION_LEN:
        return JsonResponse({"reply": f"Please keep your question under {MAX_QUESTION_LEN} characters."})
    if not _rate_limit_ok(request.user):
        return JsonResponse({"reply": "You're asking too fast. Wait a minute and try again."}, status=429)

    recent = list(ChatMessage.objects.filter(user=request.user).order_by("-id")[:HISTORY_TURNS])[::-1]
    history_text = "\n".join(f"{'Student' if m.role == 'user' else 'Buddy'}: {m.text[:800]}" for m in recent)
    notes_context = _build_notes_context(request.user)

    prompt = f"""You are Student Buddy, a friendly and clear AI study assistant for college students.
Answer with short headings, bullet points, definitions, examples or practice questions as the student asks.
Avoid raw markdown symbols like ### or ** and keep it easy to read.
If relevant details exist in the student's uploaded notes below, use them first.

Student's notes:
{notes_context or "No notes uploaded yet."}

Recent conversation:
{history_text or "(none)"}

Student question: {question}"""

    reply = _ask_gemini(prompt)
    if not reply:
        return JsonResponse({"reply": "Buddy is busy right now. Please try again in a little while."}, status=503)

    ChatMessage.objects.create(user=request.user, role="user", text=question)
    answer = ChatMessage.objects.create(user=request.user, role="model", text=reply)
    return JsonResponse({"reply": reply, "id": answer.pk})


@login_required
@require_POST
def ai_chat_save(request, pk):
    msg = get_object_or_404(ChatMessage, pk=pk, user=request.user, role="model")
    prev = ChatMessage.objects.filter(user=request.user, role="user", id__lt=msg.id).order_by("-id").first()
    title = (prev.text if prev else "AI chat answer")[:80]
    Note.objects.create(user=request.user, title=title, subject="AI Chat", content=msg.text)
    return JsonResponse({"ok": True})


@login_required
@require_POST
def ai_chat_clear(request):
    ChatMessage.objects.filter(user=request.user).delete()
    return redirect("ai_chat")
