from django import forms

from .models import MAX_EMAIL_LENGTH, MAX_MESSAGE_LENGTH, MAX_NAME_LENGTH

NAME_REQUIRED = "Vul je naam in."
NAME_TOO_LONG = f"Je naam mag hoogstens {MAX_NAME_LENGTH} tekens bevatten."
EMAIL_REQUIRED = "Vul je e-mailadres in."
EMAIL_INVALID = "Vul een geldig e-mailadres in, bijvoorbeeld naam@voorbeeld.be."
EMAIL_TOO_LONG = f"Je e-mailadres mag hoogstens {MAX_EMAIL_LENGTH} tekens bevatten."
MESSAGE_REQUIRED = "Schrijf een bericht."
MESSAGE_TOO_LONG = f"Je bericht mag hoogstens {MAX_MESSAGE_LENGTH} tekens bevatten. Maak het korter."


class ContactForm(forms.Form):
    """Length limits count characters after normalising line breaks, so the browser's own counting never matters."""

    naam = forms.CharField(label="Naam", required=False, strip=True)
    email = forms.CharField(label="E-mailadres", required=False, strip=True)
    bericht = forms.CharField(label="Bericht", required=False, strip=True, widget=forms.Textarea)

    def clean_naam(self):
        value = " ".join(self.cleaned_data["naam"].split())
        if not value:
            raise forms.ValidationError(NAME_REQUIRED)
        if len(value) > MAX_NAME_LENGTH:
            raise forms.ValidationError(NAME_TOO_LONG)
        return value

    def clean_email(self):
        value = self.cleaned_data["email"]
        if not value:
            raise forms.ValidationError(EMAIL_REQUIRED)
        if len(value) > MAX_EMAIL_LENGTH:
            raise forms.ValidationError(EMAIL_TOO_LONG)
        try:
            forms.EmailField().clean(value)
        except forms.ValidationError:
            raise forms.ValidationError(EMAIL_INVALID) from None
        return value

    def clean_bericht(self):
        value = self.cleaned_data["bericht"].replace("\r\n", "\n").replace("\r", "\n")
        if not value:
            raise forms.ValidationError(MESSAGE_REQUIRED)
        if len(value) > MAX_MESSAGE_LENGTH:
            raise forms.ValidationError(MESSAGE_TOO_LONG)
        return value
