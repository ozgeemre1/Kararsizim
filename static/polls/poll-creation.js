(() => {
    const form = document.getElementById("poll-create-form");
    if (!form) return;

    const fieldset = document.getElementById("poll-options");
    const rows = Array.from(fieldset.querySelectorAll("[data-option-row]"));
    const addButton = document.getElementById("add-option");
    const countStatus = document.getElementById("option-count");
    const minOptions = Number(fieldset.dataset.minOptions);
    const maxOptions = Number(fieldset.dataset.maxOptions);

    function visibleRows() {
        return rows.filter((row) => !row.hidden);
    }

    function updateControls() {
        const visible = visibleRows();
        addButton.disabled = visible.length >= maxOptions;
        countStatus.textContent = `${visible.length} of ${maxOptions} options`;
        for (const row of rows) {
            const input = row.querySelector("input");
            const removeButton = row.querySelector("[data-remove-option]");
            input.required = !row.hidden;
            removeButton.hidden = row.hidden || visible.length <= minOptions;
        }
    }

    addButton.addEventListener("click", () => {
        const nextRow = rows.find((row) => row.hidden);
        if (nextRow) {
            nextRow.hidden = false;
            updateControls();
            nextRow.querySelector("input").focus();
        }
    });

    for (const row of rows) {
        row.querySelector("[data-remove-option]").addEventListener("click", () => {
            if (visibleRows().length <= minOptions) return;
            row.querySelector("input").value = "";
            row.hidden = true;
            updateControls();
            addButton.focus();
        });
    }

    updateControls();
})();
