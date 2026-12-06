from datetime import timedelta

from django.utils import timezone

from .models import GrowthLog, UserProfile


def theme(request):
    t = "teal"
    streak = 0
    if request.user.is_authenticated:
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        t = profile.theme
        days = set(GrowthLog.objects.filter(user=request.user, hours__gt=0).values_list("date", flat=True))
        d = timezone.localdate()
        if d not in days:
            d -= timedelta(days=1)
        while d in days:
            streak += 1
            d -= timedelta(days=1)
    return {"theme": t, "nav_streak": streak}
