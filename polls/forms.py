from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.core.exceptions import ValidationError

from .utils import clear_login_failures, record_login_failure


class BruteForceProtectedAuthenticationForm(AuthenticationForm):
    def clean(self):
        username = self.data.get(self.username_field.name, "")
        password = self.data.get("password", "")
        try:
            cleaned_data = super().clean()
        except ValidationError:
            if username and password:
                record_login_failure(self.request, username)
            raise

        if username and password:
            clear_login_failures(self.request, username)
        return cleaned_data


class PollCreationForm(forms.Form):
    title = forms.CharField(max_length=200, label="Poll question")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for index in range(1, 6):
            self.fields[f"option_{index}"] = forms.CharField(
                max_length=100,
                required=False,
                label=f"Option {index}",
                widget=forms.TextInput(attrs={"aria-describedby": "options-help"}),
            )

    def clean(self):
        cleaned_data = super().clean()
        options = [
            cleaned_data.get(f"option_{index}", "").strip()
            for index in range(1, 6)
        ]
        options = [option for option in options if option]
        if not 2 <= len(options) <= 5:
            raise forms.ValidationError("Enter between 2 and 5 poll options.")
        cleaned_data["options"] = options
        return cleaned_data


class RegistrationForm(UserCreationForm):
    email = forms.EmailField(required=True, label="Email")

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ("username", "email")
