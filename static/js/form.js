// Contador de caracteres dos campos com limite
document.querySelectorAll(".counter").forEach((counter) => {
  const input = document.getElementById(counter.dataset.for);
  const max = Number(counter.dataset.max);
  if (!input) return;

  function update() {
    counter.textContent = `${input.value.length} / ${max}`;
    counter.classList.toggle("limit", input.value.length >= max);
  }

  input.addEventListener("input", update);
  update();
});

// Clicar de novo em uma opção não obrigatória a desmarca (no PDF e no modo Tela)
const optionalRadios = ".pdf-option:not(.is-required) input[type=radio], [data-field]:not([data-required]) input[type=radio]";
document.querySelectorAll(optionalRadios).forEach((radio) => {
  const label = radio.closest("label");
  let wasChecked = false;
  label.addEventListener("pointerdown", () => { wasChecked = radio.checked; });
  radio.addEventListener("click", (event) => {
    // O detail é 0 quando a seleção vem do teclado
    if (wasChecked && event.detail !== 0) radio.checked = false;
    wasChecked = false;
  });
});
