from django.conf import settings
from django.shortcuts import render

from shared.access.views import require_person


@require_person
def home(request):
    template = "shared/dev_home.html" if settings.DEVELOPMENT else "badges/home.html"
    return render(
        request, template, {"app_title": settings.APP_TITLE, "person": request.person}
    )
