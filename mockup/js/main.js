const toggle = document.querySelector(".nav-toggle");
const nav = document.getElementById("site-nav");

toggle.addEventListener("click", () => {
  const open = nav.classList.toggle("open");
  toggle.setAttribute("aria-expanded", String(open));
});

nav.addEventListener("click", (e) => {
  if (e.target.closest("a")) {
    nav.classList.remove("open");
    toggle.setAttribute("aria-expanded", "false");
  }
});

// Tooltips: Escape closes the open one (WCAG 1.4.13); it reopens on the next hover or focus.
const tips = document.querySelectorAll(".tip");
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  for (const tip of tips) {
    if (tip.matches(":hover, :focus-within")) tip.classList.add("is-dismissed");
  }
});
for (const tip of tips) {
  for (const ev of ["mouseleave", "blur"]) {
    tip.addEventListener(ev, () => tip.classList.remove("is-dismissed"));
  }
}

const form = document.getElementById("contact-form");
if (form) {
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    let valid = true;
    for (const input of form.querySelectorAll("input[required], textarea[required]")) {
      const ok = input.value.trim() !== "" && input.checkValidity();
      input.closest(".field").classList.toggle("invalid", !ok);
      input.setAttribute("aria-invalid", String(!ok));
      valid = valid && ok;
    }
    const success = form.querySelector(".form-success");
    success.classList.toggle("show", valid);
    if (valid) form.reset();
  });
}
