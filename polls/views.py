import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.db.models import Count, F, Prefetch
from django.http import Http404, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils.decorators import method_decorator
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.generic import FormView, TemplateView
from django_ratelimit.decorators import ratelimit

from .forms import (
    BruteForceProtectedAuthenticationForm,
    PollCreationForm,
    RegistrationForm,
)
from .models import Option, Poll, Vote
from .utils import (
    ip_rate_limit_key,
    login_failure_limit_reached,
    user_or_ip_rate_limit_key,
)


POLL_CREATION_WINDOW = timedelta(hours=1)
MAX_POLLS_PER_WINDOW = 5
VOTED_POLLS_SESSION_KEY = "voted_poll_ids"


def _poll_results(poll):
    options = list(
        poll.options.annotate(vote_count=Count("votes")).order_by("pk")
    )
    total_votes = sum(option.vote_count for option in options)
    for option in options:
        option._poll_total_votes = total_votes
    return [
        {
            "id": option.pk,
            "text": option.text,
            "votes": option.vote_count,
            "percentage": option.percentage,
        }
        for option in options
    ], total_votes


def _tiebreak_candidates(poll):
    options = list(
        poll.options.annotate(vote_count=Count("votes")).order_by("pk")
    )
    total_votes = sum(option.vote_count for option in options)
    if total_votes == 0:
        return options

    highest_vote_count = max(option.vote_count for option in options)
    candidates = [
        option
        for option in options
        if option.vote_count == highest_vote_count
    ]
    return candidates if len(candidates) > 1 else []


def _public_polls():
    return (
        Poll.objects.annotate(option_count=Count("options"))
        .filter(option_count__gte=2, option_count__lte=5)
        .select_related("user")
        .prefetch_related("options")
        .order_by("-created_at")
    )


def home(request):
    return render(request, "polls/home.html", {"polls": _public_polls()})


def poll_detail(request, pk):
    poll = get_object_or_404(_public_polls(), pk=pk)
    voted_poll_ids = request.session.get(VOTED_POLLS_SESSION_KEY, [])
    if request.user.is_authenticated:
        already_voted = Vote.objects.filter(
            option__poll=poll,
            user=request.user,
        ).exists()
    else:
        cookie_voted = request.COOKIES.get(f"voted-poll-{poll.pk}") == "1"
        already_voted = str(poll.pk) in voted_poll_ids or cookie_voted
    results, total_votes = _poll_results(poll)
    if total_votes:
        highest_vote_count = max(result["votes"] for result in results)
        tiebreak_candidate_count = sum(
            result["votes"] == highest_vote_count for result in results
        )
    else:
        tiebreak_candidate_count = len(results)
    is_poll_owner = (
        request.user.is_authenticated and poll.user_id == request.user.pk
    )
    animation = request.session.pop("tiebreak_animation", None)
    if animation and animation.get("poll_id") != poll.pk:
        animation = None
    return render(
        request,
        "polls/detail.html",
        {
            "poll": poll,
            "results": results,
            "total_votes": total_votes,
            "already_voted": already_voted,
            "session_voted": (
                not request.user.is_authenticated
                and str(poll.pk) in voted_poll_ids
            ),
            "can_tiebreak": (
                is_poll_owner
                and poll.tiebreak_at is None
                and (total_votes == 0 or tiebreak_candidate_count > 1)
            ),
            "tiebreak_animation": animation.get("kind") if animation else "",
        },
    )


def _remember_vote_in_session(request, poll_id):
    voted_poll_ids = request.session.get(VOTED_POLLS_SESSION_KEY, [])
    poll_id = str(poll_id)
    if poll_id not in voted_poll_ids:
        request.session[VOTED_POLLS_SESSION_KEY] = [*voted_poll_ids, poll_id]


@require_POST
@ratelimit(
    key=ip_rate_limit_key,
    rate=settings.RATE_LIMIT_VOTE,
    method="POST",
    block=True,
)
def cast_vote(request, pk):
    poll = get_object_or_404(_public_polls(), pk=pk)
    try:
        option_id = int(request.POST.get("option", ""))
    except (TypeError, ValueError):
        return JsonResponse({"error": "Choose a valid option."}, status=400)
    user_agent = request.META.get("HTTP_USER_AGENT", "")[: Vote.USER_AGENT_MAX_LENGTH]

    with transaction.atomic():
        # Updating the parent row serializes votes for this poll on both PostgreSQL
        # and SQLite (where select_for_update alone does not acquire a write lock).
        if Poll.objects.filter(pk=poll.pk).update(title=F("title")) != 1:
            return JsonResponse({"error": "Poll not found."}, status=404)
        if request.user.is_authenticated:
            already_voted = Vote.objects.filter(
                option__poll=poll,
                user=request.user,
            ).exists()
        else:
            session_voted_ids = request.session.get(VOTED_POLLS_SESSION_KEY, [])
            cookie_voted = request.COOKIES.get(f"voted-poll-{poll.pk}") == "1"
            already_voted = (
                str(poll.pk) in session_voted_ids or cookie_voted
            )
        if already_voted:
            results, total_votes = _poll_results(poll)
            return JsonResponse(
                {
                    "error": "Bu ankette zaten oy kullandınız.",
                    "results": results,
                    "total_votes": total_votes,
                },
                status=409,
            )

        option = Option.objects.filter(pk=option_id, poll=poll).first()
        if option is None:
            return JsonResponse({"error": "Choose a valid option."}, status=400)
        Vote.objects.create(
            option=option,
            user_agent=user_agent,
            user=request.user if request.user.is_authenticated else None,
        )
        if not request.user.is_authenticated:
            _remember_vote_in_session(request, poll.pk)
        results, total_votes = _poll_results(poll)

    return JsonResponse({"results": results, "total_votes": total_votes})


