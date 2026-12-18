"""The "Berichten" admin section: messages from the contact form, with a "new" counter in the menu."""

from datetime import datetime
from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect
from django.template.defaultfilters import linebreaksbr
from django.urls import path, reverse
from django.utils import timezone
from django.utils.functional import cached_property
from django.utils.html import format_html
from wagtail import hooks
from wagtail.admin.menu import MenuItem
from wagtail.admin.ui.components import Component
from wagtail.admin.ui.tables import TitleColumn
from wagtail.admin.views.generic import IndexView, InspectView
from wagtail.admin.viewsets.model import ModelViewSet
from wagtail.admin.widgets.button import HeaderButton
from wagtail.permission_policies import ModelPermissionPolicy

from core.dashboard import DashboardNotice

from . import notifications
from .models import ContactMessage

STATUS_LABEL = "Status wijzigen"


class MessagePermissionPolicy(ModelPermissionPolicy):
    """Messages only arrive through the public form: nobody adds them in the admin."""

    def user_has_permission(self, user, action):
        if action == "add":
            return False
        return super().user_has_permission(user, action)


class MessageMenuItem(MenuItem):
    """Shows how many messages are new, so a new message is noticed without opening the list."""

    def render_component(self, request):
        count = ContactMessage.objects.filter(status=ContactMessage.Status.NEW).count()
        original = self.label
        self.label = f"{original} ({count})" if count else original
        try:
            return super().render_component(request)
        finally:
            self.label = original


class MessageIndexView(IndexView):
    def _get_title_column(self, field_name, column_class=TitleColumn, **kwargs):
        # A row opens the full message; the edit form only holds the status.
        column_class = self._get_title_column_class(column_class)
        return self._get_custom_column(field_name, column_class, get_url=self.get_inspect_url, **kwargs)


class MessageInspectView(InspectView):
    template_name = "contact/admin/message_inspect.html"
    page_title = "Bericht"

    def get_field_display_value(self, field_name, field):
        value = super().get_field_display_value(field_name, field)
        if isinstance(value, datetime):
            # Wagtail's inspect template formats with |localize, which does not convert to Brussels time.
            return timezone.localtime(value)
        if field_name == "message" and value:
            # Keep the line breaks the visitor typed; linebreaksbr escapes the text first.
            return linebreaksbr(value)
        return "–" if value is None or value == "" else value

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["message"] = self.object
        context["can_retry"] = self.request.user.is_superuser and self.object.can_retry
        context["retry_url"] = reverse("berichten:retry", args=[self.object.pk])
        return context

    @cached_property
    def header_buttons(self):
        # The two things an editor does with a message, visible instead of hidden in the "…" menu (§6a).
        buttons = [
            HeaderButton(
                "Beantwoorden per e-mail",
                url=f"mailto:{self.object.email}?subject={quote('Je bericht aan de club')}",
                icon_name="mail",
                priority=10,
            )
        ]
        if edit_url := self.get_edit_url():
            buttons.append(HeaderButton(STATUS_LABEL, url=edit_url, icon_name="edit", priority=20))
        return buttons

    @cached_property
    def header_more_buttons(self):
        edit_url = self.get_edit_url()
        return [button for button in super().header_more_buttons if button.url != edit_url]


class MessageViewSet(ModelViewSet):
    model = ContactMessage
    icon = "mail"
    menu_label = "Berichten"
    menu_name = "berichten"
    menu_order = 250
    add_to_admin_menu = True
    form_fields = ["status"]
    inspect_view_enabled = True
    index_view_class = MessageIndexView
    inspect_view_class = MessageInspectView
    inspect_view_fields = [
        "received_at",
        "name",
        "email",
        "message",
        "status",
        "notification_status",
        "notification_attempts",
        "notified_at",
        "notification_error",
    ]
    list_display = [
        "received_at",
        "name",
        "email",
        "status",
        "notification_status",
    ]
    list_filter = ["status", "notification_status"]
    copy_view_enabled = False

    @cached_property
    def permission_policy(self):
        return MessagePermissionPolicy(self.model)

    @cached_property
    def menu_item_class(self):
        return MessageMenuItem

    def get_urlpatterns(self):
        return [*super().get_urlpatterns(), path("<int:pk>/opnieuw/", self.retry_view, name="retry")]

    def retry_view(self, request, pk):
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        if not request.user.is_superuser:
            messages.error(request, "Alleen een beheerder kan het versturen opnieuw proberen.")
            return redirect(reverse(f"{self.url_namespace}:index"))
        message = get_object_or_404(ContactMessage, pk=pk)
        if notifications.retry_failed(message.pk):
            messages.success(request, "De melding wordt binnen een minuut opnieuw geprobeerd.")
        else:
            messages.error(request, "Opnieuw proberen kan alleen als e-mail aanstaat en de melding mislukt is.")
        return redirect(reverse(f"{self.url_namespace}:inspect", args=[pk]))


message_viewset = MessageViewSet("berichten")


@hooks.register("register_admin_viewset")
def register_message_viewset():
    return message_viewset


class FailedNotificationsPanel(Component):
    """A warning for administrators when notification e-mails keep failing."""

    order = 50

    def render_html(self, parent_context=None):
        count = ContactMessage.objects.filter(notification_status=ContactMessage.Notification.FAILED).count()
        if not count:
            return ""
        url = reverse("berichten:index") + "?notification_status=failed"
        return format_html(
            '<section class="panel summary nice-padding" role="alert"><p><strong>Let op:</strong> '
            "bij {} bericht(en) is het versturen "
            'van de e-mailmelding mislukt. <a href="{}">Bekijk de berichten</a>.</p></section>',
            count,
            url,
        )


@hooks.register("construct_homepage_panels")
def add_failed_notifications_panel(request, panels):
    if request.user.is_superuser:
        panels.append(FailedNotificationsPanel())


@hooks.register("construct_homepage_panels")
def add_message_notices(request, panels):
    user = request.user
    if user.has_perm("contact.view_contactmessage"):
        count = ContactMessage.objects.filter(status=ContactMessage.Status.NEW).count()
        if count:
            panels.append(
                DashboardNotice(
                    "new-messages",
                    f"Nieuwe berichten ({count})",
                    "Via het contactformulier kwamen berichten binnen die nog niet beantwoord zijn.",
                    reverse("berichten:index") + "?status=new",
                    "Bekijk de nieuwe berichten",
                    order=5,
                )
            )
    if user.is_superuser and not settings.SMTP_ENABLED:
        panels.append(
            DashboardNotice(
                "mail-off",
                "E-mailmeldingen staan uit",
                "Er is nog geen e-mailaccount ingesteld. Nieuwe berichten komen alleen hier onder Berichten terecht, "
                "zonder e-mail naar de club. Wachtwoord vergeten via e-mail werkt ook nog niet.",
                order=40,
            )
        )
