from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from polls.models import Option, Poll


DEMO_USERNAME = "demo"
DEMO_EMAIL = "demo@example.test"
DEMO_POLLS = (
    (
        "Hafta sonu kaçamağı için nereye gidelim?",
        ("Şile", "Ağva", "Sapanca"),
    ),
    (
        "Bir sonraki ekip yemeğinde ne yiyelim?",
        ("Pide", "Mantı", "Kebap", "Zeytinyağlılar"),
    ),
    (
        "Yeni bir hobi olarak hangisini deneyelim?",
        ("Seramik", "Fotoğrafçılık", "Doğa yürüyüşü"),
    ),
)


class Command(BaseCommand):
    help = "Create three reusable Turkish demo polls without votes."

    @transaction.atomic
    def handle(self, *args, **options):
        user_model = get_user_model()
        owner, created = user_model.objects.get_or_create(
            username=DEMO_USERNAME,
            defaults={"email": DEMO_EMAIL},
        )
        if created:
            owner.set_unusable_password()
            owner.save(update_fields=["password"])
        elif owner.email != DEMO_EMAIL or owner.has_usable_password():
            raise CommandError(
                "The existing demo account is not the expected non-login demo user."
            )

        for title, option_texts in DEMO_POLLS:
            poll, _ = Poll.objects.get_or_create(user=owner, title=title)
            existing_texts = set(poll.options.values_list("text", flat=True))
            if not existing_texts.issubset(option_texts):
                raise CommandError(
                    f"Demo poll {title!r} contains options outside the seed data."
                )
            for text in option_texts:
                Option.objects.get_or_create(poll=poll, text=text)

        self.stdout.write(
            self.style.SUCCESS(f"Ready: {len(DEMO_POLLS)} demo polls.")
        )
