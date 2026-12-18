// Visit statistics (plan R59): page views only, without cookies, to the club's own Matomo. The address and the site id
// come from the data- attributes of this script tag. Never add events, user ids or form data here.
(() => {
  const script = document.currentScript;
  const base = script?.dataset.matomoUrl;
  const siteId = script?.dataset.siteId;
  if (!base || !siteId) return;

  // The thank-you page address (?verzonden=) and the month view (?maanden=) are not worth measuring and the first
  // one carries a signed token: report the address without them.
  const url = new URL(location.href);
  for (const name of ["verzonden", "maanden"]) url.searchParams.delete(name);
  url.hash = "";

  const paq = (window._paq = window._paq || []);
  paq.push(["disableCookies"]);
  paq.push(["setDoNotTrack", true]);
  paq.push(["setCustomUrl", url.href]);
  paq.push(["setTrackerUrl", `${base}/matomo.php`]);
  paq.push(["setSiteId", siteId]);
  paq.push(["trackPageView"]);

  const tracker = document.createElement("script");
  tracker.async = true;
  tracker.src = `${base}/matomo.js`;
  document.head.append(tracker);
})();
