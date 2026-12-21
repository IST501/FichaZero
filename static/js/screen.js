// Modo Tela: navegação entre etapas, progresso de cada aba e resumo do envio
(() => {
  const form = document.getElementById("screen-form");
  if (!form) return;
  const tabs = [...form.querySelectorAll("[role=tab]")];
  const panels = [...form.querySelectorAll(".step-panel")];
  const sections = panels.slice(0, -1);
  const content = document.getElementById("screen-content");
  const prev = form.querySelector("[data-prev]");
  const next = form.querySelector("[data-next]");
  const position = form.querySelector("[data-position]");
  const missingBox = form.querySelector("[data-missing]");
  const CONFORMITY = [["C", "conforme", "conformes"], ["NC", "não conforme", "não conformes"], ["NA", "N/A", "N/A"]];
  let current = 0;

  const inputsOf = (element) => [...element.querySelectorAll("input, select, textarea")].filter((input) => input.name);

  function isFilled(element) {
    return inputsOf(element).some((input) => (
      input.type === "radio" || input.type === "checkbox" ? input.checked : input.value.trim() !== ""
    ));
  }

  function labelOf(element) {
    const label = element.querySelector("[id^=label-], label, .field-label");
    return label ? label.textContent.replace("*", "").trim() : element.dataset.field;
  }

  function show(index, { focusTab = false } = {}) {
    current = Math.max(0, Math.min(index, panels.length - 1));
    panels.forEach((panel, i) => panel.classList.toggle("is-active", i === current));
    tabs.forEach((tab, i) => {
      tab.setAttribute("aria-selected", i === current);
      tab.tabIndex = i === current ? 0 : -1;
    });
    prev.disabled = current === 0;
    next.hidden = current === panels.length - 1;
    position.textContent = `Etapa ${current + 1} de ${panels.length}`;
    content.scrollTop = 0;
    tabs[current].scrollIntoView({ block: "nearest", inline: "nearest" });
    if (focusTab) tabs[current].focus();
  }

  function conformityText(panel) {
    const rows = [...panel.querySelectorAll("[data-conformity]")];
    if (!rows.length) return "";
    const checked = rows.map((row) => row.querySelector("input:checked")?.value).filter(Boolean);
    return CONFORMITY
      .map(([value, one, many]) => [checked.filter((item) => item === value).length, one, many])
      .filter(([count]) => count)
      .map(([count, one, many]) => `${count} ${count === 1 ? one : many}`)
      .join(" · ");
  }

  function update() {
    const missing = [];
    sections.forEach((panel, index) => {
      const fields = [...panel.querySelectorAll("[data-field]")];
      const filled = fields.filter(isFilled).length;
      const pending = fields.filter((field) => field.hasAttribute("data-required") && !isFilled(field));
      pending.forEach((field) => missing.push({ field, index }));
      const answered = `${filled} de ${fields.length} respondidos`;
      panel.querySelector("[data-answered]").textContent = answered;
      // Sem obrigatórios, a etapa só fica "pronta" depois de alguma resposta
      const hasError = Boolean(panel.querySelector("[data-field].has-error"));
      tabs[index].classList.toggle("is-done", filled > 0 && !pending.length && !hasError);
      tabs[index].classList.toggle("has-error", hasError);
      const details = conformityText(panel);
      form.querySelector(`[data-summary="${index}"] [data-summary-text]`).textContent = (
        details ? `${answered} · ${details}` : answered
      );
    });

    const list = missingBox.querySelector("ul");
    list.replaceChildren(...missing.map(({ field, index }) => {
      const button = Object.assign(document.createElement("button"), {
        type: "button", textContent: labelOf(field),
      });
      button.addEventListener("click", () => {
        show(index);
        field.scrollIntoView({ block: "center" });
        inputsOf(field)[0]?.focus({ preventScroll: true });
      });
      const item = document.createElement("li");
      item.append(button);
      return item;
    }));
    missingBox.hidden = !missing.length;

    // O cabeçalho acompanha o que é digitado nos campos de identificação
    form.querySelectorAll("[data-chip]").forEach((chip) => {
      const input = form.elements[chip.dataset.chip];
      if (input && "value" in input) chip.textContent = input.value.trim() || "—";
    });
  }

  tabs.forEach((tab, index) => {
    tab.addEventListener("click", () => show(index));
    tab.addEventListener("keydown", (event) => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
      if (step) {
        event.preventDefault();
        show(current + step, { focusTab: true });
      }
    });
  });
  prev.addEventListener("click", () => show(current - 1));
  next.addEventListener("click", () => show(current + 1));

  // Enter num campo não envia a ficha antes da última etapa
  form.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && event.target.tagName === "INPUT" && current < panels.length - 1) {
      event.preventDefault();
    }
  });
  // Mexer num campo com erro tira a marcação vermelha dele (o servidor valida de novo no envio)
  form.addEventListener("input", (event) => {
    event.target.closest?.("[data-field]")?.classList.remove("has-error");
  });
  ["input", "change", "click"].forEach((type) => form.addEventListener(type, update));

  update();
  // Depois de um erro de validação, abre a primeira etapa com problema
  const withError = sections.findIndex((panel) => panel.hasAttribute("data-error"));
  show(withError === -1 ? 0 : withError);
})();
