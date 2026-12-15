from django import forms
from django.contrib.auth.forms import AuthenticationForm

from .models import Event


class BootstrapFormMixin:
    """Adds the Bootstrap `form-control` class to every field widget."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            existing = field.widget.attrs.get("class", "")
            field.widget.attrs["class"] = f"{existing} form-control".strip()


class LoginForm(BootstrapFormMixin, AuthenticationForm):
    pass


class EventForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Event
        fields = ("title", "date", "start_time", "end_time", "description")
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "Event title"}),
            "date": forms.DateInput(
                attrs={"type": "date"}, format="%Y-%m-%d"
            ),
            "start_time": forms.TimeInput(
                attrs={"type": "time"}, format="%H:%M"
            ),
            "end_time": forms.TimeInput(
                attrs={"type": "time"}, format="%H:%M"
            ),
            "description": forms.Textarea(attrs={"rows": 3}),
        }

    def clean(self):
        cleaned_data = super().clean()
        start = cleaned_data.get("start_time")
        end = cleaned_data.get("end_time")
        if start and end and end <= start:
            self.add_error("end_time", "End time must be after the start time.")
        return cleaned_data
