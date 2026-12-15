{
  const { current, history, archived } = D.monitor;
  const state = archived ? "Archived view" : "Local build";
  const entries = [current, ...history].map((r, i) => {
    const title = esc(r.asof) + " · " + esc(r.method.version);
    const link = i
      ? '<a href="' +
        (archived ? "../" : "versions/") +
        r.id +
        '/index.html">' +
        title +
        "</a>"
      : "<b>" + title + "</b>";
    return (
      "<article><p>" +
      link +
      " · " +
      esc(r.created) +
      "</p><p>" +
      esc(r.method.policy) +
      "</p><p>Changed exports · " +
      esc(
        r.changed.join(", ") ||
          (i === history.length ? "First import" : "None"),
      ) +
      "</p><details><summary>Coverage, model weights and source hashes</summary><pre>" +
      esc(
        JSON.stringify(
          {
            sources: r.sources,
            originals: r.inputs,
            eligible: r.eligible,
            factors: r.coverage,
            method: r.method,
          },
          null,
          2,
        ),
      ) +
      "</pre></details></article>"
    );
  });
  $("archive").innerHTML = entries.join("");
  $("versions").querySelector("summary").textContent =
    state + " · " + current.asof + " · Snapshot history & methodology";
  if (archived) {
    D.monitor.alerts.unshift("Archived comparison only");
    refreshHealth();
  }
}
if (D.monitor.fallback) {
  $("versions").querySelector("summary").textContent =
    "Recovery view · Snapshot history & methodology";
  $("health").classList.add("recovery");
}
