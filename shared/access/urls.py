from django.urls import path

from . import views

urlpatterns = [path("", views.choose_person, name="choose_person")]
