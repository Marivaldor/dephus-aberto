from django.db import models

from apps.core.db import ContextScopedModel


class Task(ContextScopedModel):
    title = models.CharField(max_length=200)
    notes = models.CharField(max_length=2000, blank=True)
    responsible = models.CharField(max_length=120, blank=True)
    due_date = models.DateField(null=True, blank=True)
    done_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = [models.F("due_date").asc(nulls_last=True), "created_at"]
        indexes = [models.Index(fields=["context", "due_date"], name="todo_due_idx")]

    def __str__(self):
        return self.title