@login_required
@require_POST
@ratelimit(
    key=user_or_ip_rate_limit_key,
    rate=settings.RATE_LIMIT_TIEBREAK,
    method="POST",
    block=True,
)
def cast_tiebreak(request, pk):
    with transaction.atomic():
        if Poll.objects.filter(pk=pk).update(title=F("title")) != 1:
            raise Http404
        poll = get_object_or_404(
            Poll.objects.select_for_update(),
            pk=pk,
        )
        if poll.user_id != request.user.pk:
            return HttpResponseForbidden()
        if poll.tiebreak_at is not None:
            messages.warning(request, "Bu anket için yazı-tura daha önce atıldı.")
            return redirect("poll-detail", pk=poll.pk)

        candidates = _tiebreak_candidates(poll)
        if not candidates:
            messages.warning(
                request,
                "Yazı-tura yalnızca oy yoksa veya en yüksek oylar eşitse atılabilir.",
            )
            return redirect("poll-detail", pk=poll.pk)

        winner = secrets.choice(candidates)
        poll.tiebreak_choice = winner
        poll.tiebreak_at = timezone.now()
        poll.save(update_fields=("tiebreak_choice", "tiebreak_at"))
        request.session["tiebreak_animation"] = {
            "poll_id": poll.pk,
            "kind": "coin" if len(candidates) == 2 else "card",
        }
        messages.success(
            request,
            f"Karar verildi: {winner.text}",
        )

    return redirect("poll-detail", pk=pk)


@method_decorator(
    ratelimit(
        key=ip_rate_limit_key,
        rate=settings.RATE_LIMIT_AUTH,
        method="POST",
        block=True,
    ),
    name="dispatch",
)
class RegistrationView(FormView):
    template_name = "registration/register.html"
    form_class = RegistrationForm
    success_url = reverse_lazy("login")

    def form_valid(self, form):
        form.save()
        return super().form_valid(form)


@method_decorator(
    ratelimit(
        key=ip_rate_limit_key,
        rate=settings.RATE_LIMIT_AUTH,
        method="POST",
        block=True,
    ),
    name="dispatch",
)
class LoginView(auth_views.LoginView):
    template_name = "registration/login.html"
    authentication_form = BruteForceProtectedAuthenticationForm

    def dispatch(self, request, *args, **kwargs):
        if request.method == "POST" and login_failure_limit_reached(
            request, request.POST.get("username", "")
        ):
            return render(request, "429.html", status=429)
        return super().dispatch(request, *args, **kwargs)


class LogoutView(auth_views.LogoutView):
    next_page = reverse_lazy("login")


class AccountView(LoginRequiredMixin, TemplateView):
    template_name = "registration/account.html"


class MyPollsView(LoginRequiredMixin, TemplateView):
    template_name = "polls/my_polls.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        polls = (
            Poll.objects.filter(user=self.request.user)
            .annotate(total_votes=Count("options__votes", distinct=True))
            .prefetch_related(
                Prefetch(
                    "options",
                    queryset=Option.objects.annotate(vote_count=Count("votes")).order_by(
                        "pk"
                    ),
                    to_attr="options_with_votes",
                ),
            )
            .order_by("-created_at")
        )
        context["polls"] = polls
        return context


@login_required
@require_POST
def delete_poll(request, pk):
    poll = get_object_or_404(Poll, pk=pk, user=request.user)
    poll.delete()
    return redirect("my-polls")


@method_decorator(
    ratelimit(
        key=user_or_ip_rate_limit_key,
        rate=settings.RATE_LIMIT_POLL_CREATE,
        method="POST",
        block=True,
    ),
    name="dispatch",
)
class PollCreateView(LoginRequiredMixin, FormView):
    template_name = "polls/create.html"
    form_class = PollCreationForm
    success_url = reverse_lazy("home")

    def form_valid(self, form):
        user = self.request.user
        rate_limited = False
        with transaction.atomic():
            # Lock the owner's row to serialize concurrent creates on PostgreSQL;
            # the update also obtains a write lock on SQLite.
            get_user_model().objects.filter(pk=user.pk).update(username=F("username"))
            cutoff = timezone.now() - POLL_CREATION_WINDOW
            rate_limited = Poll.objects.filter(
                user=user,
                created_at__gte=cutoff,
            ).count() >= MAX_POLLS_PER_WINDOW
            if not rate_limited:
                poll = Poll.objects.create(user=user, title=form.cleaned_data["title"])
                Option.objects.bulk_create(
                    [
                        Option(poll=poll, text=text)
                        for text in form.cleaned_data["options"]
                    ]
                )

        if rate_limited:
            form.add_error(
                None,
                "You can create at most 5 polls per hour. Please try again later.",
            )
            response = self.form_invalid(form)
            response.status_code = 429
            return response
        return super().form_valid(form)
