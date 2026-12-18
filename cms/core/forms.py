import struct

from django import forms
from django.utils.translation import gettext_lazy as _
from PIL import Image as PillowImage
from PIL import UnidentifiedImageError
from wagtail.admin.forms.auth import LoginForm as WagtailLoginForm
from wagtail.images.fields import WagtailImageField
from wagtail.images.forms import BaseImageForm
from wagtail.users.forms import UserCreationForm as WagtailUserCreationForm
from wagtail.users.forms import UserEditForm as WagtailUserEditForm

MAX_IMAGE_SIDE = 4000


class DamageSafeImageField(WagtailImageField):
    """Wagtail decodes the whole picture to count its pixels and lets a damaged file escape as a server error."""

    def check_image_pixel_size(self, f):
        try:
            super().check_image_pixel_size(f)
        except (OSError, SyntaxError, ValueError, struct.error, PillowImage.DecompressionBombError) as exc:
            raise forms.ValidationError(_("Dit bestand is geen geldige foto."), code="invalid_image") from exc


class ClubImageForm(BaseImageForm):
    """Wagtail already checks the type and file size; this adds the longest-side limit (R21) and a clear refusal of
    damaged files."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields.get("file")
        if isinstance(field, WagtailImageField):
            field.__class__ = DamageSafeImageField  # same state, only the pixel check is guarded

    def clean_file(self):
        upload = self.cleaned_data["file"]
        if hasattr(upload, "seek") and hasattr(upload, "read"):
            try:
                upload.seek(0)
                width, height = PillowImage.open(upload).size
            except (UnidentifiedImageError, OSError):
                raise forms.ValidationError(_("Dit bestand is geen geldige foto.")) from None
            finally:
                upload.seek(0)
            if max(width, height) > MAX_IMAGE_SIDE:
                raise forms.ValidationError(
                    _(
                        "Deze foto is te groot (%(width)s × %(height)s pixels). "
                        "Maak hem kleiner dan %(max)s pixels aan de langste kant."
                    )
                    % {"width": width, "height": height, "max": MAX_IMAGE_SIDE}
                )
        return upload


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
