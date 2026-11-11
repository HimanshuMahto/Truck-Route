import secrets
import string

from django.db import models

SLUG_ALPHABET = string.ascii_lowercase + string.digits
SLUG_LENGTH = 10


def new_slug() -> str:
    return "".join(secrets.choice(SLUG_ALPHABET) for _ in range(SLUG_LENGTH))


class Trip(models.Model):
    slug = models.CharField(max_length=16, unique=True, default=new_slug)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    saved = models.BooleanField(default=False, db_index=True)
    saved_at = models.DateTimeField(null=True, blank=True)
    request = models.JSONField()
    result = models.JSONField()
    facts = models.JSONField()
    briefing = models.TextField(blank=True, default="")
    briefing_model = models.CharField(max_length=80, blank=True, default="")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="children")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.slug

    def lineage(self, depth: int = 5) -> list["Trip"]:
        chain = [self]
        while len(chain) < depth and chain[-1].parent_id:
            parent = Trip.objects.filter(pk=chain[-1].parent_id).first()
            if parent is None:
                break
            chain.append(parent)
        return chain


class ChatMessage(models.Model):
    ROLES = [("user", "user"), ("assistant", "assistant")]

    trip = models.ForeignKey(Trip, on_delete=models.CASCADE, related_name="messages")
    session = models.CharField(max_length=64, db_index=True)
    role = models.CharField(max_length=16, choices=ROLES)
    text = models.TextField()
    tools = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["created_at", "id"]

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "trip_id": self.trip.slug,
            "role": self.role,
            "text": self.text,
            "tools": self.tools,
            "created_at": self.created_at.isoformat(),
        }


class AICall(models.Model):
    STATUSES = [("ok", "ok"), ("failed", "failed"), ("quota", "quota")]

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    feature = models.CharField(max_length=20, db_index=True)
    status = models.CharField(max_length=10, choices=STATUSES)
    provider = models.CharField(max_length=20, blank=True, default="")
    model = models.CharField(max_length=80, blank=True, default="")
    fell_back = models.BooleanField(default=False)
    attempts = models.JSONField(default=list, blank=True)
    model_calls = models.PositiveIntegerField(default=0)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    seconds = models.FloatField(default=0)
    error = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        ordering = ["-created_at"]
