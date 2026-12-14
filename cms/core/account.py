"""The notice on the account page while a user still has a temporary password."""

from django import forms
from wagtail.admin.views.account import BaseSettingsPanel

FIRST_LOGIN_PANEL = "first_login"
FIRST_LOGIN_MESSAGE = (
    "Je bent aangemeld met een tijdelijk wachtwoord. Kies hieronder bij ‘Wachtwoord’ een eigen wachtwoord en klik op "
    "‘Opslaan’."
)
THEN_EDITOR = " Daarna kun je de rest van het beheer gebruiken."
THEN_TWO_FACTOR = " Daarna stel je de tweestapsverificatie in en kun je de rest van het beheer gebruiken."


class FirstLoginPanel(BaseSettingsPanel):
    """A notice right above Wagtail's password panel (order 500) while the temporary password is still in use."""

    name = FIRST_LOGIN_PANEL
    title = "Eerste aanmelding"
    order = 499
    template_name = "core/account/first_login_panel.html"
    form_class = forms.Form

    def is_active(self):
        return getattr(self.user, "must_change_password", False)

    def get_form(self):
        return forms.Form()  # nothing to save; an unbound form is skipped when the account page is posted

    def get_context_data(self):
        then = THEN_TWO_FACTOR if self.user.has_perm("wagtailadmin.enable_2fa") else THEN_EDITOR
        return {"message": FIRST_LOGIN_MESSAGE + then}
