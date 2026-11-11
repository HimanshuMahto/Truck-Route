from django.urls import path

from . import views

urlpatterns = [
    path("health", views.health),
    path("geocode", views.geocode),
    path("plan", views.plan),
    path("stops", views.stops),
    path("ai-stats", views.ai_usage),
    path("parse-trip", views.parse_trip),
    path("trips/<slug:slug>", views.trip_detail),
    path("trips/<slug:slug>/result", views.trip_result),
    path("trips/<slug:slug>/briefing", views.trip_briefing),
    path("trips/<slug:slug>/save", views.trip_save),
    path("trips/<slug:slug>/messages", views.trip_messages),
    path("trips/<slug:slug>/ask", views.trip_ask),
]
