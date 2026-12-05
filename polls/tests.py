from datetime import timedelta
from time import sleep
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.conf import settings
from django.core.cache import caches
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.forms.models import inlineformset_factory
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .admin import OptionInline
from .forms import PollCreationForm
from .models import Option, Poll, Vote
from .utils import (
    get_client_ip,
    login_failure_limit_reached,
    record_login_failure,
)


class PollModelTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="owner")
        self.poll = Poll.objects.create(user=self.user, title="Where to go?")

    def add_options(self, count):
        return [
            Option.objects.create(poll=self.poll, text=f"Option {index}")
            for index in range(count)
        ]

    def test_poll_requires_two_to_five_options(self):
        with self.assertRaises(ValidationError):
            self.poll.full_clean()

        self.add_options(2)
        self.poll.full_clean()

        Option.objects.create(poll=self.poll, text="Third option")
        Option.objects.create(poll=self.poll, text="Fourth option")
        Option.objects.create(poll=self.poll, text="Fifth option")
        self.poll.full_clean()

    def test_poll_validation_rejects_more_than_five_options(self):
        self.add_options(5)
        with self.assertRaises(ValidationError):
            Option.objects.create(poll=self.poll, text="Sixth option")

    def test_option_text_is_limited_to_100_characters(self):
        with self.assertRaises(ValidationError):
            Option.objects.create(poll=self.poll, text="x" * 101)

    def test_option_percentage_is_zero_without_votes_and_rounded_with_votes(self):
        first, second = self.add_options(2)
        self.assertEqual(first.percentage, 0)
        self.assertEqual(second.percentage, 0)

        Vote.objects.create(option=first)
        Vote.objects.create(option=first)
        Vote.objects.create(option=second)

        self.assertEqual(first.percentage, 66.7)
        self.assertEqual(second.percentage, 33.3)

    def test_poll_cannot_be_left_with_fewer_than_two_options(self):
        first, _second = self.add_options(2)
        with self.assertRaises(ValidationError):
            first.delete()

    def test_option_admin_inline_validates_two_to_five_options(self):
        self.assertEqual(OptionInline.min_num, 2)
        self.assertEqual(OptionInline.max_num, 5)
        self.assertTrue(OptionInline.validate_min)
        self.assertTrue(OptionInline.validate_max)

        formset_class = inlineformset_factory(
            Poll,
            Option,
            fields=("text",),
            extra=0,
            min_num=OptionInline.min_num,
            max_num=OptionInline.max_num,
            validate_min=OptionInline.validate_min,
            validate_max=OptionInline.validate_max,
        )

        def make_formset(count):
            data = {
                "options-TOTAL_FORMS": str(count),
                "options-INITIAL_FORMS": "0",
                "options-MIN_NUM_FORMS": "2",
                "options-MAX_NUM_FORMS": "5",
            }
            data.update(
                {
                    f"options-{index}-text": f"Option {index}"
                    for index in range(count)
                }
            )
            return formset_class(data, instance=self.poll, prefix="options")

        self.assertFalse(make_formset(1).is_valid())
        self.assertTrue(make_formset(2).is_valid())
        self.assertFalse(make_formset(6).is_valid())

    def test_poll_option_and_vote_are_registered_in_admin(self):
        self.assertIn(Poll, admin.site._registry)
        self.assertIn(Option, admin.site._registry)
        self.assertIn(Vote, admin.site._registry)


class VoteModelTests(TestCase):
    def test_vote_can_store_an_optional_user_and_truncates_optional_user_agent(self):
        user = get_user_model().objects.create_user(username="voter")
        poll = Poll.objects.create(user=user, title="Question")
        option = Option.objects.create(poll=poll, text="Answer")
        Vote.objects.create(
            option=option,
            ip_address="192.0.2.1",
            user_agent="u" * (Vote.USER_AGENT_MAX_LENGTH + 20),
        )

        vote = Vote.objects.get()
        self.assertEqual(vote.ip_address, "192.0.2.1")
        self.assertIsNone(vote.user)
        self.assertEqual(len(vote.user_agent), Vote.USER_AGENT_MAX_LENGTH)
        self.assertTrue(vote.created_at)

    def test_vote_user_agent_can_be_empty(self):
        user = get_user_model().objects.create_user(username="voter")
        poll = Poll.objects.create(user=user, title="Question")
        option = Option.objects.create(poll=poll, text="Answer")
        vote = Vote.objects.create(option=option)

        self.assertEqual(vote.user_agent, "")
        self.assertIsNone(vote.ip_address)


