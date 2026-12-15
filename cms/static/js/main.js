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
