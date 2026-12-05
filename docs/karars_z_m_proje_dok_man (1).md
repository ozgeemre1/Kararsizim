# PROJECT SPECIFICATION: Kararsızım (MVP)

You are an expert full-stack developer. We are building a minimal poll/decision-making web app called "Kararsızım".

Follow the rules, security guidelines, and phase roadmap strictly. Keep the implementation simple and clean.

## 1. TECH STACK

* **Backend:** Python / Django (4.x or 5.x)
* **Database:** Supabase (PostgreSQL)
* **Frontend:** HTML5, Plain CSS, Vanilla JavaScript (NO React/Vue/Bootstrap)
* **Deployment:** Vercel

## 2. CORE BUSINESS RULES & SECURITY

1. **Poll Options:** Minimum 2 options, maximum 5 options per poll. Text length limit: max 100 chars per option.
2. **Anonymous Voting Protection (Prevent Spam):**
   * **Client-Side:** Store voted poll IDs in `Cookie` or `localStorage` to disable voting UI for already voted polls.
   * **Server-Side:** Log `poll_id`, `ip_address`, and `user_agent` on vote submission. Reject votes if the same IP has voted on the same poll within 24 hours.
   * **CSRF Protection:** Require Django CSRF token for all vote POST submissions.
3. **Poll Creation:**
   * Requires user authentication (Login required).
   * **Rate Limiting:** Maximum 5 poll creations per user per hour.
4. **User Auth & Privacy:**
   * Fields: `username`, `email`, `password`.
   * Privacy: Hide `email` everywhere. Only show `username` publicly.
5. **Features Excluded:** NO follow system, NO user profiles/social feeds, NO comments. Keep it minimal.

## 3. DATABASE SCHEMA

* **User:** Django default `User` model.
* **Poll:** `id`, `user` (FK to User), `title` (CharField), `created_at` (DateTimeField).
* **Option:** `id`, `poll` (FK to Poll), `text` (CharField).
* **Vote:** 
  * `id`
  * `option` (FK to Option)
  * `ip_address` (GenericIPAddressField)
  * `user_agent` (TextField - truncated/optional)
  * `created_at` (DateTimeField)

## 4. DEVELOPMENT ROADMAP (EXECUTE STEP-BY-STEP)

Execute only ONE phase at a time when requested.

### Phase 1: Setup & Supabase Connection
* Initialize Django project and `polls` app.
* Configure `settings.py` for Supabase PostgreSQL connection using env variables.
* Setup standard template and static directories.

### Phase 2: Models, Validations & Admin
* Define `Poll`, `Option`, and `Vote` models (including IP and User-Agent fields on Vote).
* Add validation to restrict options between 2 and 5 per poll.
* Register models in Django admin.

### Phase 3: Auth System & Privacy
* Create registration form (`username`, `email`, `password`).
* Create Login / Logout views and templates.
* Ensure user emails are never exposed in templates or responses.

### Phase 4: Public Feed & Anti-Spam Anonymous Voting
* **Homepage:** List active polls with creator's username.
* **Poll Detail Page:** Show title and options (2 to 5 radio/button choices).
* **Vote Logic:**
  * Check `localStorage`/`Cookie` before rendering; if already voted, show results instead of vote form.
  * Backend check: Validate IP + Poll ID before saving `Vote`. If duplicate, return error response.
  * On successful vote, set persistent `Cookie` or `localStorage` flag and return updated vote percentages.

### Phase 5: Poll Creation & Rate Limiting
* Add `@login_required` view for creating polls.
* Enforce rate limit (max 5 polls per hour per user).
* Write Vanilla JS script to dynamically add/remove option input fields (min 2, max 5).
* Save poll and option instances to database.

### Phase 6: Vercel Deployment Setup
* Create `vercel.json` and build script.
* Configure static files handling for serverless deployment.