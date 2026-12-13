from django import forms
from django.utils.translation import gettext_lazy as _
from wagtail.admin.forms.auth import LoginForm as WagtailLoginForm
from wagtail.users.forms import UserCreationForm as WagtailUserCreationForm
from wagtail.users.forms import UserEditForm as WagtailUserEditForm


class LoginForm(WagtailLoginForm):
    """The login POST field stays `username` (Axes and Wagtail rely on it) but holds the e-mail address."""

    username = forms.EmailField(
        label=_("E-mailadres"),
        max_length=254,
        widget=forms.EmailInput(attrs={"autocomplete": "username"}),
        error_messages={"invalid": _("Vul een geldig e-mailadres in.")},
    )

    error_messages = {
        **WagtailLoginForm.error_messages,
        "invalid_login": _("Het e-mailadres en het wachtwoord komen niet overeen. Probeer opnieuw."),
    }

    def __init__(self, request=None, *args, **kwargs):
        super().__init__(request, *args, **kwargs)
        self.fields["username"].widget.attrs["placeholder"] = _("Vul je e-mailadres in")


class _AssignedPasswordMixin:
    """A password typed in by an administrator is temporary: the user must choose their own (§9c.2)."""

    def save(self, commit=True):
        assigned = bool(self.cleaned_data.get("password1")) if getattr(self, "cleaned_data", None) else False
        user = super().save(commit=False)
        if assigned:
            user.must_change_password = True
        if commit:
            user.save()
            self.save_m2m()
        return user


class UserCreationForm(_AssignedPasswordMixin, WagtailUserCreationForm):
    pass


class UserEditForm(_AssignedPasswordMixin, WagtailUserEditForm):
    pass
