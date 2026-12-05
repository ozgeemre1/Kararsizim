from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction


class Poll(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="polls",
    )
    title = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)
    tiebreak_choice = models.ForeignKey(
        "Option",
        on_delete=models.SET_NULL,
        related_name="tiebreaked_polls",
        blank=True,
        null=True,
    )
    tiebreak_at = models.DateTimeField(blank=True, null=True)

    def clean(self):
        super().clean()
        if self.pk is not None:
            option_count = self.options.count()
            if not 2 <= option_count <= 5:
                raise ValidationError("A poll must have between 2 and 5 options.")

    def __str__(self):
        return self.title


class Option(models.Model):
    poll = models.ForeignKey(
        Poll,
        on_delete=models.CASCADE,
        related_name="options",
    )
    text = models.CharField(max_length=100)

    @property
    def percentage(self):
        vote_count = getattr(self, "vote_count", None)
        if vote_count is None:
            vote_count = self.votes.count()

        total_votes = getattr(self, "_poll_total_votes", None)
        if total_votes is None:
            total_votes = self.poll.options.aggregate(
                total=models.Count("votes")
            )["total"]
        if not total_votes:
            return 0
        return round(vote_count * 100 / total_votes, 1)

    def clean(self):
        super().clean()
        if not self.poll_id:
            return

        options = Option.objects.filter(poll_id=self.poll_id)
        if self.pk is not None:
            options = options.exclude(pk=self.pk)
        if options.count() >= 5:
            raise ValidationError(
                {"poll": "A poll cannot have more than 5 options."}
            )

    def save(self, *args, **kwargs):
        poll_ids = {self.poll_id} if self.poll_id else set()
        if self.pk is not None:
            old_poll_id = (
                Option.objects.filter(pk=self.pk)
                .values_list("poll_id", flat=True)
                .first()
            )
            if old_poll_id is not None:
                poll_ids.add(old_poll_id)

        with transaction.atomic():
            if poll_ids:
                list(
                    Poll.objects.select_for_update()
                    .filter(pk__in=poll_ids)
                    .order_by("pk")
                )
            if self.pk is not None:
                old_poll_id = (
                    Option.objects.filter(pk=self.pk)
                    .values_list("poll_id", flat=True)
                    .first()
                )
                if old_poll_id and old_poll_id != self.poll_id:
                    if Option.objects.filter(poll_id=old_poll_id).count() <= 2:
                        raise ValidationError(
                            {"poll": "A poll must keep at least 2 options."}
                        )

            self.full_clean()
            return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        with transaction.atomic():
            Poll.objects.select_for_update().get(pk=self.poll_id)
            if Option.objects.filter(poll_id=self.poll_id).count() <= 2:
                raise ValidationError("A poll must keep at least 2 options.")
            return super().delete(*args, **kwargs)

    def __str__(self):
        return self.text


class Vote(models.Model):
    USER_AGENT_MAX_LENGTH = 1000

    option = models.ForeignKey(
        Option,
        on_delete=models.CASCADE,
        related_name="votes",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="votes",
        blank=True,
        null=True,
    )
    ip_address = models.GenericIPAddressField(blank=True, null=True)
    user_agent = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        self.user_agent = (self.user_agent or "")[: self.USER_AGENT_MAX_LENGTH]
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"Vote for {self.option}"
