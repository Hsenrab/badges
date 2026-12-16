from django.conf import settings
from django.http import HttpResponse
from django.urls import include, path
from django.views.decorators.http import require_GET


@require_GET
def healthz(request):
    return HttpResponse("ok", content_type="text/plain")


urlpatterns = [
    path("healthz", healthz),
    path("dev/people/", include("shared.access.urls")),
    path("example/", include("shared.example.urls")),
    path("", include(f"{settings.APP_NAME}.urls")),
]
