import { useEffect, useMemo, useState } from "react";
import { apiFetch, clearTokens, saveTokens } from "./api";
import { compressShelfPhoto } from "./imageUtils";
import "./styles.css";

const STK_TIMEOUT_MESSAGE = "STK prompt timed out or phone unreachable. No funds were deducted — tap Top Up to retry.";

const DEMO_ACCOUNTS = [
  { label: "Rep 1 (Level-Up Demo)", username: "rep1", password: "demo1234" },
  { label: "Rep 2 (Brian)", username: "rep2", password: "demo1234" },
  { label: "HQ Manager (Grace)", username: "hq", password: "demo1234" },
];

export default function App() {
  const [user, setUser] = useState(null);
  const [booting, setBooting] = useState(true);

  // Login state
  const [username, setUsername] = useState("rep1");
  const [password, setPassword] = useState("demo1234");
  const [authLoading, setAuthLoading] = useState(false);

  // Navigation tab ("quests" | "audit" | "rewards" | "hq")
  const [tab, setTab] = useState("quests");
  const [toast, setToast] = useState(null); // { type: "success" | "danger" | "info", text: string }

  // Shared & Rep data
  const [quests, setQuests] = useState([]);
  const [products, setProducts] = useState([]);
  const [outlets, setOutlets] = useState([]);
  const [claims, setClaims] = useState([]);
  const [leaderboard, setLeaderboard] = useState([]);
  const [period, setPeriod] = useState("week");
  const [phoneInput, setPhoneInput] = useState("");

  // Audit form state
  const [selectedQuestId, setSelectedQuestId] = useState("");
  const [selectedOutletId, setSelectedOutletId] = useState("");
  const [photoFile, setPhotoFile] = useState(null);
  const [notes, setNotes] = useState("");
  const [itemRows, setItemRows] = useState({});
  const [submittingAudit, setSubmittingAudit] = useState(false);
  const [lastAuditResult, setLastAuditResult] = useState(null);

  // HQ state
  const [summary, setSummary] = useState(null);
  const [alertsList, setAlertsList] = useState([]);
  const [coverageList, setCoverageList] = useState([]);
  const [txList, setTxList] = useState([]);
  const [auditsList, setAuditsList] = useState([]);
  const [reanalyzingId, setReanalyzingId] = useState(null);
  const [topupWatchId, setTopupWatchId] = useState(null);
  const [topupAmount, setTopupAmount] = useState("500");
  const [topupPhone, setTopupPhone] = useState("254708374149");
  const [newQuest, setNewQuest] = useState({
    outlet: "",
    assigned_to: "",
    title: "",
    xp_reward: "60",
    reward_kes: "30",
  });

  useEffect(() => {
    document.body.classList.add("sp-body");
    (async () => {
      try {
        const me = await apiFetch("/auth/me/");
        setUser(me);
        setPhoneInput(me.phone || "");
        setTab(me.role === "MANAGER" ? "hq" : "quests");
      } catch {
        clearTokens();
      } finally {
        setBooting(false);
      }
    })();
  }, []);

  function notify(text, type = "success") {
    setToast({ text, type });
  }

  function initItemRows(prodList) {
    const initial = {};
    for (const p of prodList) {
      initial[p.id] = {
        facings: p.is_competitor ? 2 : 3,
        price_observed: String(p.rrp || ""),
        out_of_stock: false,
      };
    }
    setItemRows(initial);
  }

  async function refreshWorkspace(currentUser = user, activePeriod = period) {
    if (!currentUser) return;
    const [qData, pData, oData, cData, lbData] = await Promise.all([
      apiFetch("/quests/"),
      apiFetch("/products/"),
      apiFetch("/outlets/"),
      apiFetch("/rewards/"),
      apiFetch(`/leaderboard/?period=${activePeriod}`),
    ]);

    setQuests(qData);
    setProducts(pData);
    setOutlets(oData);
    setClaims(cData);
    setLeaderboard(lbData.results || []);

    if (!Object.keys(itemRows).length && pData.length) {
      initItemRows(pData);
    }

    const firstOpen = qData.find((q) => q.status === "OPEN");
    if (firstOpen && !selectedQuestId) {
      setSelectedQuestId(String(firstOpen.id));
    }
    if (oData.length && !selectedOutletId) {
      setSelectedOutletId(String(oData[0].id));
    }

    if (currentUser.role === "MANAGER") {
      const [sumData, alData, covData, txData, auditData] = await Promise.all([
        apiFetch("/hq/summary/"),
        apiFetch("/hq/alerts/"),
        apiFetch("/hq/coverage/"),
        apiFetch("/hq/transactions/"),
        apiFetch("/audits/"),
      ]);
      setSummary(sumData);
      setAlertsList(alData);
      setCoverageList(covData);
      setTxList(txData);
      setAuditsList(auditData);
      setNewQuest((prev) => ({
        ...prev,
        outlet: prev.outlet || (oData[0] ? String(oData[0].id) : ""),
      }));
    }
  }

  useEffect(() => {
    if (user) {
      refreshWorkspace(user, period).catch((err) => notify(err.message, "danger"));
    }
  }, [user, period]);

  useEffect(() => {
    if (!topupWatchId) return undefined;

    let active = true;
    const pollStatus = async () => {
      try {
        const transactions = await apiFetch("/hq/transactions/");
        if (!active) return;
        setTxList(transactions);
        const tx = transactions.find((item) => item.id === topupWatchId);
        if (!tx || tx.status === "PENDING") return;

        active = false;
        window.clearInterval(intervalId);
        setTopupWatchId(null);
        if (tx.result_code === 1037) {
          notify(STK_TIMEOUT_MESSAGE, "danger");
        } else if (tx.status === "SUCCESS") {
          notify(`Top-up successful: KES ${tx.amount} added to the pool.`);
        } else {
          notify(`Top-up ${tx.status.toLowerCase()}. No funds were added to the pool.`, "danger");
        }
        apiFetch("/hq/summary/")
          .then(setSummary)
          .catch((err) => notify(err.message, "danger"));
      } catch (err) {
        if (!active) return;
        active = false;
        window.clearInterval(intervalId);
        setTopupWatchId(null);
        notify(`Couldn't check top-up status: ${err.message}`, "danger");
      }
    };

    const intervalId = window.setInterval(pollStatus, 2000);
    pollStatus();
    return () => {
      active = false;
      window.clearInterval(intervalId);
    };
  }, [topupWatchId]);

  async function handleLogin(e, preset = null) {
    if (e) e.preventDefault();
    setAuthLoading(true);
    setToast(null);
    try {
      const creds = preset || { username, password };
      const data = await apiFetch("/auth/login/", {
        method: "POST",
        body: creds,
      });
      if (!data?.access || !data?.refresh || !data?.user) {
        throw new Error("The login response was incomplete. Please check the server API configuration and try again.");
      }
      saveTokens(data.access, data.refresh);
      setUser(data.user);
      setPhoneInput(data.user.phone || "");
      setLastAuditResult(null);
      setTab(data.user.role === "MANAGER" ? "hq" : "quests");
      notify(`Welcome back, ${data.user.display_name || data.user.username} (${data.user.role})`);
    } catch (err) {
      notify(err.message, "danger");
    } finally {
      setAuthLoading(false);
    }
  }

  function handleLogout() {
    clearTokens();
    setUser(null);
    setLastAuditResult(null);
    setToast(null);
  }

  async function handleSavePhone(e) {
    e.preventDefault();
    try {
      const updated = await apiFetch("/auth/me/", {
        method: "PATCH",
        body: { phone: phoneInput },
      });
      setUser(updated);
      notify(`M-Pesa number updated to ${updated.phone}`);
    } catch (err) {
      notify(err.message, "danger");
    }
  }

  function updateRow(productId, field, value) {
    setItemRows((prev) => ({
      ...prev,
      [productId]: {
        ...prev[productId],
        [field]: value,
        ...(field === "out_of_stock" && value ? { facings: 0 } : {}),
      },
    }));
  }

  async function handleAuditSubmit(e) {
    e.preventDefault();
    if (!photoFile) {
      notify("Please snap or select a shelf photo first.", "danger");
      return;
    }

    setSubmittingAudit(true);
    try {
      const compressed = await compressShelfPhoto(photoFile);
      const itemsPayload = products
        .filter((p) => itemRows[p.id])
        .map((p) => {
          const row = itemRows[p.id];
          const parsedPrice = row.price_observed === "" ? null : Number(row.price_observed);
          return {
            product: p.id,
            facings: row.out_of_stock ? 0 : Number(row.facings || 0),
            price_observed: Number.isFinite(parsedPrice) ? parsedPrice : null,
            out_of_stock: Boolean(row.out_of_stock),
          };
        });

      const formData = new FormData();
      if (selectedQuestId) {
        formData.append("quest", selectedQuestId);
      } else if (selectedOutletId) {
        formData.append("outlet", selectedOutletId);
      }
      formData.append("photo", compressed);
      formData.append("notes", notes);
      formData.append("items", JSON.stringify(itemsPayload));

      const res = await apiFetch("/audits/", {
        method: "POST",
        body: formData,
        isFormData: true,
      });

      setUser(res.user);
      setLastAuditResult(res);
      setPhotoFile(null);
      setNotes("");
      setSelectedQuestId("");
      await refreshWorkspace(res.user, period);

      const lvlMsg = res.reward?.leveled_up ? ` LEVEL UP -> Lv.${res.reward.level_after}!` : "";
      notify(`Earned +${res.reward?.xp_awarded || 0} XP (x${res.reward?.multiplier || 1}).${lvlMsg}`);
    } catch (err) {
      notify(err.message, "danger");
    } finally {
      setSubmittingAudit(false);
    }
  }

  async function handleClaimReward(claimId) {
    try {
      const res = await apiFetch(`/rewards/${claimId}/claim/`, { method: "POST" });
      notify(`Paid KES ${res.claim.amount_kes} (Receipt: ${res.claim.receipt || "SIM"})`);
      await refreshWorkspace(user, period);
    } catch (err) {
      notify(err.message, "danger");
    }
  }

  async function handleHqTopup(e) {
    e.preventDefault();
    try {
      const res = await apiFetch("/hq/topup/", {
        method: "POST",
        body: { amount: Number(topupAmount), phone: topupPhone },
      });
      if (res.transaction.result_code === 1037) {
        notify(STK_TIMEOUT_MESSAGE, "danger");
      } else if (res.transaction.status === "PENDING") {
        setTopupWatchId(res.transaction.id);
        notify("STK prompt sent. Approve it on your phone; the pool will update when the payment finishes.", "info");
      } else if (res.transaction.status === "SUCCESS") {
        notify(`Pool funded: KES ${res.transaction.amount}. Balance: KES ${res.pool_balance}`);
      } else {
        notify(`Top-up ${res.transaction.status.toLowerCase()}. No funds were added to the pool.`, "danger");
      }
      await refreshWorkspace(user, period);
    } catch (err) {
      notify(err.message, "danger");
    }
  }

  async function handleCreateQuest(e) {
    e.preventDefault();
    try {
      await apiFetch("/quests/", {
        method: "POST",
        body: {
          outlet: Number(newQuest.outlet),
          assigned_to: Number(newQuest.assigned_to),
          title: newQuest.title,
          xp_reward: Number(newQuest.xp_reward),
          reward_kes: Number(newQuest.reward_kes),
        },
      });
      setNewQuest((prev) => ({ ...prev, title: "" }));
      notify("New store quest assigned!");
      await refreshWorkspace(user, period);
    } catch (err) {
      notify(err.message, "danger");
    }
  }

  async function handleReanalyzeAudit(auditId) {
    setReanalyzingId(auditId);
    try {
      const updated = await apiFetch(`/audits/${auditId}/analyze/`, { method: "POST" });
      setAuditsList((prev) => prev.map((audit) => (audit.id === auditId ? updated : audit)));
      notify(`Audit #${auditId} re-analyzed (${updated.ai_source}).`);
    } catch (err) {
      notify(err.message, "danger");
    } finally {
      setReanalyzingId(null);
    }
  }

  const repChoices = useMemo(
    () => leaderboard.map((r) => ({ id: r.id, name: r.name })),
    [leaderboard]
  );

  useEffect(() => {
    if (repChoices.length && !newQuest.assigned_to) {
      setNewQuest((prev) => ({ ...prev, assigned_to: String(repChoices[0].id) }));
    }
  }, [repChoices]);

  if (booting) {
    return (
      <div className="d-flex justify-content-center align-items-center min-vh-100">
        <div className="spinner-border text-warning" role="status" />
      </div>
    );
  }

  if (!user) {
    return (
      <div className="container py-4" style={{ maxWidth: 440 }}>
        <div className="text-center mb-4 mt-2">
          <span className="sp-pill">B2B RETAIL EXECUTION</span>
          <h1 className="fw-bold mt-2 mb-1">ShelfPulse</h1>
          <p className="sp-muted small mb-0">
            Gamified store quests, AI shelf vision, and instant M-Pesa micro-rewards
          </p>
        </div>

        {toast && (
          <div className={`alert alert-${toast.type} py-2 small`}>{toast.text}</div>
        )}

        <div className="sp-card p-4 mb-3">
          <form onSubmit={(e) => handleLogin(e)}>
            <div className="mb-3">
              <label className="form-label small sp-muted">Username</label>
              <input
                className="form-control sp-input"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
              />
            </div>
            <div className="mb-3">
              <label className="form-label small sp-muted">Password</label>
              <input
                type="password"
                className="form-control sp-input"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </div>
            <button className="btn sp-btn-primary w-100" disabled={authLoading}>
              {authLoading ? "Signing in..." : "Launch ShelfPulse"}
            </button>
          </form>
        </div>

        <div className="sp-card p-3">
          <div className="small fw-semibold mb-2 sp-muted">One-Tap Demo Logins</div>
          <div className="d-grid gap-2">
            {DEMO_ACCOUNTS.map((acc) => (
              <button
                key={acc.username}
                type="button"
                className="btn btn-outline-light btn-sm text-start py-2 px-3"
                onClick={() => {
                  setUsername(acc.username);
                  setPassword(acc.password);
                  handleLogin(null, acc);
                }}
              >
                <strong>{acc.label}</strong> <span className="sp-muted">({acc.username})</span>
              </button>
            ))}
          </div>
        </div>
      </div>
    );
  }

  const prog = user.progress || { level: 1, xp_into_level: 0, xp_for_next: 100, level_pct: 0 };

  return (
    <div>
      {/* Top Pocket Header */}
      <header className="sticky-top py-2 px-3" style={{ background: "rgba(7, 11, 20, 0.9)", backdropFilter: "blur(10px)", borderBottom: "1px solid var(--sp-border)", zIndex: 1020 }}>
        <div className="container-lg px-0 d-flex justify-content-between align-items-center">
          <div className="d-flex align-items-center gap-2">
            <span className="fw-bold fs-5">ShelfPulse</span>
            <span className="sp-pill">Lv.{prog.level}</span>
            <span className="badge bg-warning text-dark">x{user.next_multiplier}</span>
          </div>

          {/* Desktop / Tablet Nav */}
          <div className="d-none d-md-flex align-items-center gap-2">
            {user.role === "MANAGER" && (
              <button
                className={`btn btn-sm ${tab === "hq" ? "btn-warning fw-bold" : "btn-outline-light"}`}
                onClick={() => setTab("hq")}
              >
                HQ Command
              </button>
            )}
            <button
              className={`btn btn-sm ${tab === "quests" ? "btn-warning fw-bold" : "btn-outline-light"}`}
              onClick={() => setTab("quests")}
            >
              Quests
            </button>
            <button
              className={`btn btn-sm ${tab === "audit" ? "btn-warning fw-bold" : "btn-outline-light"}`}
              onClick={() => setTab("audit")}
            >
              Snap Audit
            </button>
            <button
              className={`btn btn-sm ${tab === "rewards" ? "btn-warning fw-bold" : "btn-outline-light"}`}
              onClick={() => setTab("rewards")}
            >
              Rewards & Ranks
            </button>
            <button className="btn btn-sm btn-outline-secondary text-light" onClick={handleLogout}>
              Exit
            </button>
          </div>

          <button className="btn btn-sm btn-outline-secondary text-light d-md-none" onClick={handleLogout}>
            Exit
          </button>
        </div>
      </header>

      <main className="container-lg py-3 px-3">
        {toast && (
          <div className={`alert alert-${toast.type} d-flex justify-content-between align-items-center py-2 small mb-3`}>
            <span>{toast.text}</span>
            <button type="button" className="btn-close btn-close-sm" onClick={() => setToast(null)} />
          </div>
        )}

        {/* Rep XP & Streak Strip */}
        <div className="sp-card p-3 mb-3">
          <div className="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-2">
            <div>
              <div className="fw-bold">{user.name} <span className="sp-muted small">@{user.username}</span></div>
              <div className="small sp-muted">
                Streak: <strong className="text-warning">{user.streak_days}d</strong> • Total XP: <strong>{user.xp}</strong>
              </div>
            </div>
            <div className="text-end small sp-muted">
              Next audit: <strong className="text-success">x{user.next_multiplier} XP</strong> • {prog.xp_into_level}/{prog.xp_for_next} XP
            </div>
          </div>
          <div className="progress" style={{ height: 8, backgroundColor: "#1e293b" }}>
            <div
              className="progress-bar bg-warning"
              style={{ width: `${Math.min(100, Math.max(4, prog.level_pct || 0))}%` }}
            />
          </div>
        </div>

        {/* TAB 1: QUESTS */}
        {tab === "quests" && (
          <div className="row g-3">
            {quests.length === 0 ? (
              <div className="col-12">
                <div className="sp-card p-4 text-center sp-muted">No quests assigned right now.</div>
              </div>
            ) : (
              quests.map((q) => {
                const isOpen = q.status === "OPEN";
                return (
                  <div key={q.id} className="col-12 col-md-6">
                    <div className="sp-card p-3 h-100 d-flex flex-column justify-content-between">
                      <div>
                        <div className="d-flex justify-content-between align-items-start gap-2 mb-1">
                          <span className={`badge ${isOpen ? "bg-warning text-dark" : "bg-success"}`}>
                            {q.status}
                          </span>
                          <span className="small fw-semibold text-warning">
                            +{q.xp_reward} XP • KES {q.reward_kes}
                          </span>
                        </div>
                        <h6 className="fw-bold mt-2 mb-1">{q.title}</h6>
                        <div className="small sp-muted">
                          {q.outlet?.name} {q.outlet?.area ? `• ${q.outlet.area}` : ""}
                        </div>
                      </div>
                      <div className="mt-3 pt-2" style={{ borderTop: "1px solid var(--sp-border)" }}>
                        {isOpen && user.role === "REP" ? (
                          <button
                            className="btn sp-btn-primary w-100"
                            onClick={() => {
                              setSelectedQuestId(String(q.id));
                              setTab("audit");
                            }}
                          >
                            Start Shelf Audit
                          </button>
                        ) : (
                          <div className="small sp-muted">Due {q.due_date}</div>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        )}

        {/* TAB 2: SNAP AUDIT */}
        {tab === "audit" && (
          <div className="row g-3">
            <div className="col-12 col-lg-7">
              <form className="sp-card p-3 p-md-4" onSubmit={handleAuditSubmit}>
                <h5 className="fw-bold mb-3">Submit Store Audit</h5>

                <div className="mb-3">
                  <label className="form-label small sp-muted">Quest (optional if logging free audit)</label>
                  <select
                    className="form-select sp-select"
                    value={selectedQuestId}
                    onChange={(e) => setSelectedQuestId(e.target.value)}
                  >
                    <option value="">— Free / Unscheduled Audit —</option>
                    {quests
                      .filter((q) => q.status === "OPEN")
                      .map((q) => (
                        <option key={q.id} value={q.id}>
                          {q.title} ({q.outlet?.name}) — +{q.xp_reward} XP / KES {q.reward_kes}
                        </option>
                      ))}
                  </select>
                </div>

                {!selectedQuestId && (
                  <div className="mb-3">
                    <label className="form-label small sp-muted">Select Outlet</label>
                    <select
                      className="form-select sp-select"
                      value={selectedOutletId}
                      onChange={(e) => setSelectedOutletId(e.target.value)}
                    >
                      {outlets.map((o) => (
                        <option key={o.id} value={o.id}>
                          {o.name} ({o.area})
                        </option>
                      ))}
                    </select>
                  </div>
                )}

                <div className="mb-3">
                  <label className="form-label small sp-muted">Shelf Photo (auto-compressed for mobile)</label>
                  <input
                    type="file"
                    accept="image/*"
                    capture="environment"
                    className="form-control sp-input"
                    onChange={(e) => setPhotoFile(e.target.files?.[0] || null)}
                    required
                  />
                </div>

                <div className="mb-3">
                  <label className="form-label small sp-muted">Shelf Notes</label>
                  <input
                    className="form-control sp-input"
                    placeholder="e.g. Competitor promo end-cap, oil almost empty"
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                  />
                </div>

                <div className="mb-3">
                  <div className="small fw-semibold mb-2">SKU Facings & Observed Prices (KES)</div>
                  <div className="d-grid gap-2">
                    {products.map((p) => {
                      const row = itemRows[p.id] || { facings: 0, price_observed: "", out_of_stock: false };
                      return (
                        <div key={p.id} className="sp-card-soft p-2 px-3">
                          <div className="d-flex justify-content-between align-items-center mb-2">
                            <div>
                              <span className="fw-semibold small">{p.name}</span>
                              <span className={`badge ms-2 ${p.is_competitor ? "bg-secondary" : "bg-info text-dark"}`}>
                                {p.is_competitor ? "Rival" : "Ours"}
                              </span>
                            </div>
                            <div className="form-check form-switch m-0">
                              <input
                                className="form-check-input"
                                type="checkbox"
                                checked={Boolean(row.out_of_stock)}
                                onChange={(e) => updateRow(p.id, "out_of_stock", e.target.checked)}
                              />
                              <label className="form-check-label small sp-muted">OOS</label>
                            </div>
                          </div>
                          <div className="row g-2">
                            <div className="col-6">
                              <label className="form-label small sp-muted mb-1">Facings</label>
                              <input
                                type="number"
                                min="0"
                                max="200"
                                disabled={row.out_of_stock}
                                className="form-control form-control-sm sp-input"
                                value={row.facings}
                                onChange={(e) => updateRow(p.id, "facings", e.target.value)}
                              />
                            </div>
                            <div className="col-6">
                              <label className="form-label small sp-muted mb-1">Price (KES)</label>
                              <input
                                type="number"
                                min="0"
                                step="1"
                                className="form-control form-control-sm sp-input"
                                value={row.price_observed}
                                onChange={(e) => updateRow(p.id, "price_observed", e.target.value)}
                              />
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>

                <button className="btn sp-btn-primary w-100" disabled={submittingAudit || user.role !== "REP"}>
                  {user.role !== "REP"
                    ? "Switch to Rep Account to Submit"
                    : submittingAudit
                    ? "Analyzing & Uploading..."
                    : "Submit Audit & Claim XP"}
                </button>
              </form>
            </div>

            <div className="col-12 col-lg-5">
              {lastAuditResult ? (
                <div className="sp-card p-3 p-md-4">
                  <div className="d-flex justify-content-between align-items-center mb-2">
                    <h6 className="fw-bold mb-0">AI Shelf Insight</h6>
                    <span className="sp-pill">{lastAuditResult.audit?.ai_source || "fallback"}</span>
                  </div>
                  <p className="small mb-2">{lastAuditResult.audit?.ai_insights?.summary}</p>
                  {lastAuditResult.audit?.ai_insights?.shelf_share_pct != null && (
                    <div className="small text-success fw-semibold mb-2">
                      Shelf Share: {lastAuditResult.audit.ai_insights.shelf_share_pct}%
                    </div>
                  )}
                  {(lastAuditResult.audit?.ai_insights?.recommended_actions || []).length > 0 && (
                    <ul className="small sp-muted ps-3 mb-2">
                      {lastAuditResult.audit.ai_insights.recommended_actions.map((act, i) => (
                        <li key={i}>{act}</li>
                      ))}
                    </ul>
                  )}
                  {lastAuditResult.reward?.reward_kes > 0 && (
                    <button
                      className="btn sp-btn-emerald w-100 mt-2"
                      onClick={() => setTab("rewards")}
                    >
                      Claim KES {lastAuditResult.reward.reward_kes} Reward Now
                    </button>
                  )}
                </div>
              ) : (
                <div className="sp-card p-4 small sp-muted">
                  Snap a shelf photo, enter facings and observed prices, and ShelfPulse will score your streak, award XP, queue any quest reward, and generate shelf alerts.
                </div>
              )}
            </div>
          </div>
        )}

        {/* TAB 3: REWARDS & LEADERBOARD */}
        {tab === "rewards" && (
          <div className="row g-3">
            <div className="col-12 col-lg-6">
              <div className="sp-card p-3 mb-3">
                <h6 className="fw-bold mb-2">M-Pesa Payout Phone</h6>
                <form onSubmit={handleSavePhone} className="d-flex gap-2">
                  <input
                    className="form-control sp-input"
                    placeholder="0712345678 or 2547..."
                    value={phoneInput}
                    onChange={(e) => setPhoneInput(e.target.value)}
                  />
                  <button className="btn sp-btn-primary px-3">Save</button>
                </form>
              </div>

              <div className="sp-card p-3">
                <h6 className="fw-bold mb-3">Reward Claims</h6>
                {claims.length === 0 ? (
                  <div className="small sp-muted">No reward claims yet.</div>
                ) : (
                  <div className="d-grid gap-2">
                    {claims.map((c) => (
                      <div key={c.id} className="sp-card-soft p-3 d-flex justify-content-between align-items-center">
                        <div>
                          <div className="fw-bold">KES {c.amount_kes} <span className="small sp-muted">• {c.rep}</span></div>
                          <div className="small sp-muted">{c.quest_title} {c.outlet_name ? `(${c.outlet_name})` : ""}</div>
                          {c.receipt && <div className="small text-success">Receipt: {c.receipt}</div>}
                        </div>
                        {c.status === "PENDING" && user.role === "REP" ? (
                          <button className="btn btn-sm sp-btn-emerald px-3" onClick={() => handleClaimReward(c.id)}>
                            Claim
                          </button>
                        ) : (
                          <span className={`badge ${c.status === "PAID" ? "bg-success" : "bg-warning text-dark"}`}>
                            {c.status}
                          </span>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>

            <div className="col-12 col-lg-6">
              <div className="sp-card p-3">
                <div className="d-flex justify-content-between align-items-center mb-3">
                  <h6 className="fw-bold mb-0">Rep Leaderboard</h6>
                  <div className="btn-group btn-group-sm">
                    <button
                      className={`btn ${period === "week" ? "btn-warning fw-bold" : "btn-outline-light"}`}
                      onClick={() => setPeriod("week")}
                    >
                      7d XP
                    </button>
                    <button
                      className={`btn ${period === "all" ? "btn-warning fw-bold" : "btn-outline-light"}`}
                      onClick={() => setPeriod("all")}
                    >
                      All-Time
                    </button>
                  </div>
                </div>

                <div className="d-grid gap-2">
                  {leaderboard.map((row) => (
                    <div
                      key={row.id}
                      className="sp-card-soft p-2 px-3 d-flex justify-content-between align-items-center"
                      style={row.is_me ? { borderColor: "#f59e0b" } : undefined}
                    >
                      <div>
                        <span className="fw-bold me-2">#{row.rank}</span>
                        <span className="fw-semibold">{row.name}</span>
                        <span className="small sp-muted ms-2">Lv.{row.level} • {row.streak_days}d</span>
                      </div>
                      <span className="badge bg-warning text-dark">{row.score} XP</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* TAB 4: HQ COMMAND (MANAGER) */}
        {tab === "hq" && user.role === "MANAGER" && (
          <div className="d-grid gap-3">
            {summary && (
              <div className="row g-2">
                <div className="col-6 col-md-3">
                  <div className="sp-card p-3">
                    <div className="small sp-muted">Outlet Coverage</div>
                    <div className="sp-kpi-num text-info">{summary.coverage_pct}%</div>
                    <div className="small sp-muted">{summary.outlets_covered}/{summary.outlets_total} stores</div>
                  </div>
                </div>
                <div className="col-6 col-md-3">
                  <div className="sp-card p-3">
                    <div className="small sp-muted">Open Alerts</div>
                    <div className="sp-kpi-num text-danger">{summary.alerts_total}</div>
                    <div className="small sp-muted">{summary.alerts_high} high severity</div>
                  </div>
                </div>
                <div className="col-6 col-md-3">
                  <div className="sp-card p-3">
                    <div className="small sp-muted">Reward Pool</div>
                    <div className="sp-kpi-num text-success">KES {summary.pool_balance}</div>
                    <div className="small sp-muted">Paid: KES {summary.total_paid_out}</div>
                  </div>
                </div>
                <div className="col-6 col-md-3">
                  <div className="sp-card p-3">
                    <div className="small sp-muted">Audits Today</div>
                    <div className="sp-kpi-num text-warning">{summary.audits_today}</div>
                    <div className="small sp-muted">{summary.open_quests} open quests</div>
                  </div>
                </div>
              </div>
            )}

            <div className="row g-3">
              {/* STK Pool Top-up & Create Quest */}
              <div className="col-12 col-lg-5 d-grid gap-3">
                <form className="sp-card p-3" onSubmit={handleHqTopup}>
                  <h6 className="fw-bold mb-2">Fund Reward Pool (M-Pesa STK)</h6>
                  <div className="row g-2 mb-2">
                    <div className="col-7">
                      <input
                        className="form-control sp-input"
                        placeholder="2547..."
                        value={topupPhone}
                        onChange={(e) => setTopupPhone(e.target.value)}
                      />
                    </div>
                    <div className="col-5">
                      <input
                        type="number"
                        min="1"
                        className="form-control sp-input"
                        value={topupAmount}
                        onChange={(e) => setTopupAmount(e.target.value)}
                      />
                    </div>
                  </div>
                  <button className="btn sp-btn-emerald w-100">Send STK Top-Up</button>
                </form>

                <form className="sp-card p-3" onSubmit={handleCreateQuest}>
                  <h6 className="fw-bold mb-2">Assign Store Quest</h6>
                  <div className="mb-2">
                    <input
                      className="form-control sp-input"
                      placeholder="Quest title (e.g. Check end-cap display)"
                      value={newQuest.title}
                      onChange={(e) => setNewQuest({ ...newQuest, title: e.target.value })}
                      required
                    />
                  </div>
                  <div className="row g-2 mb-2">
                    <div className="col-6">
                      <select
                        className="form-select sp-select"
                        value={newQuest.outlet}
                        onChange={(e) => setNewQuest({ ...newQuest, outlet: e.target.value })}
                      >
                        {outlets.map((o) => (
                          <option key={o.id} value={o.id}>{o.name}</option>
                        ))}
                      </select>
                    </div>
                    <div className="col-6">
                      <select
                        className="form-select sp-select"
                        value={newQuest.assigned_to}
                        onChange={(e) => setNewQuest({ ...newQuest, assigned_to: e.target.value })}
                      >
                        {repChoices.map((r) => (
                          <option key={r.id} value={r.id}>{r.name}</option>
                        ))}
                      </select>
                    </div>
                  </div>
                  <div className="row g-2 mb-3">
                    <div className="col-6">
                      <label className="form-label small sp-muted mb-1">XP</label>
                      <input
                        type="number"
                        className="form-control sp-input"
                        value={newQuest.xp_reward}
                        onChange={(e) => setNewQuest({ ...newQuest, xp_reward: e.target.value })}
                      />
                    </div>
                    <div className="col-6">
                      <label className="form-label small sp-muted mb-1">Reward (KES)</label>
                      <input
                        type="number"
                        className="form-control sp-input"
                        value={newQuest.reward_kes}
                        onChange={(e) => setNewQuest({ ...newQuest, reward_kes: e.target.value })}
                      />
                    </div>
                  </div>
                  <button className="btn sp-btn-primary w-100">Create Quest</button>
                </form>
              </div>

              {/* Live Alerts & Coverage & M-Pesa Log */}
              <div className="col-12 col-lg-7 d-grid gap-3">
                <div className="sp-card p-3">
                  <h6 className="fw-bold mb-2">Live Shelf Alerts ({alertsList.length})</h6>
                  <div className="d-grid gap-2" style={{ maxHeight: 260, overflowY: "auto" }}>
                    {alertsList.map((a, idx) => (
                      <div key={idx} className="sp-card-soft p-2 px-3 d-flex justify-content-between align-items-start gap-2">
                        <div>
                          <div className="small fw-bold">{a.outlet} • {a.type}</div>
                          <div className="small sp-muted">{a.detail}</div>
                        </div>
                        <span className={`badge ${a.severity === "high" ? "bg-danger" : "bg-warning text-dark"}`}>
                          {a.severity}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="sp-card p-3">
                  <h6 className="fw-bold mb-2">Outlet Coverage</h6>
                  <div className="d-grid gap-2" style={{ maxHeight: 230, overflowY: "auto" }}>
                    {coverageList.map((c) => (
                      <div key={c.id} className="sp-card-soft p-2 px-3 d-flex justify-content-between align-items-center">
                        <div>
                          <div className="small fw-bold">{c.name} <span className="sp-muted">({c.area})</span></div>
                          <div className="small sp-muted">Open alerts: {c.open_alerts}</div>
                        </div>
                        <span
                          className={`badge ${
                            c.status === "COVERED"
                              ? "bg-success"
                              : c.status === "STALE"
                              ? "bg-warning text-dark"
                              : "bg-secondary"
                          }`}
                        >
                          {c.status}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="sp-card p-3">
                  <h6 className="fw-bold mb-2">Recent M-Pesa Ledger</h6>
                  <div className="d-grid gap-2" style={{ maxHeight: 220, overflowY: "auto" }}>
                    {txList.map((tx) => (
                      <div key={tx.id} className="sp-card-soft p-2 px-3 d-flex justify-content-between align-items-center small">
                        <div>
                          <strong>{tx.kind}</strong> • {tx.phone} {tx.simulated ? "(SIM)" : ""}
                          {tx.result_code === 1037 && (
                            <div className="text-danger mt-1">{STK_TIMEOUT_MESSAGE}</div>
                          )}
                        </div>
                        <div className="text-end">
                          <div className="fw-bold">KES {tx.amount}</div>
                          <span
                            className={`badge ${
                              tx.status === "SUCCESS"
                                ? "bg-success"
                                : tx.status === "FAILED" || tx.status === "CANCELLED"
                                ? "bg-danger"
                                : "bg-secondary"
                            }`}
                          >
                            {tx.status}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="sp-card p-3">
                  <h6 className="fw-bold mb-2">AI Shelf Audits ({auditsList.length})</h6>
                  {auditsList.length === 0 ? (
                    <div className="small sp-muted">No shelf audits have been submitted yet.</div>
                  ) : (
                    <div className="d-grid gap-2" style={{ maxHeight: 340, overflowY: "auto" }}>
                      {auditsList.map((aud) => {
                        const ai = aud.ai_insights || {};
                        const healthBadge =
                          ai.stock_health === "CRITICAL"
                            ? "bg-danger"
                            : ai.stock_health === "LOW"
                            ? "bg-warning text-dark"
                            : "bg-success";
                        const actions = Array.isArray(ai.recommended_actions) ? ai.recommended_actions : [];

                        return (
                          <div key={aud.id} className="sp-card-soft p-3">
                            <div className="d-flex justify-content-between align-items-start gap-2 mb-1">
                              <div>
                                <div className="small fw-bold">
                                  {aud.outlet_name || "Outlet"} <span className="sp-muted">• {aud.rep_name || "Rep"}</span>
                                </div>
                                <div className="d-flex flex-wrap gap-1 mt-1">
                                  {ai.stock_health && (
                                    <span className={`badge ${healthBadge}`}>{ai.stock_health}</span>
                                  )}
                                  {ai.shelf_share_pct != null && (
                                    <span className="badge bg-info text-dark">Share: {ai.shelf_share_pct}%</span>
                                  )}
                                  <span className="sp-pill">{aud.ai_source || "fallback"}</span>
                                </div>
                              </div>
                              <button
                                type="button"
                                className="btn btn-sm btn-outline-warning"
                                disabled={reanalyzingId !== null}
                                onClick={() => handleReanalyzeAudit(aud.id)}
                              >
                                {reanalyzingId === aud.id ? "Analyzing..." : "Re-Analyze"}
                              </button>
                            </div>
                            {aud.photo && (
                              <img
                                src={aud.photo}
                                alt={`Shelf audit at ${aud.outlet_name || "outlet"}`}
                                className="rounded w-100 my-2"
                                style={{ maxHeight: 180, objectFit: "cover" }}
                                loading="lazy"
                              />
                            )}
                            {ai.summary && <p className="small mb-1 mt-2">{ai.summary}</p>}
                            {actions.length > 0 && (
                              <ul className="small sp-muted ps-3 mb-0">
                                {actions.map((action, index) => <li key={`${aud.id}-action-${index}`}>{action}</li>)}
                              </ul>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              </div>
            </div>
          </div>
        )}
      </main>

      {/* Thumb-Friendly Pocket Bottom Nav */}
      <nav className="sp-bottom-nav d-flex d-md-none">
        {user.role === "MANAGER" && (
          <button className={`sp-nav-btn ${tab === "hq" ? "active" : ""}`} onClick={() => setTab("hq")}>
            <span>HQ</span>
          </button>
        )}
        <button className={`sp-nav-btn ${tab === "quests" ? "active" : ""}`} onClick={() => setTab("quests")}>
          <span>Quests</span>
        </button>
        <button className={`sp-nav-btn ${tab === "audit" ? "active" : ""}`} onClick={() => setTab("audit")}>
          <span>Snap Audit</span>
        </button>
        <button className={`sp-nav-btn ${tab === "rewards" ? "active" : ""}`} onClick={() => setTab("rewards")}>
          <span>Rewards</span>
        </button>
      </nav>
    </div>
  );
}