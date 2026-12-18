from django.conf import settings


def header(request):
    return {
        "app_title": settings.APP_TITLE,
        "person": getattr(request, "person", None),
        "show_example_menu": settings.DEVELOPMENT and not settings.AZURE,
    }
