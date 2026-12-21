// Editor de regiões do PDF (admin). Coordenadas de 0 a 1 em relação à página.
(() => {
  const config = JSON.parse(document.getElementById("editor-data").textContent);
  const pagesElement = document.getElementById("pages");
  const propertiesElement = document.getElementById("properties");
  const listElement = document.getElementById("field-list");
  const statusElement = document.getElementById("status");
  const multiButton = document.getElementById("multi");
  const saveButton = document.getElementById("save");
  const types = new Map(config.types.map((type) => [type.code, type]));
  const pages = new Map(config.pages.map((page) => [page.number, page]));

  const SETTING_LABELS = {
    placeholder: "Texto de exemplo",
    min_length: "Mín. de caracteres",
    max_length: "Máx. de caracteres",
    min_value: "Valor mínimo (datas: AAAA-MM-DD)",
    max_value: "Valor máximo (datas: AAAA-MM-DD)",
    options: "Opções (uma por linha)",
    regex: "Validação (regex)",
    regex_message: "Mensagem de erro da regex",
  };
  const MIN_SIZE = 0.004;

  let fields = config.fields;
  let deleted = [];
  let errors = new Map(); // campo -> mensagens
  let selected = null; // campo selecionado
  let selectedRegion = null;
  let adding = false; // próximos cliques adicionam opções ao campo selecionado
  let dirty = false;
  let multi = []; // regiões marcadas para amarrar: { field, region }
  let multiMode = false; // botão "Selecionar vários" (equivale a segurar Shift)

  // ---------- utilidades ----------
  const usesOptions = (field) => types.get(field.field_type).optionRegions;
  const centerX = (r) => r.x + r.width / 2;
  const centerY = (r) => r.y + r.height / 2;
  const clamp = (value, min, max) => Math.min(Math.max(value, min), max);
  const contains = ([x0, y0, x1, y1], x, y) => x >= x0 && x <= x1 && y >= y0 && y <= y1;

  function create(tag, props = {}, ...children) {
    const element = Object.assign(document.createElement(tag), props);
    element.append(...children);
    return element;
  }

  function markDirty() {
    dirty = true;
    statusElement.textContent = "Alterações não salvas";
  }

  function toRegion(page, [x0, y0, x1, y1]) {
    x0 = clamp(x0, 0, 1);
    y0 = clamp(y0, 0, 1);
    return {
      page, x: x0, y: y0, width: clamp(x1, 0, 1) - x0, height: clamp(y1, 0, 1) - y0, option: "",
    };
  }

  // ---------- encaixe nas guias do PDF ----------
  function boxAt(page, x, y) {
    return pages.get(page).guides.boxes.find((box) => contains(box, x, y));
  }

  // Célula da tabela: linhas mais próximas em volta do ponto
  function cellAt(page, x, y) {
    const { horizontal, vertical } = pages.get(page).guides;
    const tolerance = 0.002;
    const crossing = (lines, value) =>
      lines.filter(([, a, b]) => a - tolerance <= value && b + tolerance >= value).map(([p]) => p);
    const xs = crossing(vertical, y);
    const ys = crossing(horizontal, x);
    const x0 = Math.max(...xs.filter((v) => v < x));
    const x1 = Math.min(...xs.filter((v) => v > x));
    const y0 = Math.max(...ys.filter((v) => v < y));
    const y1 = Math.min(...ys.filter((v) => v > y));
    if (![x0, x1, y0, y1].every(Number.isFinite)) return null;
    const inset = 0.001;
    return [x0 + inset, y0 + inset, x1 - inset, y1 - inset];
  }

  function snapAt(page, x, y) {
    const box = boxAt(page, x, y);
    if (box) return { region: toRegion(page, box), isBox: true };
    const cell = cellAt(page, x, y);
    return cell && { region: toRegion(page, cell), isBox: false };
  }

  // Texto impresso à esquerda da região, na mesma linha da tabela
  function textLeft(region) {
    const y = centerY(region);
    const tolerance = 0.006; // alcança rótulos quebrados em duas linhas
    const isUnit = (text) => text.length <= 3 && !text.endsWith(":"); // ex.: °C, bar, nº da linha
    const found = pages.get(region.page).guides.texts
      .filter(([, y0, x1, y1, text]) => (
        y0 <= y + tolerance && y1 >= y - tolerance && x1 <= region.x + 0.005 && !isUnit(text)
      ))
      .sort((a, b) => b[0] - a[0]);
    return found
      .filter(([x0]) => found[0][0] - x0 < 0.005)
      .sort((a, b) => a[1] - b[1])
      .map(([, , , , text]) => text)
      .join(" ")
      .replace(/[:\s]+$/, "");
  }

  // Texto impresso logo depois da caixinha
  function boxText(region) {
    return boxAt(region.page, centerX(region), centerY(region))?.[4] || "";
  }

  // Cabeçalho centralizado na coluna (ex.: C / NC / NA), em qualquer linha da tabela
  function textAbove(region) {
    const x = centerX(region);
    const found = pages.get(region.page).guides.texts
      .filter(([x0, , x1, y1]) => Math.abs((x0 + x1) / 2 - x) < 0.012 && y1 <= region.y + 0.005)
      .sort((a, b) => b[3] - a[3])[0];
    return found ? found[4] : "";
  }

  function suggestOption(field, region) {
    const used = field.regions.filter((r) => r !== region).map((r) => r.option);
    const missing = field.options.split("\n").map((o) => o.trim()).filter((o) => o && !used.includes(o));
    const candidates = [...missing, boxText(region), textAbove(region)];
    const suggestion = candidates.find((text) => text && !used.includes(text));
    if (suggestion) return suggestion;
    let number = 1;
    while (used.includes(`Opção ${number}`)) number += 1;
    return `Opção ${number}`;
  }

  // ---------- campos ----------
  function newField(type, label, regions) {
    const field = {
      id: null, order: Math.max(0, ...fields.map((f) => f.order)) + 1, field_type: type, label,
      name: "", help_text: "", placeholder: "", required: false, min_length: null,
      max_length: null, min_value: "", max_value: "", options: "", regex: "", regex_message: "",
      regions,
    };
    fields.push(field);
    return field;
  }

  function select(field, region = null) {
    if (field !== selected) adding = false;
    selected = field;
    selectedRegion = region;
    multi = [];
    render();
  }

  // ---------- amarrar quadrados ----------
  const isMarked = (region) => multi.some((item) => item.region === region);

  function setMultiMode(value) {
    multiMode = value;
    multiButton.classList.toggle("adding", value);
    multiButton.setAttribute("aria-pressed", value);
  }

  function mark(items, toggle = false) {
    const before = multi;
    if (!multi.length && selected) {
      multi = selected.regions.map((region) => ({ field: selected, region }));
    }
    for (const item of items) {
      if (!isMarked(item.region)) multi.push(item);
      else if (toggle && before.length) multi = multi.filter(({ region }) => region !== item.region);
    }
    adding = false;
    selected = null;
    selectedRegion = null;
    render();
  }

  function discard(field) {
    if (field.id !== null) deleted.push(field.id);
    fields = fields.filter((f) => f !== field);
  }

  // Junta as regiões marcadas em um só campo, com uma opção por quadrado
  function tie(type) {
    const involved = [...new Set(multi.map(({ field }) => field))];
    const regions = involved.flatMap((field) => field.regions).sort((a, b) => (
      a.page - b.page || (Math.abs(a.y - b.y) > 0.006 ? a.y - b.y : a.x - b.x)
    ));
    const keep = involved.find(usesOptions) || involved.find(({ id }) => id !== null) || involved[0];
    if (!usesOptions(keep)) {
      keep.options = "";
      keep.label = textLeft(regions[0]) || keep.label;
    }
    keep.required = involved.some(({ required }) => required);
    keep.field_type = type;
    keep.regions = regions;
    involved.filter((field) => field !== keep).forEach(discard);
    const names = new Set();
    for (const region of regions) {
      if (names.has(region.option)) region.option = "";
      names.add(region.option);
    }
    regions.forEach((region) => { region.option ||= suggestOption(keep, region); });
    setMultiMode(false);
    markDirty();
    select(keep);
  }

  function untie(field) {
    const [first, ...others] = field.regions;
    for (const region of others) {
      const separate = newField("yes_no", `${field.label} - ${region.option}`, [region]);
      separate.required = field.required;
      region.option = "";
    }
    field.label = `${field.label} - ${first.option}`;
    field.field_type = "yes_no";
    field.options = "";
    field.regions = [first];
    first.option = "";
    markDirty();
    select(field);
  }

  function addRegion(region, isBox) {
    const attach = selected && (selected.regions.length === 0 || (adding && usesOptions(selected)));
    let field = selected;
    if (attach) {
      field.regions.push(region);
    } else {
      const label = (isBox && boxText(region)) || textLeft(region) || `Campo ${fields.length + 1}`;
      field = newField(isBox ? "yes_no" : "text", label, [region]);
    }
    if (usesOptions(field)) region.option = suggestOption(field, region);
    markDirty();
    const keepAdding = attach && usesOptions(field);
    select(field, region);
    adding = keepAdding;
    render();
  }

  function removeField(field) {
    if (field.id !== null) {
      if (!confirm("Excluir este campo? As respostas já enviadas são mantidas.")) return;
      deleted.push(field.id);
    }
    fields = fields.filter((f) => f !== field);
    markDirty();
    select(null);
  }

  function removeSelection() {
    if (!selected) return;
    if (selectedRegion && selected.regions.length > 1) {
      selected.regions = selected.regions.filter((r) => r !== selectedRegion);
      markDirty();
      select(selected);
    } else {
      removeField(selected);
    }
  }

  function setType(field, type) {
    field.field_type = type;
    if (usesOptions(field)) {
      const [first] = field.regions;
      // O rótulo sugerido era o texto da caixinha, que agora vira a opção
      if (first && field.label === boxText(first)) field.label = textLeft(first) || field.label;
      field.regions.forEach((region) => {
        region.option ||= suggestOption(field, region);
      });
      adding = true;
    } else {
      field.regions = field.regions.slice(0, 1);
      field.regions.forEach((region) => { region.option = ""; });
      adding = false;
    }
    selectedRegion = null;
    markDirty();
    render();
  }

  // Região equivalente na linha de baixo da tabela; null se não houver
  function regionBelow(region) {
    const { boxes } = pages.get(region.page).guides;
    const x = centerX(region);
    const y = centerY(region);
    let found;
    if (boxAt(region.page, x, y)) {
      found = boxes
        .filter((b) => Math.abs((b[0] + b[2]) / 2 - x) < 0.006 && (b[1] + b[3]) / 2 > y + 0.004)
        .sort((a, b) => a[1] - b[1])[0];
      if (found && (found[1] + found[3]) / 2 - y > 0.06) found = null;
    } else {
      found = cellAt(region.page, x, region.y + region.height + 0.006);
      if (found && Math.abs(found[2] - found[0] - region.width) > 0.01) found = null;
    }
    if (found) return { ...toRegion(region.page, found), option: region.option };
    // Sem tabela no PDF: apenas desloca para baixo
    if (cellAt(region.page, x, y) || boxes.length) return null;
    const nextY = region.y + region.height;
    return nextY + region.height <= 1 ? { ...region, y: nextY } : null;
  }

  function repeatBelow(field, times) {
    let source = field;
    let done = 0;
    for (; done < times && source.regions.length; done += 1) {
      const regions = source.regions.map(regionBelow);
      if (regions.includes(null)) break;
      // Quadrados soltos já desenhados nessa linha são aproveitados; grupos, não
      const occupying = fields.filter((other) => other.regions.some((existing) => (
        regions.some((r) => r.page === existing.page
          && contains([r.x, r.y, r.x + r.width, r.y + r.height], centerX(existing), centerY(existing)))
      )));
      if (occupying.some((other) => !usesOptions(source) || usesOptions(other))) break;
      occupying.forEach(discard);
      const leftmost = regions.reduce((a, b) => (b.x < a.x ? b : a));
      const { id, name, order, ...settings } = source;
      const copy = newField(source.field_type, textLeft(leftmost) || source.label, regions);
      Object.assign(copy, settings, { label: copy.label, regions });
      source = copy;
    }
    if (done) markDirty();
    select(source);
    if (done < times) statusElement.textContent = `Repetido em ${done} de ${times} linhas: não há linha livre abaixo`;
  }

  // ---------- desenho ----------
  function render() {
    renderRegions();
    renderList();
    renderProperties();
  }

  function place(element, region) {
    element.style.left = `${region.x * 100}%`;
    element.style.top = `${region.y * 100}%`;
    element.style.width = `${region.width * 100}%`;
    element.style.height = `${region.height * 100}%`;
  }

  function renderRegions() {
    pagesElement.querySelectorAll(".editor-region").forEach((element) => element.remove());
    for (const field of fields) {
      for (const region of field.regions) {
        const pageElement = pagesElement.querySelector(`[data-page="${region.page}"]`);
        if (!pageElement) continue;
        const element = create("div", { className: "editor-region" }, create("div", { className: "handle" }));
        element.title = field.label + (region.option ? `: ${region.option}` : "");
        element.classList.toggle("required", field.required);
        element.classList.toggle("active", selectedRegion ? region === selectedRegion : field === selected);
        element.classList.toggle("tied", usesOptions(field));
        element.classList.toggle("sibling", field === selected && region !== selectedRegion);
        element.classList.toggle("marked", isMarked(region));
        element.classList.toggle("invalid", errors.has(field));
        element.target = { field, region };
        place(element, region);
        pageElement.append(element);
      }
    }
  }

  function renderList() {
    document.getElementById("count").textContent = fields.length;
    listElement.replaceChildren(...fields.map((field) => {
      const suffix = field.regions.length ? "" : " (sem região)";
      const item = create("li", { textContent: field.label + suffix, onclick: () => select(field) });
      item.classList.toggle("active", field === selected);
      item.classList.toggle("unplaced", !field.regions.length);
      item.classList.toggle("invalid", errors.has(field));
      return item;
    }));
  }

  function input(object, key, label, props = {}) {
    const { tag = "input", nullable = false, after, ...rest } = props;
    const element = create(tag, { value: object[key] ?? "", ...rest });
    element.addEventListener("input", () => {
      object[key] = nullable && element.value === "" ? null : element.value;
      markDirty();
      renderRegions();
      renderList();
    });
    return create("label", { textContent: label }, element);
  }

  function renderMulti() {
    const enough = multi.length >= 2;
    const button = (textContent, onclick, disabled = false) => create("div", { className: "row" },
      create("button", { type: "button", className: "button", textContent, onclick, disabled }));
    propertiesElement.replaceChildren(
      create("strong", { textContent: `${multi.length} quadrado(s) selecionado(s)` }),
      create("div", {
        className: "hint",
        textContent: enough
          ? "Amarre os quadrados para que façam parte da mesma resposta."
          : "Segure Shift e clique nos outros quadrados da mesma linha.",
      }),
      button("Amarrar: só um pode ser marcado", () => tie("radio"), !enough),
      button("Amarrar: vários podem ser marcados", () => tie("checkboxes"), !enough),
      button("Cancelar", () => { setMultiMode(false); select(null); }),
    );
  }

  function renderProperties() {
    const field = selected;
    propertiesElement.hidden = !field && !multi.length;
    if (multi.length) {
      renderMulti();
      return;
    }
    if (!field) return;
    const type = types.get(field.field_type);
    const parts = [];

    (errors.get(field) || []).forEach((message) => {
      parts.push(create("div", { className: "editor-error", textContent: message }));
    });

    parts.push(input(field, "label", "Nome"));

    const typeSelect = create("select");
    config.types.forEach(({ code, name }) => typeSelect.append(new Option(name, code)));
    typeSelect.value = field.field_type;
    typeSelect.onchange = () => setType(field, typeSelect.value);
    parts.push(create("label", { textContent: "Como é preenchido" }, typeSelect));

    const required = create("input", { type: "checkbox", checked: field.required });
    required.onchange = () => {
      field.required = required.checked;
      markDirty();
      renderRegions();
    };
    parts.push(create("label", { className: "check" }, required, "Obrigatório"));

    if (type.optionRegions) {
      parts.push(create("div", {
        className: "hint",
        textContent: "Um quadrado por opção. Para incluir mais, clique em “Adicionar quadrados” e depois em cada um deles na página.",
      }));
      field.regions.forEach((region, index) => {
        parts.push(input(region, "option", `Opção ${index + 1}`, {
          onfocus: () => { selectedRegion = region; renderRegions(); },
        }));
      });
      const button = create("button", {
        type: "button", textContent: adding ? "Adicionando… (Esc para terminar)" : "Adicionar quadrados",
        className: adding ? "button adding" : "button",
        onclick: () => { adding = !adding; renderProperties(); },
      });
      const row = create("div", { className: "row" }, button);
      if (field.regions.length > 1) {
        row.append(create("button", {
          type: "button", className: "button", textContent: "Desamarrar", onclick: () => untie(field),
        }));
      }
      parts.push(row);
    }

    for (const key of type.settings) {
      const props = {};
      if (key === "options") Object.assign(props, { tag: "textarea", rows: 4 });
      if (key.endsWith("_length")) Object.assign(props, { type: "number", min: 0, nullable: true });
      parts.push(input(field, key, SETTING_LABELS[key], props));
    }

    parts.push(
      input(field, "help_text", "Texto de ajuda"),
      input(field, "name", "Identificador (vazio = automático)"),
    );

    if (field.regions.length) {
      const times = create("input", { type: "number", className: "small", min: 1, max: 100, value: 1 });
      parts.push(create("div", { className: "row" },
        create("button", {
          type: "button", className: "button", textContent: "Repetir abaixo",
          onclick: () => repeatBelow(field, clamp(Number(times.value) || 1, 1, 100)),
        }), times, "linhas"));
    } else {
      parts.push(create("div", { className: "hint", textContent: "Clique ou arraste na página para posicionar este campo." }));
    }
    parts.push(create("div", { className: "row" }, create("button", {
      type: "button", className: "button danger", textContent: "Excluir campo", onclick: () => removeField(field),
    })));
    propertiesElement.replaceChildren(...parts);
  }

  // ---------- mouse e toque ----------
  function startDrag(event) {
    if (event.button !== 0) return;
    event.preventDefault();
    document.activeElement?.blur();
    const pageElement = event.currentTarget;
    const page = Number(pageElement.dataset.page);
    const bounds = pageElement.getBoundingClientRect();
    const position = (e) => ({
      x: clamp((e.clientX - bounds.left) / bounds.width, 0, 1),
      y: clamp((e.clientY - bounds.top) / bounds.height, 0, 1),
    });
    const start = position(event);
    const marking = event.shiftKey || multiMode;
    const regionElement = event.target.closest(".editor-region");
    const resizing = event.target.classList.contains("handle");
    const target = regionElement?.target;
    const original = target && { ...target.region };
    const draft = target ? null : pageElement.appendChild(create("div", { className: "editor-draft" }));
    let moved = false;
    let rect = null;

    function move(e) {
      const now = position(e);
      if (!moved && Math.hypot(e.clientX - event.clientX, e.clientY - event.clientY) < 4) return;
      moved = true;
      if (!target) {
        rect = [Math.min(start.x, now.x), Math.min(start.y, now.y), Math.max(start.x, now.x), Math.max(start.y, now.y)];
        place(draft, toRegion(page, rect));
        return;
      }
      const { region } = target;
      const dx = now.x - start.x;
      const dy = now.y - start.y;
      if (resizing) {
        region.width = clamp(original.width + dx, MIN_SIZE, 1 - region.x);
        region.height = clamp(original.height + dy, MIN_SIZE, 1 - region.y);
      } else {
        region.x = clamp(original.x + dx, 0, 1 - region.width);
        region.y = clamp(original.y + dy, 0, 1 - region.height);
      }
      place(regionElement, region);
    }

    function end(e) {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", end);
      window.removeEventListener("pointercancel", end);
      draft?.remove();
      if (marking && e.type !== "pointercancel") {
        endMarking();
      } else if (target) {
        if (moved) markDirty();
        select(target.field, target.region);
      } else if (e.type === "pointercancel") {
        render();
      } else if (moved) {
        if (rect[2] - rect[0] >= MIN_SIZE && rect[3] - rect[1] >= MIN_SIZE) addRegion(toRegion(page, rect), false);
      } else {
        const snapped = snapAt(page, start.x, start.y);
        if (snapped) addRegion(snapped.region, snapped.isBox);
        else select(null);
      }
    }

    // Com Shift (ou "Selecionar vários"): clicar marca um quadrado, arrastar marca vários
    function endMarking() {
      if (target && moved) {
        markDirty();
        render();
      } else if (target) {
        mark([target], true);
      } else if (moved) {
        const inside = fields.flatMap((field) => field.regions
          .filter((r) => r.page === page && contains(rect, centerX(r), centerY(r)))
          .map((region) => ({ field, region })));
        if (inside.length) mark(inside);
      } else {
        const box = boxAt(page, start.x, start.y);
        if (!box) return;
        const region = toRegion(page, box);
        const label = boxText(region) || textLeft(region) || `Campo ${fields.length + 1}`;
        const field = newField("yes_no", label, [region]);
        markDirty();
        mark([{ field, region }]);
      }
    }

    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", end);
    window.addEventListener("pointercancel", end);
  }

  document.addEventListener("keydown", (event) => {
    if (event.target.closest("input, textarea, select, button, a")) return;
    if (event.key === "Escape") {
      if (adding) {
        adding = false;
        render();
      } else {
        setMultiMode(false);
        select(null);
      }
      return;
    }
    if (!selected) return;
    if (event.key === "Delete" || event.key === "Backspace") {
      event.preventDefault();
      removeSelection();
      return;
    }
    const direction = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key];
    if (!direction) return;
    event.preventDefault();
    const step = event.shiftKey ? 0.005 : 0.001;
    for (const region of selectedRegion ? [selectedRegion] : selected.regions) {
      region.x = clamp(region.x + direction[0] * step, 0, 1 - region.width);
      region.y = clamp(region.y + direction[1] * step, 0, 1 - region.height);
    }
    markDirty();
    renderRegions();
  });

  // ---------- salvar ----------
  async function save() {
    for (const field of fields) {
      if (usesOptions(field) && field.regions.length) {
        field.regions.forEach((region) => { region.option = region.option.trim(); });
        field.options = [...new Set(field.regions.map((region) => region.option))].join("\n");
      }
    }
    saveButton.disabled = true;
    statusElement.textContent = "Salvando…";
    const index = selected ? fields.indexOf(selected) : -1;
    const sent = fields;
    try {
      const response = await fetch(location.href, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": document.querySelector("[name=csrfmiddlewaretoken]").value,
        },
        body: JSON.stringify({ fields, deleted }),
      });
      const data = response.headers.get("Content-Type")?.includes("json") ? await response.json() : {};
      errors = new Map(Object.entries(data.errors || {}).map(([i, messages]) => [sent[i], messages]));
      if (!response.ok) {
        const [first] = errors.keys();
        statusElement.textContent = first ? `${errors.size} campo(s) com erro` : "Não foi possível salvar. Recarregue a página e tente de novo.";
        if (first) select(first);
        return;
      }
      fields = data.fields;
      deleted = [];
      dirty = false;
      statusElement.textContent = "Salvo";
      select(fields[index] || null);
    } catch {
      statusElement.textContent = "Não foi possível salvar. Verifique a conexão.";
    } finally {
      saveButton.disabled = false;
    }
  }

  saveButton.addEventListener("click", save);
  multiButton.addEventListener("click", () => setMultiMode(!multiMode));
  window.addEventListener("beforeunload", (event) => {
    if (dirty) event.preventDefault();
  });

  for (const page of config.pages) {
    const element = create("div", { className: "editor-page" },
      create("img", { src: page.url, alt: `Página ${page.number}`, draggable: false }));
    element.style.aspectRatio = `${page.width} / ${page.height}`;
    element.dataset.page = page.number;
    element.addEventListener("pointerdown", startDrag);
    pagesElement.append(element);
  }
  render();
})();
