// Contact form spam check (plan R61): the vendored ALTCHA widget solves a proof of work in a worker. The widget is
// invisible; this script wires it to "Verstuur" and tells the visitor what is happening. Without JavaScript the form
// is hidden and a notice points to the club's e-mail address and phone numbers; if this script fails to load, the
// server asks for the spam check and shows the same notice.
const form = document.querySelector("form[data-spam-check]");
const widget = form?.querySelector("altcha-widget");
const status = form?.querySelector(".spam-status");
const button = form?.querySelector('button[type="submit"]');

if (form && widget && status && button && globalThis.$altcha) {
  const workerUrl = new URL(form.dataset.workerUrl, location.href);
  globalThis.$altcha.algorithms.set("PBKDF2/SHA-256", () => new Worker(workerUrl));

  const WAITING = "Even geduld, we controleren op spam…";
  const FAILED = "De spamcontrole is mislukt. Probeer opnieuw te versturen.";
  let checking = false;
  let failedBefore = false;

  const setBusy = (busy) => {
    checking = busy;
    form.toggleAttribute("aria-busy", busy);
    button.toggleAttribute("aria-disabled", busy);
  };

  // Resolves when the widget is verified or has failed. Calling verify() while it is already working would restart the
  // work, so a check that started on focus is awaited instead.
  const settle = () =>
    new Promise((resolve) => {
      const onState = (event) => {
        const state = event.detail.state;
        if (state !== "verified" && state !== "error") return;
        widget.removeEventListener("statechange", onState);
        resolve(state);
      };
      widget.addEventListener("statechange", onState);
      const state = widget.getState();
      if (state === "verified" || state === "error") onState({ detail: { state } });
      else if (state !== "verifying") widget.verify();
    });

  const nextTick = () => new Promise((resolve) => setTimeout(resolve, 0));

  const checkThenSubmit = async (submitter) => {
    setBusy(true);
    status.textContent = WAITING;
    const state = await settle();
    await nextTick();
    const solved = state === "verified" && form.elements.altcha?.value;
    setBusy(false);
    if (!solved) {
      failedBefore = true;
      status.textContent = FAILED;
      return;
    }
    status.textContent = "";
    form.requestSubmit(submitter);
  };

  form.addEventListener("submit", (event) => {
    if (widget.getState() === "verified" && form.elements.altcha?.value) return;
    // After one failed check the next send goes to the server as it is, so it can explain what to do (for example
    // when the form was open so long that it has to be renewed).
    if (failedBefore) return;
    event.preventDefault();
    if (!checking) checkThenSubmit(event.submitter);
  });
}
