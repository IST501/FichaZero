// Transforma cada input[data-signature] em um botão que abre a área de assinatura
(() => {
  const inputs = document.querySelectorAll("input[data-signature]");
  if (!inputs.length) return;

  const dialog = document.createElement("dialog");
  dialog.className = "signature-dialog";
  dialog.innerHTML = `
    <p>Assine abaixo</p>
    <canvas width="600" height="200"></canvas>
    <div>
      <button type="button" class="btn" data-action="confirm">Confirmar</button>
      <button type="button" data-action="clear">Limpar</button>
      <button type="button" data-action="cancel">Cancelar</button>
    </div>`;
  document.body.append(dialog);
  const canvas = dialog.querySelector("canvas");
  const context = canvas.getContext("2d");
  let current = null;
  let empty = true;

  function clear() {
    context.clearRect(0, 0, canvas.width, canvas.height);
    empty = true;
  }

  function point(event) {
    const bounds = canvas.getBoundingClientRect();
    return [
      ((event.clientX - bounds.left) * canvas.width) / bounds.width,
      ((event.clientY - bounds.top) * canvas.height) / bounds.height,
    ];
  }

  canvas.addEventListener("pointerdown", (event) => {
    canvas.setPointerCapture(event.pointerId);
    Object.assign(context, { lineWidth: 4, lineCap: "round", lineJoin: "round", strokeStyle: "#10306b" });
    context.beginPath();
    context.moveTo(...point(event));
  });
  canvas.addEventListener("pointermove", (event) => {
    if (!canvas.hasPointerCapture(event.pointerId)) return;
    context.lineTo(...point(event));
    context.stroke();
    empty = false;
  });

  dialog.addEventListener("click", (event) => {
    const { action } = event.target.dataset;
    if (action === "clear") clear();
    if (action === "cancel") dialog.close();
    if (action === "confirm") {
      current.input.value = empty ? "" : canvas.toDataURL("image/png");
      current.update();
      dialog.close();
    }
  });

  inputs.forEach((input) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "signature-button";
    button.setAttribute("aria-label", input.getAttribute("aria-label") || "Assinar");
    const update = () => {
      button.textContent = input.value ? "" : "Assinar";
      button.style.backgroundImage = input.value ? `url("${encodeURI(input.value)}")` : "";
    };
    button.addEventListener("click", () => {
      current = { input, update };
      clear();
      dialog.showModal();
    });
    input.after(button);
    update();
  });
})();
