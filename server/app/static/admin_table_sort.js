document.addEventListener("DOMContentLoaded", () => {
  const tables = document.querySelectorAll(".data-table");
  const collator = new Intl.Collator("pl", { numeric: true, sensitivity: "base" });
  const storagePrefix = "pyhome.admin.tableSort";

  tables.forEach((table, tableIndex) => {
    const headers = table.querySelectorAll("thead th");
    const tbody = table.querySelector("tbody");
    if (!headers.length || !tbody) {
      return;
    }

    const storageKey = `${storagePrefix}:${window.location.pathname}:${table.id || tableIndex}`;

    headers.forEach((header) => {
      header.setAttribute("aria-sort", "none");
    });

    headers.forEach((header, columnIndex) => {
      if (header.classList.contains("no-sort")) {
        return;
      }

      header.classList.add("sortable");
      header.setAttribute("role", "button");
      header.setAttribute("tabindex", "0");
      header.dataset.sortIndex = String(columnIndex);

      const runSort = (forcedDirection) => {
        const rows = Array.from(tbody.querySelectorAll("tr")).filter((row) => !row.querySelector("td[colspan]"));
        if (rows.length < 2) {
          return;
        }

        const nextDirection = forcedDirection || (header.dataset.sortDir === "asc" ? "desc" : "asc");

        headers.forEach((item) => {
          item.removeAttribute("data-sort-dir");
          item.setAttribute("aria-sort", "none");
        });

        header.dataset.sortDir = nextDirection;
        header.setAttribute("aria-sort", nextDirection === "asc" ? "ascending" : "descending");

        rows.sort((leftRow, rightRow) => {
          const leftValue = getCellValue(leftRow, columnIndex);
          const rightValue = getCellValue(rightRow, columnIndex);
          return compareValues(leftValue, rightValue, collator);
        });

        if (nextDirection === "desc") {
          rows.reverse();
        }

        rows.forEach((row) => tbody.appendChild(row));

        localStorage.setItem(
          storageKey,
          JSON.stringify({
            columnIndex,
            direction: nextDirection,
          }),
        );
      };

      header.addEventListener("click", runSort);
      header.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          runSort();
        }
      });
    });

    restoreSortState(headers, storageKey, table);
  });
});

function restoreSortState(headers, storageKey, table) {
  const rawState = localStorage.getItem(storageKey);
  if (!rawState) {
    // Domyślne sortowanie po pierwszej kolumnie (ID) rosnąco
    const firstSortable = Array.from(headers).find((h) => h.classList.contains("sortable"));
    if (firstSortable) {
      firstSortable.click();
      if (firstSortable.dataset.sortDir !== "asc") firstSortable.click();
    }
    return;
  }

  try {
    const state = JSON.parse(rawState);
    const direction = state?.direction;
    const index = Number(state?.columnIndex);
    if (!Number.isInteger(index) || !["asc", "desc"].includes(direction)) {
      return;
    }

    const targetHeader = Array.from(headers).find(
      (header) => header.classList.contains("sortable") && Number(header.dataset.sortIndex) === index,
    );
    if (!targetHeader) {
      return;
    }

    targetHeader.click();
    if (targetHeader.dataset.sortDir !== direction) {
      targetHeader.click();
    }
  } catch {
    localStorage.removeItem(storageKey);
  }
}

function getCellValue(row, columnIndex) {
  const cell = row.children[columnIndex];
  return cell ? cell.textContent.trim() : "";
}

function compareValues(leftValue, rightValue, collator) {
  const leftNumber = toNumber(leftValue);
  const rightNumber = toNumber(rightValue);
  if (leftNumber != null && rightNumber != null) {
    return leftNumber - rightNumber;
  }

  const leftTime = toTimeValue(leftValue);
  const rightTime = toTimeValue(rightValue);
  if (leftTime != null && rightTime != null) {
    return leftTime - rightTime;
  }

  const leftDate = Date.parse(leftValue);
  const rightDate = Date.parse(rightValue);
  if (!Number.isNaN(leftDate) && !Number.isNaN(rightDate)) {
    return leftDate - rightDate;
  }

  return collator.compare(leftValue, rightValue);
}

function toNumber(value) {
  const normalized = value.replace(/\s+/g, "").replace(",", ".");
  if (!normalized || !/^[-+]?\d*\.?\d+$/.test(normalized)) {
    return null;
  }

  const parsed = Number(normalized);
  return Number.isNaN(parsed) ? null : parsed;
}

function toTimeValue(value) {
  const match = /^(\d{1,2}):(\d{2})$/.exec(value);
  if (!match) {
    return null;
  }

  const hours = Number(match[1]);
  const minutes = Number(match[2]);
  if (hours > 23 || minutes > 59) {
    return null;
  }

  return hours * 60 + minutes;
}
