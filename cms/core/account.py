"""The own-account page; while a temporary password is in use it shows only the password change (R24)."""

from django.shortcuts import redirect
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters
from wagtail.admin.forms.auth import PasswordChangeForm
from wagtail.admin.views.account import AccountView, ChangePasswordPanel

FIRST_LOGIN_MESSAGE = "Je bent aangemeld met een tijdelijk wachtwoord. Kies eerst een eigen wachtwoord."
THEN_EDITOR = "Daarna kun je de rest van het beheer gebruiken."
THEN_TWO_FACTOR = "Daarna stel je de tweestapsverificatie in en kun je de rest van het beheer gebruiken."


class RequiredPasswordChangeForm(PasswordChangeForm):
    """Wagtail makes the fields optional because its account page has other settings; here they are the point."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.required = True
        self.fields["old_password"].widget.attrs["autofocus"] = True


class RequiredPasswordPanel(ChangePasswordPanel):
    """Always bound on a post, so saving with empty fields says what to fill in instead of 'saved'."""

    form_class = RequiredPasswordChangeForm

    def get_form(self):
        if self.request.method == "POST":
            return self.form_class(self.user, self.request.POST, prefix=self.name)
        return self.form_class(self.user, prefix=self.name)


@method_decorator(sensitive_post_parameters(), name="post")
class GuidedAccountView(AccountView):
    def first_login(self) -> bool:
        return getattr(self.request.user, "must_change_password", False)

    @property
    def template_name(self):  # AccountView.post renders self.template_name directly
        return "core/account/first_login.html" if self.first_login() else AccountView.template_name

    def get_panels(self):
        if self.first_login():
            return [RequiredPasswordPanel(self.request, self.request.user, None)]
        return super().get_panels()

    def get_menu_items(self):
        return [] if self.first_login() else super().get_menu_items()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.first_login():
            two_factor = self.request.user.has_perm("wagtailadmin.enable_2fa")
            context.update(
                password_form=self.get_panels()[0].get_form(),
                first_login_message=FIRST_LOGIN_MESSAGE,
                next_step=THEN_TWO_FACTOR if two_factor else THEN_EDITOR,
            )
        return context

    def post(self, request):
        first_login = self.first_login()
        response = super().post(request)
        if first_login and response.status_code == 302:
            return redirect("wagtailadmin_home")  # the 2FA middleware takes administrators to enrolment from there
        return response
