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

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.slug
