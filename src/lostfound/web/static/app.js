// seçilen fotoğrafı formda göster
for (const box of document.querySelectorAll("[data-photo]")) {
  const input = box.querySelector("input");
  const preview = box.querySelector("[data-photo-preview]");
  const show = () => {
    const file = input.files[0];
    if (preview.src) URL.revokeObjectURL(preview.src);
    if (file) preview.src = URL.createObjectURL(file);
    preview.classList.toggle("hidden", !file);
    box.querySelector("[data-photo-empty]").classList.toggle("invisible", Boolean(file));
  };
  input.addEventListener("change", show);
  show();
}

// onay sorusu ve bekleme yazısı
document.addEventListener("submit", (event) => {
  const form = event.target;
  if (form.dataset.confirm && !confirm(form.dataset.confirm)) {
    event.preventDefault();
    return;
  }
  const button = form.querySelector("button:not([type=button])");
  if (!button) return;
  button.dataset.text = button.textContent;
  if (form.dataset.busy) button.textContent = form.dataset.busy;
  setTimeout(() => (button.disabled = true));
});

// geri tuşuyla dönünce düğme kilitli kalmasın
window.addEventListener("pageshow", () => {
  for (const button of document.querySelectorAll("button[data-text]")) {
    button.disabled = false;
    button.textContent = button.dataset.text;
  }
});
