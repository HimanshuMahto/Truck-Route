from django.conf import settings
from django.http import Http404, HttpResponse
from django.urls import include, path, re_path


def spa_index(_request, **_kwargs):
    index = settings.FRONTEND_DIST / "index.html"
    if not index.exists():
        raise Http404("Frontend build not found")
    return HttpResponse(index.read_text(), content_type="text/html")


urlpatterns = [
    path("api/", include("routing.urls")),
    re_path(r"^trip/(?P<slug>[a-z0-9]+)/?$", spa_index),
    re_path(r"^ai-stats/?$", spa_index),
]
