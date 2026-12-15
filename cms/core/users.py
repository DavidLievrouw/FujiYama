"""The user management screens: our own forms (§9c.2) and "Aanmelding deblokkeren" for administrators (§9.3)."""

from axes.utils import reset as axes_reset
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.functional import cached_property
from wagtail.admin.ui.tables import BooleanColumn, Column
from wagtail.admin.widgets import Button
from wagtail.users.views import users as wagtail_users

from .bootstrap import EDITOR_GROUP
from .forms import UserCreationForm, UserEditForm
from .models import User

UNLOCK_LABEL = "Aanmelding deblokkeren"


def can_unlock(user) -> bool:
    """Only a signed-in administrator who passed the second factor in this session (R42, §9.3)."""
    return bool(user.is_authenticated and user.is_superuser and user.is_verified())


class YesNoColumn(BooleanColumn):
    """Wagtail's BooleanColumn reads "True"/"False" to screen readers; ours says "Ja"/"Nee"."""

    cell_template_name = "core/admin/yes_no_cell.html"


def role_label(user) -> str:
    if user.is_superuser:
        return "Beheerder"
    return "Redacteur" if user.groups.filter(name=EDITOR_GROUP).exists() else "–"


class UserIndexView(wagtail_users.IndexView):
    @cached_property
    def columns(self):
        columns = []
        for column in super().columns:
            if column.name == "is_superuser":
                column = Column("role", label="Rol", accessor=role_label, classname="level", width="10%")
            elif column.name == "is_active":
                column = YesNoColumn("is_active", label="Actief", sort_key="is_active", classname="status", width="10%")
            columns.append(column)
        return columns


class UserEditView(wagtail_users.EditView):
    @cached_property
    def header_more_buttons(self):
        buttons = list(super().header_more_buttons)
        if can_unlock(self.request.user):
            buttons.append(
                Button(
                    UNLOCK_LABEL,
                    url=reverse("wagtailusers_users:unlock", args=[self.object.pk]),
                    icon_name="lock-open",
                    priority=40,
                )
            )
        return buttons


class UserViewSet(wagtail_users.UserViewSet):
    index_view_class = UserIndexView
    edit_view_class = UserEditView

    def get_form_class(self, for_update=False):
        # Wagtail 7 ignores the old WAGTAIL_USER_*_FORM settings: the forms are chosen here.
        return UserEditForm if for_update else UserCreationForm

    def get_urlpatterns(self):
        return [*super().get_urlpatterns(), path("<int:pk>/deblokkeren/", self.unlock_view, name="unlock")]

    def unlock_view(self, request, pk):
        if not can_unlock(request.user):
            raise PermissionDenied
        account = get_object_or_404(User, pk=pk)
        edit_url = reverse("wagtailusers_users:edit", args=[account.pk])
        if request.method == "POST":
            # Never reset with an empty username: Axes would then remove the blocks of every account.
            if not account.email:
                messages.error(request, "Deze gebruiker heeft geen e-mailadres; er is niets te deblokkeren.")
                return redirect(edit_url)
            removed = axes_reset(username=account.email)
            if removed:
                messages.success(request, f"{account.get_full_name() or account.email} kan zich opnieuw aanmelden.")
            else:
                messages.info(request, f"{account.get_full_name() or account.email} was niet geblokkeerd.")
            return redirect(edit_url)
        return TemplateResponse(
            request,
            "core/admin/unlock_user.html",
            {"account": account, "edit_url": edit_url, "page_title": UNLOCK_LABEL},
        )
