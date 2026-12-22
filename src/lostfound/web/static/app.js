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
  };
  input.addEventListener("change", show);
  show();
}

// en geç tarih, en erken tarihten önce seçilemesin
const from = document.getElementById("lost_from");
const to = document.getElementById("lost_to");
if (from && to) {
  const limit = () => (to.min = from.value);
  from.addEventListener("change", limit);
  limit();
}

const lockButtons = (locked) => {
  for (const button of document.querySelectorAll("button")) button.disabled = locked;
};

// onay sorusu ve bekleme yazısı
document.addEventListener("submit", (event) => {
  const form = event.target;
  const button = event.submitter;
  let question = button?.dataset.confirm || form.dataset.confirm;
  const choice = form.querySelector("select");
  if (question && choice) question += `\n\n${choice.selectedOptions[0].text}`;
  if (question && !confirm(question)) {
    event.preventDefault();
    return;
  }
  if (button && form.dataset.busy) {
    button.dataset.text = button.textContent;
    button.textContent = form.dataset.busy;
  }
  setTimeout(() => lockButtons(true)); // istek sürerken başka düğmeye basılmasın
});

// geri tuşuyla dönünce düğmeler kilitli kalmasın
window.addEventListener("pageshow", () => {
  lockButtons(false);
  for (const button of document.querySelectorAll("button[data-text]")) button.textContent = button.dataset.text;
});
