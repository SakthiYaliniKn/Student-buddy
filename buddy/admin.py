from django.contrib import admin
from .models import Note, Task, LearningItem, CareerGoal, GrowthLog, ChatMessage

for m in (Note, Task, LearningItem, CareerGoal, GrowthLog, ChatMessage):
    admin.site.register(m)

from .models import UserProfile, Quiz, Question, Attempt
for m in (UserProfile, Quiz, Question, Attempt):
    admin.site.register(m)
