"""What a person sees when Django refuses a form because its CSRF token is old (settings.CSRF_FAILURE_VIEW).

Every sign-in changes the token, so a sign-in page that was already open holds an old one. The usual case is a double
tap on «دخول»: the first tap signs the person in, and the second one arrives with the old token.
"""
from urllib.parse import urlencode

from django.shortcuts import redirect, render
from django.urls import reverse


def csrf_failure(request, reason=""):
    """The form is never carried out. Sign-in: back to a fresh sign-in page, which sends whoever is already signed in
    on to the app. Any other page: 403 with what to do, instead of Django's bare page."""
    login = reverse("login")
    if request.path != login:
        return render(request, "403_csrf.html", status=403)
    query = {"expired": "1"}
    if request.POST.get("next"):
        query["next"] = request.POST["next"]   # LoginView only follows it inside the app
    return redirect(f"{login}?{urlencode(query)}")
