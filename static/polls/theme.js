(() => {
    const toggle = document.getElementById("theme-toggle");
    const icon = document.getElementById("theme-toggle-icon");
    if (!toggle || !icon) return;

    function updateToggle(theme) {
        const isDark = theme === "dark";
        toggle.setAttribute("aria-label", isDark ? "Açık temayı aç" : "Koyu temayı aç");
        toggle.setAttribute("aria-pressed", String(isDark));
        icon.textContent = isDark ? "☀️" : "🌙";
    }

    updateToggle(document.documentElement.dataset.theme);
    toggle.addEventListener("click", () => {
        const theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
        document.documentElement.dataset.theme = theme;
        updateToggle(theme);
        try {
            localStorage.setItem("kararsizim-theme", theme);
        } catch {
            // The theme remains active for the current page.
        }
    });
})();
