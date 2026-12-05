(() => {
    const button = document.getElementById("copy-poll-link");
    const status = document.getElementById("copy-link-status");
    if (!button || !status) return;

    button.addEventListener("click", async () => {
        const pollUrl = window.location.href;
        let copied = false;
        try {
            if (navigator.clipboard?.writeText) {
                await navigator.clipboard.writeText(pollUrl);
                copied = true;
            }
        } catch {
            copied = false;
        }

        if (!copied) {
            const fallback = document.createElement("textarea");
            fallback.value = pollUrl;
            fallback.setAttribute("readonly", "");
            fallback.style.position = "absolute";
            fallback.style.left = "-9999px";
            try {
                document.body.append(fallback);
                fallback.select();
                copied = document.execCommand("copy");
            } catch {
                copied = false;
            } finally {
                fallback.remove();
            }
        }

        status.textContent = copied
            ? "Anket bağlantısı kopyalandı."
            : "Bağlantı kopyalanamadı. Tarayıcınızın adres çubuğundan kopyalayabilirsiniz.";
    });
})();
