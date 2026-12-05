(() => {
    const form = document.getElementById("vote-form");
    if (!form) return;

    const pollId = form.action.match(/polls\/(\d+)\/vote\/$/)?.[1];
    if (!pollId) return;

    const authenticated = form.dataset.authenticated === "true";
    const storageKey = `voted-poll-${pollId}`;
    const cookieKey = `${storageKey}=`;
    const resultsSection = document.getElementById("poll-results");
    const status = document.getElementById("vote-status");

    function hasVotedCookie() {
        return document.cookie.split(";").some((cookie) => cookie.trim().startsWith(cookieKey));
    }

    function hasVotedLocally() {
        try {
            if (window.localStorage.getItem(storageKey) === "1") return true;
        } catch {
            // Continue with the cookie fallback when storage is unavailable.
        }
        return hasVotedCookie();
    }

    function rememberVote() {
        try {
            window.localStorage.setItem(storageKey, "1");
        } catch {
            // The cookie below is the persistent fallback.
        }
        document.cookie = `${storageKey}=1; max-age=31536000; path=/; samesite=lax`;
    }

    function showResults() {
        form.hidden = true;
        resultsSection.hidden = false;
    }

    function updateResults(data) {
        for (const result of data.results) {
            const row = document.querySelector(`[data-option-id="${result.id}"]`);
            if (!row) continue;
            row.querySelector(".result-votes").textContent = result.votes;
            row.querySelector(".result-percentage").textContent = result.percentage;
            const meter = row.querySelector(".result-meter");
            meter.setAttribute("aria-valuenow", result.percentage);
            meter.querySelector("span").style.width = `${result.percentage}%`;
        }
        document.getElementById("total-votes").textContent = data.total_votes;
        const tiebreakForm = document.querySelector("[data-tiebreak-form]");
        if (tiebreakForm && data.total_votes > 0) {
            const highestVotes = Math.max(...data.results.map((result) => result.votes));
            const tiedForFirst = data.results.filter(
                (result) => result.votes === highestVotes
            ).length > 1;
            tiebreakForm.hidden = !tiedForFirst;
        }
        showResults();
    }

    if (!authenticated && hasVotedLocally()) {
        showResults();
        return;
    }
    form.hidden = false;

    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        status.textContent = "";
        const submitButton = form.querySelector("button[type=submit]");
        submitButton.disabled = true;

        try {
            let response;
            try {
                response = await fetch(form.action, {
                    method: "POST",
                    body: new FormData(form),
                    headers: {
                        "Accept": "application/json",
                        "X-CSRFToken": form.querySelector(
                            'input[name="csrfmiddlewaretoken"]'
                        )?.value || "",
                        "X-Requested-With": "XMLHttpRequest",
                    },
                    credentials: "same-origin",
                });
            } catch {
                status.textContent = "Unable to reach the server. Please try again.";
                return;
            }

            let data;
            try {
                data = await response.json();
            } catch {
                status.textContent = response.ok
                    ? "The server returned an invalid response. Please try again."
                    : `Unable to record your vote (server error ${response.status}).`;
                return;
            }

            if (response.ok) {
                if (!authenticated) rememberVote();
                updateResults(data);
                status.textContent = "Your vote was recorded.";
            } else {
                if (response.status === 409 && data.results) {
                    if (!authenticated) rememberVote();
                    updateResults(data);
                }
                status.textContent = data.error || "Unable to record your vote.";
            }
        } finally {
            submitButton.disabled = false;
        }
    });
})();
