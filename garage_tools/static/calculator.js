(() => {
  "use strict";

  const config = JSON.parse(document.getElementById("calculator-data").textContent);
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  const form = document.getElementById("calculator-form");
  const doorList = document.getElementById("door-list");
  const alertBox = document.getElementById("form-alert");
  const money = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
  const customDescription = document.getElementById("custom-description");
  const customAmount = document.getElementById("custom-amount");
  function hasCustom() {
    return Boolean(customDescription?.value.trim() && customAmount?.value);
  }
  for (const input of [customDescription, customAmount]) {
    input?.addEventListener("input", () => {
      customDescription.required = Boolean(customAmount.value);
      customAmount.required = Boolean(customDescription.value.trim());
      renumberDoors();
    });
  }
  let lastPayload = null;
  let lastResult = null;
  let liveTimer = null;
  let doorSequence = 0;

  const escapeHtml = (value) => String(value ?? "").replace(/[&<>'"]/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;"
  })[char]);

  const selectOptions = (category) => (config.field_options[category] || [])
    .map(item => `<option value="${escapeHtml(item.value)}">${escapeHtml(item.value)}</option>`).join("");

  const openerOptions = config.openers.map(item =>
    `<option value="${item.id}">${escapeHtml(item.name)} · ${money.format(item.price)}</option>`
  ).join("");

  const flatRateOptions = config.flat_rates.map(item => `
    <label class="choice-chip"><input type="checkbox" value="${item.id}"><span>${escapeHtml(item.name)} <small>${money.format(item.price)}</small></span></label>
  `).join("");
  const serviceOptions = config.service_rules.map(item => `
    <div class="service-choice"><input type="checkbox" class="service-selected" value="${escapeHtml(item.code)}" aria-label="Apply ${escapeHtml(item.name)}"><span>${escapeHtml(item.name)} <small>${item.basis === "fraction" ? `${item.price * 100}% of install` : `${money.format(item.price)}${item.basis === "sqft" ? "/sq. ft." : ""}`}</small>${item.note ? `<small>${escapeHtml(item.note)}</small>` : ""}</span><input class="service-quantity" type="number" min="1" step="1" value="1" aria-label="${escapeHtml(item.name)} quantity"></div>
  `).join("");

  function setAlert(message = "") {
    alertBox.textContent = message;
    alertBox.classList.toggle("hidden", !message);
    if (message) alertBox.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  function updateDoorRequirements(card) {
    const repairJob = document.getElementById("job-type").value === "Repair";
    const workType = card.querySelector(".work-type");
    workType.querySelector('option[value="install"]').disabled = repairJob;
    if (repairJob) workType.value = "replacement";
    const sizedService = [...card.querySelectorAll(".service-selected:checked")]
      .some(input => input.value === "panel_set" || input.value === "insulation");
    const needsSize = workType.value === "install" || sizedService;
    card.querySelectorAll(".door-width, .door-height").forEach(input => {
      input.required = needsSize;
      input.nextElementSibling.textContent = needsSize ? "Feet" : "Feet · optional for flat repairs";
    });
  }

  function addDoor(defaults = {}) {
    doorSequence += 1;
    const card = document.createElement("article");
    card.className = "door-card";
    card.dataset.doorId = doorSequence;
    card.innerHTML = `
      <div class="door-card-heading"><div><span class="door-number"></span><strong>Garage door</strong></div><div><span class="door-line-total">Not calculated</span><button class="icon-button remove-door" type="button" aria-label="Remove door">×</button></div></div>
      <div class="form-grid door-grid">
        <label>Quantity<input class="door-quantity" type="number" min="1" step="1" value="${escapeHtml(defaults.quantity || 1)}" required></label>
        <label>Width<input class="door-width" type="number" min="0.1" step="0.1" value="${escapeHtml(defaults.width || "")}" required><span class="field-hint">Feet</span></label>
        <label>Height<input class="door-height" type="number" min="0.1" step="0.1" value="${escapeHtml(defaults.height || "")}" required><span class="field-hint">Feet</span></label>
        <label class="span-2">Door style<select class="door-style">${selectOptions("door_style")}</select></label>
        <label>Pricing type<select class="pricing-type"><option>Standard</option><option>Drum Door</option></select></label>
        <label>Work type<select class="work-type"><option value="install">New installation</option><option value="replacement">Replacement / repair</option></select></label>
        <label class="check"><input class="red-iron" type="checkbox"> Red iron rates</label>
        <label>Color<select class="door-color">${selectOptions("color")}</select></label>
        <label>Insulation<select class="door-insulation">${selectOptions("insulation")}</select></label>
        <label>Windows<select class="door-window">${selectOptions("window")}</select></label>
        <label>Opener quantity<input class="opener-quantity" type="number" min="0" step="1" value="0"></label>
        <label class="span-2">Opener<select class="opener-id"><option value="">None</option>${openerOptions}</select></label>
        <fieldset class="span-all"><legend>Flat-rate add-ons</legend><div class="choice-row">${flatRateOptions || '<span class="muted">No active add-ons</span>'}</div></fieldset>
        <fieldset class="span-all"><legend>Replacement and service work</legend><p class="field-hint">Replacement work omits the base new-install charge. Enter the number of each task performed.</p><div class="service-grid">${serviceOptions}</div></fieldset>
      </div>`;
    card.querySelector(".remove-door").addEventListener("click", () => {
      if (doorList.children.length === 1 && !hasCustom() && !document.getElementById("trip-fee-code").value) return;
      card.remove();
      renumberDoors();
      scheduleLiveCalculate();
    });
    card.querySelectorAll("input, select").forEach(control => control.addEventListener("change", scheduleLiveCalculate));
    card.querySelectorAll(".work-type, .service-selected").forEach(control =>
      control.addEventListener("change", () => updateDoorRequirements(card)));
    doorList.appendChild(card);
    updateDoorRequirements(card);
    renumberDoors();
  }

  function renumberDoors() {
    [...doorList.children].forEach((card, index) => {
      card.querySelector(".door-number").textContent = String(index + 1).padStart(2, "0");
      card.querySelector(".remove-door").disabled = doorList.children.length === 1 && !hasCustom() && !document.getElementById("trip-fee-code").value;
    });
  }

  function doorPayload(card) {
    return {
      quantity: card.querySelector(".door-quantity").value,
      width: card.querySelector(".door-width").value,
      height: card.querySelector(".door-height").value,
      door_style: card.querySelector(".door-style").value,
      pricing_type: card.querySelector(".pricing-type").value,
      work_type: card.querySelector(".work-type").value,
      red_iron: card.querySelector(".red-iron").checked,
      color: card.querySelector(".door-color").value,
      insulation: card.querySelector(".door-insulation").value,
      window: card.querySelector(".door-window").value,
      opener_quantity: card.querySelector(".opener-quantity").value || 0,
      opener_id: card.querySelector(".opener-id").value ? Number(card.querySelector(".opener-id").value) : null,
      flat_rate_ids: [...card.querySelectorAll('.choice-chip input:checked')].map(input => Number(input.value)),
      services: [...card.querySelectorAll('.service-choice')].filter(row => row.querySelector('.service-selected').checked).map(row => ({
        code: row.querySelector('.service-selected').value,
        quantity: row.querySelector('.service-quantity').value,
      })),
    };
  }

  function buildPayload() {
    const location = document.getElementById("location-id");
    return {
      installer_id: Number(document.getElementById("installer-id").value),
      miles: document.getElementById("miles").value,
      ...(customDescription?.value.trim() || customAmount?.value ? {
        custom_work: {description: customDescription.value.trim(), amount: customAmount.value}
      } : {}),
      trip_fee_code: document.getElementById("trip-fee-code").value,
      doors: [...doorList.children].map(doorPayload),
      job: {
        date: document.getElementById("job-date").value,
        location_id: Number(location.value),
        location_name: location.selectedOptions[0]?.textContent || "",
        customer_name: document.getElementById("customer-name").value.trim(),
        invoice: document.getElementById("customer-invoice").value.trim(),
        phone: document.getElementById("customer-phone").value.trim(),
        street: document.getElementById("customer-street").value.trim(),
        city: document.getElementById("customer-city").value.trim(),
        state: document.getElementById("customer-state").value.trim(),
        zip_code: document.getElementById("customer-zip").value.trim(),
        installer_name: document.getElementById("installer-id").selectedOptions[0]?.textContent || "",
        helper_name: document.getElementById("helper-name").value.trim(),
        job_type: document.getElementById("job-type").value,
        return_day: document.getElementById("return-day").value,
        truss_type: document.getElementById("truss-type").value,
        door_placement: document.getElementById("door-placement").value,
        building_height: document.getElementById("building-height").value,
        concrete: document.getElementById("concrete").value,
        notes: document.getElementById("notes").value.trim(),
      }
    };
  }

  async function calculate({ validate = true } = {}) {
    if (validate && !form.reportValidity()) return null;
    const payload = buildPayload();
    try {
      const response = await fetch("/api/calculate", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
        body: JSON.stringify(payload),
      });
      const data = await response.json();
      if (!response.ok || !data.ok) throw new Error(data.error || "Calculation failed.");
      lastPayload = payload;
      lastResult = data.result;
      renderResult(data.result);
      setAlert();
      return data.result;
    } catch (error) {
      document.getElementById("print-button").disabled = true;
      if (validate) setAlert(error.message);
      return null;
    }
  }

  function renderResult(result) {
    document.getElementById("grand-total").textContent = money.format(result.total);
    document.getElementById("summary-miles").textContent = `${result.miles.toFixed(1)} mi`;
    document.getElementById("summary-band").textContent = result.mileage_band;
    document.getElementById("summary-sqft").textContent = `${result.actual_square_feet.toFixed(1)} sq. ft.`;
    const minimumRow = document.getElementById("minimum-row");
    minimumRow.classList.toggle("hidden", !result.minimum_adjustment);
    document.getElementById("summary-minimum").textContent = money.format(result.minimum_adjustment);
    const gdimRow = document.getElementById("gdim-row");
    gdimRow.classList.toggle("hidden", !result.gdim_total);
    document.getElementById("summary-gdim").textContent = result.gdim_total
      ? `${result.gdim_miles.toFixed(1)} mi × ${money.format(result.gdim_rate)} = ${money.format(result.gdim_total)}`
      : "—";
    if (customAmount) {
      document.getElementById("custom-row").classList.toggle("hidden", !result.custom_total);
      document.getElementById("summary-custom").textContent = money.format(result.custom_total);
    }
    document.getElementById("trip-row").classList.toggle("hidden", !result.trip_fee_total);
    document.getElementById("summary-trip-name").textContent = result.trip_fee_name || "Trip fee";
    document.getElementById("summary-trip").textContent = money.format(result.trip_fee_total);
    const summary = document.getElementById("line-summary");
    summary.innerHTML = "";
    result.lines.forEach((line, index) => {
      const row = document.createElement("div");
      const detail = line.work_type === "install"
        ? `${line.square_feet.toFixed(1)} sq. ft. × ${money.format(line.rate)}`
        : line.width ? `Repair / service · ${line.width} × ${line.height} ft` : "Repair / service · no size needed";
      row.innerHTML = `<span>Door ${index + 1}<small>${detail}</small></span><strong>${money.format(line.line_total)}</strong>`;
      summary.appendChild(row);
      doorList.children[index]?.querySelector(".door-line-total").replaceChildren(document.createTextNode(money.format(line.line_total)));
    });
    document.getElementById("print-button").disabled = false;
  }

  function scheduleLiveCalculate() {
    window.clearTimeout(liveTimer);
    liveTimer = window.setTimeout(() => {
      const ready = document.getElementById("installer-id").value && document.getElementById("miles").value !== "" && [...doorList.querySelectorAll(".door-width,.door-height")].every(input => !input.required || input.value);
      if (ready) calculate({ validate: false });
    }, 350);
  }

  async function calculateDistance() {
    const button = document.getElementById("distance-button");
    const status = document.getElementById("distance-status");
    button.disabled = true;
    status.textContent = "Calculating road mileage…";
    const body = {
      location_id: Number(document.getElementById("location-id").value),
      street: document.getElementById("customer-street").value.trim(),
      city: document.getElementById("customer-city").value.trim(),
      state: document.getElementById("customer-state").value.trim(),
      zip_code: document.getElementById("customer-zip").value.trim(),
    };
    try {
      const response = await fetch("/api/distance", { method: "POST", headers: { "Content-Type": "application/json", "X-CSRFToken": csrf }, body: JSON.stringify(body) });
      const data = await response.json();
      if (!response.ok || !data.ok) throw new Error(data.error || "Mileage lookup failed.");
      document.getElementById("miles").value = data.miles.toFixed(1);
      status.textContent = data.route_type === "truck"
        ? `${data.miles.toFixed(1)} one-way miles · large-truck route`
        : `${data.miles.toFixed(1)} one-way miles · standard vehicle route`;
      scheduleLiveCalculate();
    } catch (error) {
      status.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  }

  document.getElementById("job-date").valueAsDate = new Date();
  document.getElementById("job-type").addEventListener("change", () =>
    [...doorList.children].forEach(updateDoorRequirements));
  document.getElementById("add-door").addEventListener("click", () => addDoor());
  document.getElementById("trip-fee-code").addEventListener("change", renumberDoors);
  document.getElementById("distance-button").addEventListener("click", calculateDistance);
  document.getElementById("calculate-button").addEventListener("click", () => calculate());
  document.getElementById("print-button").addEventListener("click", async () => {
    const result = await calculate();
    if (!result) return;
    document.getElementById("print-payload").value = JSON.stringify(lastPayload);
    document.getElementById("print-form").submit();
  });
  document.getElementById("reset-button").addEventListener("click", () => window.location.reload());
  form.querySelectorAll("input, select, textarea").forEach(control => control.addEventListener("change", scheduleLiveCalculate));
  addDoor();
})();
