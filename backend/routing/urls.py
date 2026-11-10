from django.urls import path

from . import views

urlpatterns = [
    path("health", views.health),
    path("geocode", views.geocode),
    path("plan", views.plan),
    path("trips/<slug:slug>", views.trip_detail),
    path("trips/<slug:slug>/briefing", views.trip_briefing),
    path("trips/<slug:slug>/save", views.trip_save),
]
