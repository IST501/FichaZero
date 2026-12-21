"use strict";
{
  // O Django ainda não traduz estes textos
  document.querySelectorAll('select[name="action"] option[value=""]').forEach((option) => {
    option.textContent = "Escolha…";
  });

  const dateLabel = document.getElementById("date-hierarchy-label");
  if (dateLabel) dateLabel.textContent = dateLabel.textContent.replace("Filter by", "Filtrar por");

  // Campos já salvos começam recolhidos; os que têm erro ficam abertos
  const selector = '[data-inline-type="stacked"] .inline-related.has_original';
  document.querySelectorAll(selector).forEach((row) => {
    const heading = row.querySelector("h3");
    const type = row.querySelector('select[name$="-field_type"]');
    const required = row.querySelector('input[name$="-required"]');

    const button = document.createElement("button");
    button.type = "button";
    button.className = "inline-toggle";
    button.append(...heading.querySelectorAll("b, .inline_label"));
    if (type) {
      const badge = document.createElement("span");
      badge.className = "inline-type";
      badge.textContent = type.selectedOptions[0]?.textContent ?? "";
      if (required?.checked) badge.textContent += ", obrigatório";
      button.append(badge);
    }
    heading.prepend(button);

    const setOpen = (open) => {
      row.classList.toggle("collapsed-row", !open);
      button.setAttribute("aria-expanded", open);
    };
    button.addEventListener("click", () => setOpen(row.classList.contains("collapsed-row")));
    setOpen(Boolean(row.querySelector(".errorlist")));
  });
}
