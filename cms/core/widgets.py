from wagtail.admin.widgets import AdminTimeInput

TIME_STEP_MINUTES = 30


class HalfHourTimeInput(AdminTimeInput):
    """Wagtail's time picker with a choice every half hour instead of every hour (typing any time still works)."""

    def get_config(self):
        return {**super().get_config(), "step": TIME_STEP_MINUTES}
