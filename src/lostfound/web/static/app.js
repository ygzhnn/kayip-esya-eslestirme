const MAX_BYTES = 10 * 1024 * 1024; // images.py ile aynı

// seçilen fotoğrafı formda göster
for (const box of document.querySelectorAll("[data-photo]")) {
  const input = box.querySelector("input");
  const preview = box.querySelector("[data-photo-preview]");
  const show = () => {
    const file = input.files[0];
    const tooBig = file && file.size > MAX_BYTES;
    input.setCustomValidity(tooBig ? "Fotoğraf 10 MB'tan büyük olamaz." : "");
    if (tooBig) input.reportValidity();
    if (preview.src) URL.revokeObjectURL(preview.src);
    if (file) preview.src = URL.createObjectURL(file);
    preview.classList.toggle("hidden", !file);
    box.querySelector("[data-photo-empty]").classList.toggle("invisible", Boolean(file));
    input.form.toggleAttribute("data-has-photo", Boolean(file));
  };
  input.addEventListener("change", show);
  show();
}

// fotoğraf yoksa ayrıntılı tarif istenir; aynı kural lost.py'de de var
const detail = document.querySelector("[data-min-words]");
detail?.form.querySelector("button").addEventListener("click", () => {
  const least = Number(detail.dataset.minWords);
  const words = detail.value.split(/\s+/).filter(Boolean).length;
  const enough = detail.form.hasAttribute("data-has-photo") || words >= least;
  detail.setCustomValidity(
    enough ? "" : `Fotoğraf yoksa en az ${least} kelimeyle tarif edin: rengi, markası, üzerindeki yazı ya da çizikler.`
  );
});

// en geç tarih, en erken tarihten önce seçilemesin
const from = document.getElementById("lost_from");
const to = document.getElementById("lost_to");
if (from && to) {
  const limit = () => (to.min = from.value);
  from.addEventListener("change", limit);
  limit();
}

// ilan etiketi yazdıkça dolar
const tag = document.querySelector("[data-tag]");
if (tag) {
  const form = tag.closest("form");
  const fill = () => {
    const data = new FormData(form);
    for (const part of tag.querySelectorAll("[data-from]")) {
      part.textContent = data.get(part.dataset.from)?.trim() || part.dataset.empty;
    }
    const chosen = form.querySelector("[name=category]:checked + svg use");
    if (chosen) tag.querySelector("[data-tag-icon] use").setAttribute("href", chosen.getAttribute("href"));
  };
  form.addEventListener("input", fill);
  fill();
}

// ilanın gizli adresini kopyala; pano yalnızca güvenli adreslerde var
for (const button of document.querySelectorAll("[data-copy]")) {
  button.hidden = !navigator.clipboard;
  button.addEventListener("click", async () => {
    await navigator.clipboard.writeText(location.href);
    button.querySelector("span").textContent = "Kopyalandı";
  });
}

const lockButtons = (locked) => {
  for (const button of document.querySelectorAll("button")) button.disabled = locked;
};

// onay sorusu: düğmesinde yapılacak iş yazar, kabul edilince form yeniden gönderilir
const dialog = document.querySelector("dialog");
let approved = null;
const ask = (question, form, button) => {
  const yes = dialog.querySelector("[value=evet]");
  const danger = button.classList.contains("btn-stop");
  dialog.querySelector("p").textContent = question;
  yes.textContent = button.textContent.trim();
  yes.classList.toggle("btn-main", !danger);
  yes.classList.toggle("btn-stop", danger);
  dialog.returnValue = "";
  dialog.onclose = () => {
    if (dialog.returnValue !== "evet") return;
    approved = button;
    form.requestSubmit(button);
  };
  dialog.showModal();
};

document.addEventListener("submit", (event) => {
  const form = event.target;
  const button = event.submitter;
  if (form.method === "dialog") return;
  let question = button?.dataset.confirm || form.dataset.confirm;
  if (question && approved !== button) {
    event.preventDefault();
    const choice = form.querySelector("select");
    if (choice) question += `\n\n${choice.selectedOptions[0].text}`;
    ask(question, form, button);
    return;
  }
  approved = null;
  if (button && form.dataset.busy) {
    button.dataset.idle = button.innerHTML;
    button.textContent = form.dataset.busy;
  }
  setTimeout(() => lockButtons(true)); // istek sürerken başka düğmeye basılmasın
});

// geri tuşuyla dönünce düğmeler kilitli kalmasın
window.addEventListener("pageshow", () => {
  lockButtons(false);
  for (const button of document.querySelectorAll("button[data-idle]")) button.innerHTML = button.dataset.idle;
});
