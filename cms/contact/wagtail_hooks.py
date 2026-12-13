"""The "Berichten" admin section: messages from the contact form, with a "new" counter in the menu."""

from django.contrib import messages
from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect
from django.urls import path, reverse
from django.utils.functional import cached_property
from django.utils.html import format_html
from wagtail import hooks
from wagtail.admin.menu import MenuItem
from wagtail.admin.ui.components import Component
from wagtail.admin.views.generic import InspectView
from wagtail.admin.viewsets.model import ModelViewSet
from wagtail.admin.widgets import Button
from wagtail.permission_policies import ModelPermissionPolicy

from . import notifications
from .models import ContactMessage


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


class MessageInspectView(InspectView):
    template_name = "contact/admin/message_inspect.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["message"] = self.object
        context["can_retry"] = self.request.user.is_superuser and self.object.can_retry
        context["retry_url"] = reverse("berichten:retry", args=[self.object.pk])
        return context

    @cached_property
    def header_more_buttons(self):
        buttons = list(super().header_more_buttons)
        buttons.append(
            Button(
                "Beantwoorden per e-mail",
                url=f"mailto:{self.object.email}?subject=Je bericht aan de club",
                icon_name="mail",
                priority=5,
            )
        )
        return buttons


class MessageViewSet(ModelViewSet):
    model = ContactMessage
    icon = "mail"
    menu_label = "Berichten"
    menu_name = "berichten"
    menu_order = 300
    add_to_admin_menu = True
    form_fields = ["status"]
    inspect_view_enabled = True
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
