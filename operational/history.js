{
  const { current, history, archived } = D.monitor;
  const state = archived ? "Archived view" : "Research snapshot";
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
            publication: r.publication,
            refreshDeadlineUTC: r.deadline,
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
if (D.movement) {
  const m = D.movement;
  $("archive").insertAdjacentHTML("afterbegin",
    '<h3>Top 25 changes · '+esc(m.start)+' → '+esc(m.end)+'</h3>'+
    '<p>Ranks within each list. Weighted percentile point changes, rounded. A dash means unavailable. Descriptive only.</p>'+
    Object.entries(m.models).map(([model, rows]) =>
      '<details><summary>'+esc(model)+'</summary><pre>'+rows.map(r =>
        esc(r.ticker)+' · '+(r.prior ?? 'Entry')+' → '+(r.current ?? 'Exit')+' · '+
        Object.entries(r.contributions).map(([k,v])=>esc(k)+' '+(v ?? '—')).join(' / ')
      ).join('\n')+'</pre></details>').join(''));
}
function checkDeadline() {
  if (pastDeadline() && !D.monitor.fallback) {
    D.monitor.alerts.unshift("STALE · Refresh overdue · Last snapshot "+D.technical);
    $("health").classList.add("recovery");
    refreshHealth();
    return true;
  }
  return false;
}
if (!checkDeadline()) {
  const timer = setInterval(() => { if (checkDeadline()) clearInterval(timer); }, 60000);
}
