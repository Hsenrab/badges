from functools import wraps

from django.conf import settings
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from .models import Person

DEV_PEOPLE = ("owner@example.invalid", "viewer@example.invalid")


def no_access(request):
    return render(request, "access/no_access.html", status=403)


@require_http_methods(["GET", "POST"])
def choose_person(request):
    if settings.AZURE:
        return no_access(request)
    if request.method == "POST":
        email = request.POST.get("email", "")
        if (
            email not in DEV_PEOPLE
            or not Person.objects.filter(email=email, active=True).exists()
        ):
            return no_access(request)
        request.session.flush()
        request.session["person_email"] = email
        return redirect("home")
    people = Person.objects.filter(email__in=DEV_PEOPLE, active=True).order_by("email")
    return render(request, "access/choose_person.html", {"people": people})


def require_person(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if settings.AZURE:
            return no_access(request)
        email = request.session.get("person_email")
        if email is None:
            return redirect("choose_person")
        person = Person.objects.filter(email=email, active=True).first()
        if person is None:
            return no_access(request)
        request.person = person
        return view(request, *args, **kwargs)

    return wrapped