class AuthenticationPrivacyTests(TestCase):
    email = "private-address@example.test"

    def test_registration_creates_user_without_echoing_email(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "new-user",
                "email": self.email,
                "password1": "A-strong-password-934!",
                "password2": "A-strong-password-934!",
            },
        )

        self.assertRedirects(response, reverse("login"))
        user = get_user_model().objects.get(username="new-user")
        self.assertEqual(user.email, self.email)
        self.assertTrue(user.check_password("A-strong-password-934!"))
        self.assertNotIn(self.email, response.content.decode())

    def test_registration_template_does_not_echo_submitted_email(self):
        get_user_model().objects.create_user(username="taken")

        response = self.client.post(
            reverse("register"),
            {
                "username": "taken",
                "email": self.email,
                "password1": "A-strong-password-934!",
                "password2": "A-strong-password-934!",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, self.email)

    def test_registration_and_login_forms_require_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.get(reverse("register"))
        self.assertEqual(
            client.post(
                reverse("register"),
                {
                    "username": "csrf-registration",
                    "email": self.email,
                    "password1": "A-strong-password-934!",
                    "password2": "A-strong-password-934!",
                },
            ).status_code,
            403,
        )

        user = get_user_model().objects.create_user(
            username="csrf-login",
            password="A-strong-password-934!",
        )
        client.get(reverse("login"))
        self.assertEqual(
            client.post(
                reverse("login"),
                {"username": user.username, "password": "A-strong-password-934!"},
            ).status_code,
            403,
        )

    def test_login_and_account_responses_do_not_expose_email(self):
        user = get_user_model().objects.create_user(
            username="private-user",
            email=self.email,
            password="A-strong-password-934!",
        )
        response = self.client.post(
            reverse("login"),
            {"username": user.username, "password": "A-strong-password-934!"},
        )

        self.assertRedirects(response, reverse("account"))
        account_response = self.client.get(reverse("account"))
        self.assertContains(account_response, user.username)
        self.assertNotContains(account_response, self.email)

    def test_logout_requires_csrf_protected_post(self):
        client = Client(enforce_csrf_checks=True)
        user = get_user_model().objects.create_user(
            username="csrf-user",
            email=self.email,
            password="A-strong-password-934!",
        )
        client.force_login(user)

        self.assertEqual(client.get(reverse("logout")).status_code, 405)
        self.assertEqual(client.post(reverse("logout")).status_code, 403)

        account_response = client.get(reverse("account"))
        csrf_token = account_response.cookies["csrftoken"].value
        response = client.post(
            reverse("logout"),
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertRedirects(response, reverse("login"))
        self.assertNotIn(self.email, response.content.decode())
        self.assertEqual(client.get(reverse("account")).status_code, 302)


class PublicPollVotingTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user(
            username="poll-owner",
            email="owner-private@example.test",
        )
        self.poll = Poll.objects.create(user=self.owner, title="Pick a place")
        self.options = [
            Option.objects.create(poll=self.poll, text=text)
            for text in ("Mountains", "Beach")
        ]

    def test_homepage_lists_valid_polls_with_username_only(self):
        response = self.client.get(reverse("home"))

        self.assertContains(response, self.poll.title)
        self.assertContains(
            response,
            f'href="{reverse("poll-detail", args=[self.poll.pk])}"',
        )
        self.assertContains(response, self.owner.username)
        self.assertNotContains(response, self.owner.email)

        incomplete = Poll.objects.create(user=self.owner, title="Not ready")
        Option.objects.create(poll=incomplete, text="Only option")
        self.assertNotContains(self.client.get(reverse("home")), incomplete.title)

    def test_detail_shows_options_and_initial_vote_form_with_csrf(self):
        response = self.client.get(reverse("poll-detail", args=[self.poll.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("Location", response.headers)
        self.assertContains(response, self.options[0].text)
        self.assertContains(response, self.options[1].text)
        self.assertContains(response, 'name="csrfmiddlewaretoken"')
        self.assertContains(response, "polls/voting.js")
        self.assertContains(response, 'id="copy-poll-link"')
        self.assertContains(response, "polls/share.js")
        self.assertContains(response, '<span class="result-percentage">0</span>')
        self.assertContains(response, 'class="result-votes">0</span> Oy')
        self.assertContains(response, 'role="progressbar"')
        self.assertContains(response, 'aria-valuenow="0"')
        self.assertNotContains(response, self.owner.email)

    def test_theme_controls_and_prepaint_script_are_shared_across_pages(self):
        voter = get_user_model().objects.create_user(username="theme-user")
        self.client.force_login(voter)
        paths = (
            reverse("home"),
            reverse("poll-detail", args=[self.poll.pk]),
            reverse("poll-create"),
            reverse("my-polls"),
            reverse("account"),
            reverse("login"),
            reverse("register"),
        )

        for path in paths:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'id="theme-toggle"')
                self.assertContains(response, 'src="/static/polls/theme.js"')
                content = response.content.decode()
                self.assertLess(
                    content.index('localStorage.getItem("kararsizim-theme")'),
                    content.index('href="/static/polls/site.css"'),
                )

    def test_vote_returns_updated_percentages_without_using_ip_headers(self):
        response = self.client.post(
            reverse("cast-vote", args=[self.poll.pk]),
            {"option": self.options[0].pk},
            REMOTE_ADDR="192.0.2.10",
            HTTP_X_FORWARDED_FOR="198.51.100.9",
            HTTP_USER_AGENT="Test browser",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "results": [
                    {
                        "id": self.options[0].pk,
                        "text": "Mountains",
                        "votes": 1,
                        "percentage": 100.0,
                    },
                    {
                        "id": self.options[1].pk,
                        "text": "Beach",
                        "votes": 0,
                        "percentage": 0,
                    },
                ],
                "total_votes": 1,
            },
        )
        vote = Vote.objects.get()
        self.assertIsNone(vote.ip_address)
        self.assertEqual(vote.user_agent, "Test browser")

        second_response = Client().post(
            reverse("cast-vote", args=[self.poll.pk]),
            {"option": self.options[1].pk},
            REMOTE_ADDR="192.0.2.10",
        )
        self.assertEqual(second_response.status_code, 200)
        self.assertEqual(
            [result["percentage"] for result in second_response.json()["results"]],
            [50.0, 50.0],
        )

    def test_anonymous_vote_is_persisted(self):
        response = self.client.post(
            reverse("cast-vote", args=[self.poll.pk]),
            {"option": self.options[0].pk},
            REMOTE_ADDR="192.0.2.9",
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("Location", response.headers)
        self.assertFalse(self.client.session.get("_auth_user_id"))
        vote = Vote.objects.get()
        self.assertEqual(vote.option, self.options[0])
        self.assertIsNone(vote.ip_address)

    def test_repeat_vote_from_same_session_is_rejected(self):
        vote_url = reverse("cast-vote", args=[self.poll.pk])
        first = self.client.post(
            vote_url, {"option": self.options[0].pk}, REMOTE_ADDR="192.0.2.11"
        )
        second = self.client.post(
            vote_url, {"option": self.options[1].pk}, REMOTE_ADDR="192.0.2.11"
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 409)
        self.assertEqual(second.json()["error"], "Bu ankette zaten oy kullandınız.")
        self.assertEqual(second.json()["total_votes"], 1)
        self.assertEqual(Vote.objects.count(), 1)

    def test_session_voter_cannot_vote_again_after_ip_changes(self):
        vote_url = reverse("cast-vote", args=[self.poll.pk])
        first = self.client.post(
            vote_url,
            {"option": self.options[0].pk},
            REMOTE_ADDR="192.0.2.31",
        )
        second = self.client.post(
            vote_url,
            {"option": self.options[1].pk},
            REMOTE_ADDR="192.0.2.32",
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 409)
        self.assertEqual(second.json()["error"], "Bu ankette zaten oy kullandınız.")
        self.assertEqual(Vote.objects.count(), 1)

    def test_session_voter_sees_results_and_turkish_notice(self):
        self.client.post(
            reverse("cast-vote", args=[self.poll.pk]),
            {"option": self.options[0].pk},
            REMOTE_ADDR="192.0.2.33",
        )

        response = self.client.get(
            reverse("poll-detail", args=[self.poll.pk]),
            REMOTE_ADDR="192.0.2.34",
        )

        self.assertContains(response, "Bu ankette zaten oy kullandınız.")
        self.assertContains(response, 'id="poll-results"')
        self.assertNotContains(response, 'id="vote-form" method="post"')

    def test_separate_sessions_with_same_ip_can_each_vote(self):
        vote_url = reverse("cast-vote", args=[self.poll.pk])
        first = Client().post(
            vote_url,
            {"option": self.options[0].pk},
            REMOTE_ADDR="192.0.2.18",
        )
        second_client = Client()
        second = second_client.post(
            vote_url,
            {"option": self.options[1].pk},
            REMOTE_ADDR="192.0.2.18",
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(Vote.objects.count(), 2)

    def test_cookie_prevents_anonymous_repeat_vote(self):
        vote_url = reverse("cast-vote", args=[self.poll.pk])
        first = Client().post(
            vote_url,
            {"option": self.options[0].pk},
            REMOTE_ADDR="",
        )
        self.assertEqual(first.status_code, 200)
        client = Client()
        client.cookies[f"voted-poll-{self.poll.pk}"] = "1"
        second = client.post(
            vote_url,
            {"option": self.options[1].pk},
            REMOTE_ADDR="",
        )

        self.assertEqual(second.status_code, 409)
        self.assertEqual(Vote.objects.count(), 1)

        response = client.get(
            reverse("poll-detail", args=[self.poll.pk]),
        )
        self.assertContains(response, "Bu ankette zaten oy kullandınız.")
        self.assertNotContains(response, 'id="vote-form" method="post"')

    def test_vote_does_not_require_or_consult_ip_headers(self):
        response = self.client.post(
            reverse("cast-vote", args=[self.poll.pk]),
            {"option": self.options[0].pk},
            REMOTE_ADDR="",
            HTTP_X_VERCEL_FORWARDED_FOR="invalid, shared-proxy-ip",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(Vote.objects.get().ip_address)

    def test_option_must_belong_to_poll(self):
        vote_url = reverse("cast-vote", args=[self.poll.pk])
        other_user = get_user_model().objects.create_user(username="other-owner")
        other_poll = Poll.objects.create(user=other_user, title="Another poll")
        other_option = Option.objects.create(poll=other_poll, text="Other")
        Option.objects.create(poll=other_poll, text="Other 2")

        invalid = self.client.post(
            vote_url,
            {"option": other_option.pk},
            REMOTE_ADDR="192.0.2.13",
        )
        valid = Client().post(
            vote_url,
            {"option": self.options[1].pk},
            REMOTE_ADDR="192.0.2.14",
        )

        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(valid.status_code, 200)
        self.assertEqual(Vote.objects.count(), 1)

    def test_each_authenticated_user_can_vote_once_while_same_user_is_blocked(self):
        first_user = get_user_model().objects.create_user(username="first-voter")
        second_user = get_user_model().objects.create_user(username="second-voter")
        first_client = Client()
        first_client.cookies[f"voted-poll-{self.poll.pk}"] = "1"
        first_client.session["voted_poll_ids"] = [str(self.poll.pk)]
        first_client.session.save()
        first_client.force_login(first_user)
        second_client = Client()
        second_client.force_login(second_user)
        vote_url = reverse("cast-vote", args=[self.poll.pk])

        first = first_client.post(
            vote_url,
            {"option": self.options[0].pk},
            REMOTE_ADDR="10.0.0.1",
            HTTP_X_VERCEL_FORWARDED_FOR="shared-proxy-address",
        )
        second_user_vote = second_client.post(
            vote_url,
            {"option": self.options[1].pk},
            REMOTE_ADDR="10.0.0.1",
            HTTP_X_VERCEL_FORWARDED_FOR="shared-proxy-address",
        )
        repeat_client = Client()
        repeat_client.force_login(first_user)
        first_user_repeat = repeat_client.post(
            vote_url,
            {"option": self.options[1].pk},
            REMOTE_ADDR="10.0.0.1",
            HTTP_X_VERCEL_FORWARDED_FOR="shared-proxy-address",
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second_user_vote.status_code, 200)
        self.assertEqual(first_user_repeat.status_code, 409)
        self.assertSetEqual(
            set(Vote.objects.values_list("user_id", flat=True)),
            {first_user.pk, second_user.pk},
        )

    def test_vote_requires_post_and_csrf(self):
        vote_url = reverse("cast-vote", args=[self.poll.pk])
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.get(vote_url).status_code, 405)
        self.assertEqual(
            client.post(vote_url, {"option": self.options[0].pk}).status_code,
            403,
        )

        detail_response = client.get(reverse("poll-detail", args=[self.poll.pk]))
        csrf_token = detail_response.cookies["csrftoken"].value
        accepted = client.post(
            vote_url,
            {"option": self.options[0].pk, "csrfmiddlewaretoken": csrf_token},
        )
        self.assertEqual(accepted.status_code, 200)

    def test_logged_in_repeat_voter_sees_results_instead_of_vote_form(self):
        user = get_user_model().objects.create_user(username="repeat-voter")
        Vote.objects.create(option=self.options[0], user=user)
        self.client.force_login(user)

        response = self.client.get(
            reverse("poll-detail", args=[self.poll.pk]),
        )

        self.assertContains(response, "id=\"poll-results\"")
        self.assertNotContains(response, 'id="vote-form" method="post"')

    def test_home_page_poll_card_title_links_to_detail(self):
        response = self.client.get(reverse("home"))

        self.assertContains(
            response,
            f'<a class="poll-card-link" href="{reverse("poll-detail", args=[self.poll.pk])}">',
        )


class TiebreakTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user(username="tiebreak-owner")
        self.poll = Poll.objects.create(user=self.owner, title="Pick a place")
        self.options = [
            Option.objects.create(poll=self.poll, text=text)
            for text in ("Mountains", "Beach")
        ]
        self.url = reverse("cast-tiebreak", args=[self.poll.pk])

    def test_owner_can_tiebreak_among_leaders_and_only_once(self):
        for option in self.options:
            Vote.objects.create(option=option)
            Vote.objects.create(option=option)
        third_option = Option.objects.create(poll=self.poll, text="City")
        Vote.objects.create(option=third_option)
        self.client.force_login(self.owner)

        with patch(
            "polls.views.secrets.choice",
            side_effect=lambda candidates: candidates[-1],
        ) as choose:
            response = self.client.post(self.url)

        self.assertEqual(response.status_code, 302)
        choose.assert_called_once()
        self.assertCountEqual(
            [option.pk for option in choose.call_args.args[0]],
            [option.pk for option in self.options],
        )
        self.poll.refresh_from_db()
        chosen_option_id = self.poll.tiebreak_choice_id
        self.assertIn(chosen_option_id, [option.pk for option in self.options])
        self.assertIsNotNone(self.poll.tiebreak_at)
        response = self.client.get(response["Location"])
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Kararı verildi:")
        self.assertContains(response, "tiebreak-coin")
        self.assertContains(response, 'class="result-row result-row-winner"')

        with patch("polls.views.secrets.choice") as choose_again:
            repeated = self.client.post(self.url)

        self.assertEqual(repeated.status_code, 302)
        choose_again.assert_not_called()
        repeated = self.client.get(repeated["Location"])
        self.poll.refresh_from_db()
        self.assertEqual(self.poll.tiebreak_choice_id, chosen_option_id)
        self.assertContains(repeated, "daha önce atıldı")

    def test_no_votes_allows_a_card_style_tiebreak(self):
        third_option = Option.objects.create(poll=self.poll, text="City")
        self.client.force_login(self.owner)

        with patch(
            "polls.views.secrets.choice",
            side_effect=lambda candidates: candidates[0],
        ) as choose:
            response = self.client.post(self.url)

        self.assertEqual(response.status_code, 302)
        self.assertCountEqual(
            [option.pk for option in choose.call_args.args[0]],
            [option.pk for option in (*self.options, third_option)],
        )
        response = self.client.get(response["Location"])
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "tiebreak-card")
        self.poll.refresh_from_db()
        self.assertIn(
            self.poll.tiebreak_choice_id,
            [option.pk for option in (*self.options, third_option)],
        )

    def test_tiebreak_is_rejected_when_there_is_no_lead_tie(self):
        Vote.objects.create(option=self.options[0])
        self.client.force_login(self.owner)

        response = self.client.post(self.url, follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "yalnızca oy yoksa")
        self.poll.refresh_from_db()
        self.assertIsNone(self.poll.tiebreak_choice_id)
        self.assertIsNone(self.poll.tiebreak_at)

    def test_tiebreak_button_is_visible_only_to_owner_when_eligible(self):
        response = self.client.get(reverse("poll-detail", args=[self.poll.pk]))
        self.assertNotContains(response, "data-tiebreak-form")

        self.client.force_login(self.owner)
        owner_response = self.client.get(
            reverse("poll-detail", args=[self.poll.pk])
        )
        self.assertContains(owner_response, "data-tiebreak-form")

        Vote.objects.create(option=self.options[0])
        ineligible_response = self.client.get(
            reverse("poll-detail", args=[self.poll.pk])
        )
        self.assertNotContains(ineligible_response, "data-tiebreak-form")

    def test_only_the_owner_can_tiebreak_and_request_must_be_post_with_csrf(self):
        other_user = get_user_model().objects.create_user(username="other-user")
        self.client.force_login(other_user)
        self.assertEqual(self.client.post(self.url).status_code, 403)

        owner_client = Client(enforce_csrf_checks=True)
        owner_client.force_login(self.owner)
        self.assertEqual(owner_client.get(self.url).status_code, 405)
        self.assertEqual(owner_client.post(self.url).status_code, 403)


@override_settings(
    RATELIMIT_ENABLE=True,
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        }
    },
)
class RateLimitTests(TestCase):
    def setUp(self):
        caches["default"].clear()
        self.owner = get_user_model().objects.create_user(username="limit-owner")
        self.poll = Poll.objects.create(user=self.owner, title="Rate limit test")
        self.options = [
            Option.objects.create(poll=self.poll, text=text)
            for text in ("One", "Two")
        ]

    def test_vote_endpoint_returns_turkish_429_after_ten_posts_from_same_ip(self):
        url = reverse("cast-vote", args=[self.poll.pk])
        for _ in range(10):
            response = self.client.post(url, {"option": self.options[0].pk})
            self.assertNotEqual(response.status_code, 429)

        response = self.client.post(url, {"option": self.options[0].pk})

        self.assertEqual(response.status_code, 429)
        self.assertContains(response, "Çok hızlı gidiyorsun, biraz bekle", status_code=429)

    def test_poll_creation_is_limited_to_five_posts_per_user_per_hour(self):
        self.client.force_login(self.owner)
        url = reverse("poll-create")
        for _ in range(5):
            response = self.client.post(url, {})
            self.assertNotEqual(response.status_code, 429)

        response = self.client.post(url, {})

        self.assertEqual(response.status_code, 429)
        self.assertContains(response, "Çok hızlı gidiyorsun, biraz bekle", status_code=429)

    def test_poll_creation_uses_ip_key_for_anonymous_requests(self):
        url = reverse("poll-create")
        for _ in range(5):
            response = self.client.post(url, {})
            self.assertEqual(response.status_code, 302)

        response = self.client.post(url, {})

        self.assertEqual(response.status_code, 429)

    def test_poll_creation_user_limits_do_not_share_a_bucket(self):
        url = reverse("poll-create")
        self.client.force_login(self.owner)
        for _ in range(5):
            self.client.post(url, {})

        other_client = Client()
        other_user = get_user_model().objects.create_user(username="other-limit-owner")
        other_client.force_login(other_user)
        response = other_client.post(url, {})

        self.assertNotEqual(response.status_code, 429)

    def test_tiebreak_endpoint_is_limited_to_five_posts_per_user_per_minute(self):
        self.client.force_login(self.owner)
        url = reverse("cast-tiebreak", args=[self.poll.pk])
        for _ in range(5):
            response = self.client.post(url)
            self.assertNotEqual(response.status_code, 429)

        response = self.client.post(url)

        self.assertEqual(response.status_code, 429)
        self.assertContains(response, "Çok hızlı gidiyorsun, biraz bekle", status_code=429)

    def test_login_endpoint_is_limited_to_ten_posts_per_ip_per_minute(self):
        requests = (
            (reverse("login"), {"username": "unknown", "password": "invalid"}),
            (reverse("register"), {}),
        )
        for url, data in requests:
            with self.subTest(url=url):
                caches["default"].clear()
                for attempt in range(10):
                    attempt_data = (
                        {**data, "username": f"unknown-{attempt}"}
                        if url == reverse("login")
                        else data
                    )
                    response = self.client.post(
                        url,
                        attempt_data,
                        REMOTE_ADDR="192.0.2.200",
                    )
                    self.assertNotEqual(response.status_code, 429)

                response = self.client.post(
                    url,
                    data,
                    REMOTE_ADDR="192.0.2.200",
                )

                self.assertEqual(response.status_code, 429)
                self.assertContains(
                    response,
                    "Çok hızlı gidiyorsun, biraz bekle",
                    status_code=429,
                )

    def test_login_is_limited_after_five_failed_attempts_per_username_and_ip(self):
        url = reverse("login")
        for _ in range(5):
            response = self.client.post(
                url, {"username": "target-user", "password": "invalid"}
            )
            self.assertEqual(response.status_code, 200)

        response = self.client.post(
            url, {"username": "target-user", "password": "invalid"}
        )

        self.assertEqual(response.status_code, 429)

    def test_login_failure_limit_is_scoped_to_username_and_ip(self):
        url = reverse("login")
        for _ in range(5):
            self.client.post(
                url,
                {"username": "target-user", "password": "invalid"},
                REMOTE_ADDR="192.0.2.10",
            )

        other_ip_response = self.client.post(
            url,
            {"username": "target-user", "password": "invalid"},
            REMOTE_ADDR="192.0.2.11",
        )
        self.assertEqual(other_ip_response.status_code, 200)

        other_user = get_user_model().objects.create_user(
            username="other-target",
            password="A-strong-password-934!",
        )
        other_user_response = self.client.post(
            url,
            {"username": other_user.username, "password": "A-strong-password-934!"},
            REMOTE_ADDR="192.0.2.10",
        )
        self.assertRedirects(other_user_response, reverse("account"))

    def test_successful_login_clears_failed_attempt_count(self):
        url = reverse("login")
        username = "reset-counter-user"
        password = "A-strong-password-934!"
        get_user_model().objects.create_user(username=username, password=password)

        for _ in range(2):
            self.client.post(url, {"username": username, "password": "invalid"})
        success = self.client.post(url, {"username": username, "password": password})
        self.assertRedirects(success, reverse("account"))

        for _ in range(5):
            response = self.client.post(url, {"username": username, "password": "invalid"})
            self.assertEqual(response.status_code, 200)

        blocked = self.client.post(url, {"username": username, "password": "invalid"})
        self.assertEqual(blocked.status_code, 429)

    @override_settings(LOGIN_FAILURE_WINDOW_SECONDS=1)
    def test_login_failure_lockout_expires_after_configured_window(self):
        request = RequestFactory().post(
            "/accounts/login/",
            {"username": "expiring-user"},
            REMOTE_ADDR="192.0.2.22",
        )
        for _ in range(settings.LOGIN_FAILURE_LIMIT):
            record_login_failure(request, "expiring-user")

        self.assertTrue(login_failure_limit_reached(request, "expiring-user"))
        sleep(1.1)
        self.assertFalse(login_failure_limit_reached(request, "expiring-user"))

    def test_client_ip_uses_first_forwarded_address_and_trusted_vercel_header(self):
        factory = RequestFactory()
        with override_settings(TRUST_VERCEL_IP_HEADERS=False):
            request = factory.get(
                "/",
                HTTP_X_FORWARDED_FOR="198.51.100.10, 203.0.113.5",
                REMOTE_ADDR="192.0.2.1",
            )
            self.assertEqual(get_client_ip(request), "198.51.100.10")

        with override_settings(TRUST_VERCEL_IP_HEADERS=True):
            request = factory.get(
                "/",
                HTTP_X_FORWARDED_FOR="198.51.100.10",
                HTTP_X_VERCEL_FORWARDED_FOR="203.0.113.8, 192.0.2.5",
                REMOTE_ADDR="192.0.2.1",
            )
            self.assertEqual(get_client_ip(request), "203.0.113.8")

        request = factory.get("/", REMOTE_ADDR="192.0.2.9")
        self.assertEqual(get_client_ip(request), "192.0.2.9")


class RateLimitSettingsTests(TestCase):
    def test_database_cache_backend_and_limits_are_configured(self):
        self.assertEqual(
            settings.CACHES["default"]["BACKEND"],
            "django.core.cache.backends.db.DatabaseCache",
        )
        self.assertEqual(settings.CACHES["default"]["LOCATION"], "rate_limit_cache")
        self.assertEqual(settings.RATE_LIMIT_VOTE, "10/m")
        self.assertEqual(settings.RATE_LIMIT_POLL_CREATE, "5/h")
        self.assertEqual(settings.RATE_LIMIT_TIEBREAK, "5/m")
        self.assertEqual(settings.RATE_LIMIT_AUTH, "10/m")
        self.assertEqual(settings.LOGIN_FAILURE_LIMIT, 5)
        self.assertEqual(settings.LOGIN_FAILURE_WINDOW_SECONDS, 15 * 60)


class PollCreationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="creator",
            password="A-strong-password-934!",
        )
        self.url = reverse("poll-create")

    def poll_data(self, options=("One", "Two")):
        data = {"title": "A question"}
        data.update(
            {f"option_{index}": text for index, text in enumerate(options, start=1)}
        )
        return data

    def test_creation_requires_login(self):
        response = self.client.get(self.url)

        self.assertRedirects(response, f"{reverse('login')}?next={self.url}")
        self.assertEqual(Poll.objects.count(), 0)

    def test_creation_form_renders_styled_two_to_five_option_controls(self):
        self.client.force_login(self.user)

        response = self.client.get(self.url)

        self.assertContains(response, 'href="/static/polls/poll-creation.css"')
        self.assertContains(response, 'src="/static/polls/poll-creation.js"')
        self.assertContains(response, 'data-min-options="2"')
        self.assertContains(response, 'data-max-options="5"')
        self.assertContains(response, 'id="option-count"')
        self.assertContains(response, 'aria-describedby="options-help"')
        self.assertEqual(response.content.decode().count("data-option-row"), 5)
        self.assertContains(response, "aria-label=\"Remove option 1\"")

    def test_logged_in_user_creates_poll_with_two_to_five_options(self):
        self.client.force_login(self.user)
        for option_count in (2, 5):
            with self.subTest(option_count=option_count):
                option_texts = tuple(
                    f"Option {index}" for index in range(1, option_count + 1)
                )
                data = self.poll_data(option_texts)
                data["title"] = f"Question with {option_count} options"
                response = self.client.post(self.url, data)

                self.assertRedirects(response, reverse("home"))
                poll = Poll.objects.get(title=data["title"])
                self.assertEqual(poll.user, self.user)
                self.assertEqual(poll.options.count(), option_count)
                self.assertEqual(
                    list(poll.options.order_by("pk").values_list("text", flat=True)),
                    list(option_texts),
                )

    def test_poll_and_options_are_saved_atomically(self):
        self.client.force_login(self.user)

        with patch(
            "polls.views.Option.objects.bulk_create",
            side_effect=RuntimeError("option insert failed"),
        ):
            with self.assertRaises(RuntimeError):
                self.client.post(self.url, self.poll_data())

        self.assertEqual(Poll.objects.filter(user=self.user).count(), 0)
        self.assertEqual(Option.objects.count(), 0)

    def test_creation_rejects_less_than_two_or_more_than_five_options(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, self.poll_data(("Only one",)))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Enter between 2 and 5 poll options.")
        self.assertEqual(Poll.objects.count(), 0)

        over_limit_data = self.poll_data(("One", "Two", "Three", "Four", "Five"))
        over_limit_data["option_6"] = "Six"
        form = PollCreationForm(over_limit_data)
        self.assertTrue(form.is_valid())
        self.assertEqual(len(form.cleaned_data["options"]), 5)

    def test_option_text_limit_is_enforced_by_the_form(self):
        form = PollCreationForm(
            self.poll_data(("x" * 101, "Two"))
        )

        self.assertFalse(form.is_valid())
        self.assertIn("option_1", form.errors)
        self.assertEqual(Poll.objects.count(), 0)

    def test_creation_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        client.get(self.url)

        response = client.post(self.url, self.poll_data())

        self.assertEqual(response.status_code, 403)
        self.assertEqual(Poll.objects.count(), 0)

        page = client.get(self.url)
        csrf_token = page.cookies["csrftoken"].value
        response = client.post(
            self.url,
            self.poll_data(),
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertRedirects(response, reverse("home"))
        self.assertEqual(Poll.objects.count(), 1)

    def test_user_is_limited_to_five_polls_in_the_last_hour(self):
        self.client.force_login(self.user)
        for index in range(5):
            Poll.objects.create(user=self.user, title=f"Existing {index}")

        response = self.client.post(self.url, self.poll_data())

        self.assertEqual(response.status_code, 429)
        self.assertContains(
            response,
            "You can create at most 5 polls per hour.",
            status_code=429,
        )
        self.assertEqual(Poll.objects.filter(user=self.user).count(), 5)

    def test_polls_older_than_one_hour_do_not_count_toward_limit(self):
        self.client.force_login(self.user)
        old_poll = Poll.objects.create(user=self.user, title="Old poll")
        Poll.objects.filter(pk=old_poll.pk).update(
            created_at=timezone.now() - timedelta(hours=1, seconds=1)
        )
        for index in range(4):
            Poll.objects.create(user=self.user, title=f"Recent {index}")

        response = self.client.post(self.url, self.poll_data())

        self.assertRedirects(response, reverse("home"))
        self.assertEqual(Poll.objects.filter(user=self.user).count(), 6)

    def test_rate_limit_is_per_user(self):
        other_user = get_user_model().objects.create_user(username="another-creator")
        for index in range(5):
            Poll.objects.create(user=other_user, title=f"Other {index}")
        self.client.force_login(self.user)

        response = self.client.post(self.url, self.poll_data())

        self.assertRedirects(response, reverse("home"))
        self.assertEqual(Poll.objects.filter(user=self.user).count(), 1)


class DemoPollSeedCommandTests(TestCase):
    def test_command_creates_exactly_three_idempotent_turkish_demo_polls(self):
        call_command("seed_demo_polls", verbosity=0)
        call_command("seed_demo_polls", verbosity=0)

        owner = get_user_model().objects.get(username="demo")
        self.assertEqual(owner.email, "demo@example.test")
        self.assertFalse(owner.has_usable_password())
        polls = Poll.objects.filter(user=owner).order_by("title")
        self.assertEqual(polls.count(), 3)
        self.assertEqual(Vote.objects.count(), 0)
        self.assertTrue(
            any(
                character in text
                for poll in polls
                for text in [poll.title, *poll.options.values_list("text", flat=True)]
                for character in "ığüşöçİĞÜŞÖÇ"
            )
        )
        for poll in polls:
            self.assertGreaterEqual(poll.options.count(), 2)
            self.assertLessEqual(poll.options.count(), 5)
        self.assertEqual(Option.objects.count(), 10)


class MyPollsDashboardTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user(username="dashboard-owner")
        self.other_owner = get_user_model().objects.create_user(
            username="different-owner",
        )
        self.poll = Poll.objects.create(user=self.owner, title="My dashboard poll")
        self.options = [
            Option.objects.create(poll=self.poll, text=text)
            for text in ("First choice", "Second choice")
        ]
        self.url = reverse("my-polls")

    def test_dashboard_requires_login(self):
        response = self.client.get(self.url)

        self.assertRedirects(response, f"{reverse('login')}?next={self.url}")

    def test_dashboard_lists_own_polls_with_live_vote_counts(self):
        Vote.objects.create(option=self.options[0], ip_address="192.0.2.40")
        Vote.objects.create(option=self.options[0], ip_address="192.0.2.41")
        Vote.objects.create(option=self.options[1], ip_address="192.0.2.42")
        other_poll = Poll.objects.create(
            user=self.other_owner,
            title="Someone else's private poll",
        )
        Option.objects.create(poll=other_poll, text="A")
        Option.objects.create(poll=other_poll, text="B")
        self.client.force_login(self.owner)

        response = self.client.get(self.url)

        self.assertContains(response, self.poll.title)
        self.assertContains(response, "3 toplam oy")
        self.assertContains(response, "2 oy")
        self.assertContains(response, "First choice")
        self.assertNotContains(response, other_poll.title)
        self.assertContains(response, reverse("poll-delete", args=[self.poll.pk]))
        self.assertContains(
            response,
            f'href="{reverse("poll-detail", args=[self.poll.pk])}"',
        )

    def test_home_navigation_links_logged_in_user_to_dashboard(self):
        self.client.force_login(self.owner)

        response = self.client.get(reverse("home"))

        self.assertContains(response, reverse("my-polls"))
        self.assertContains(response, "Anketlerim")

    def test_owner_can_delete_poll_and_its_votes_with_post(self):
        vote = Vote.objects.create(
            option=self.options[0],
            ip_address="192.0.2.43",
        )
        self.client.force_login(self.owner)

        response = self.client.post(reverse("poll-delete", args=[self.poll.pk]))

        self.assertRedirects(response, self.url)
        self.assertFalse(Poll.objects.filter(pk=self.poll.pk).exists())
        self.assertFalse(Option.objects.filter(poll=self.poll).exists())
        self.assertFalse(Vote.objects.filter(pk=vote.pk).exists())

    def test_user_cannot_delete_another_owners_poll(self):
        self.client.force_login(self.other_owner)

        response = self.client.post(reverse("poll-delete", args=[self.poll.pk]))

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Poll.objects.filter(pk=self.poll.pk).exists())

    def test_delete_requires_post_and_csrf(self):
        self.client.force_login(self.owner)
        url = reverse("poll-delete", args=[self.poll.pk])

        self.assertEqual(self.client.get(url).status_code, 405)

        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.owner)
        self.assertEqual(csrf_client.post(url).status_code, 403)
        self.assertTrue(Poll.objects.filter(pk=self.poll.pk).exists())
