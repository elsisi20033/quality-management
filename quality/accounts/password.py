"""Changing one's own password."""
from django.contrib.auth import views as auth_views
from django.contrib.messages.views import SuccessMessageMixin

from ..models import Profile
from .delegation import end_delegated_access


class PasswordChange(SuccessMessageMixin, auth_views.PasswordChangeView):
    template_name = "quality/password.html"
    success_url = "/"
    success_message = "تم تغيير كلمة السر."

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        p = getattr(self.request.user, "profile", None)
        ctx["forced"] = bool(p and p.must_change_password)
        return ctx

    def form_valid(self, form):
        response = super().form_valid(form)
        Profile.objects.filter(user=self.request.user, must_change_password=True).update(must_change_password=False)
        from ..push import SESSION_KEY
        end_delegated_access(self.request.user, keep_push=self.request.session.get(SESSION_KEY) or ())
        return response
