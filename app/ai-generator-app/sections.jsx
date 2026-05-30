/* ============================================================
   AI Generator — content sections
   Trends · Scripts (tabbed) · Virality (dial + metrics + factors)
   ============================================================ */

/* ---------------- Trends ---------------- */
function urgencyTone(u) {
  u = (u || "").toLowerCase();
  if (u === "breaking") return "urg-breaking";
  if (u === "rising") return "urg-rising";
  return "urg-established";
}

function TrendCard({ trend, rank }) {
  const score = Math.max(0, Math.min(100, Number(trend.score) || 0));
  return (
    <div className="card trend-card">
      <div className="trend-top">
        <span className="trend-rank">{String(rank).padStart(2, "0")}</span>
        <span className={"badge " + urgencyTone(trend.urgency)}>
          {(trend.urgency || "—").toUpperCase()}
        </span>
      </div>
      <h3 className="trend-phrase">{trend.phrase}</h3>

      <div className="trend-score-row">
        <div className="bar">
          <div className="bar-fill" style={{ width: score + "%" }} />
        </div>
        <span className="trend-score-num">{score}</span>
      </div>

      <p className="trend-why">{trend.why_trending}</p>

      <div className="trend-meta">
        <div className="trend-angle">
          <Icon name="bolt" size={14} />
          <span>{trend.content_angle}</span>
        </div>
        <div className="trend-aud">
          <Icon name="users" size={13} />
          <span>{trend.target_audience}</span>
        </div>
      </div>

      <div className="trend-stats">
        <span>
          velocity <strong>{Math.round(Number(trend.velocity) || 0)}</strong>
        </span>
        <span className="trend-stat-sep" />
        <span>
          accel <strong>+{Math.round(Number(trend.acceleration) || 0)}</strong>
        </span>
      </div>
    </div>
  );
}

function TrendsSection({ trends }) {
  if (!trends || !trends.length) return null;
  return (
    <section className="section">
      <SectionHead icon="trending" title="Trend Discovery" count={trends.length} />
      <div className="trend-grid">
        {trends.map((t, i) => (
          <TrendCard key={i} trend={t} rank={i + 1} />
        ))}
      </div>
    </section>
  );
}

/* ---------------- Scripts (tabbed) ---------------- */
const SCRIPT_TABS = [
  { key: "reel", label: "Reel Script", icon: "file" },
  { key: "linkedin", label: "LinkedIn", icon: "linkedin" },
  { key: "instagram", label: "Instagram", icon: "instagram" },
  { key: "thumb", label: "Thumbnail", icon: "photo" },
];

function ScriptCard({ script, trend, virality }) {
  const [tab, setTab] = useState("reel");
  const v = virality || {};
  const verdict = v.verdict || window.verdictOf(v.score || 0);

  return (
    <div className="card script-card">
      <div className="script-head">
        <div className="script-head-l">
          <span className="script-phrase">{trend ? trend.phrase : "Script"}</span>
          {script.estimated_duration_seconds ? (
            <span className="dur">
              <Icon name="clock" size={13} />
              {Math.round(script.estimated_duration_seconds)}s
            </span>
          ) : null}
        </div>
        {v.score != null && (
          <div className={"score-chip tone-" + verdict.tone}>
            <span className="score-chip-emoji">{verdict.emoji}</span>
            <span className="score-chip-num">{v.score}</span>
          </div>
        )}
      </div>

      <div className="tabs">
        {SCRIPT_TABS.map((t) => (
          <button
            key={t.key}
            className={"tab" + (tab === t.key ? " tab-active" : "")}
            onClick={() => setTab(t.key)}
          >
            <Icon name={t.icon} size={14} />
            <span>{t.label}</span>
          </button>
        ))}
      </div>

      <div className="tab-body">
        {tab === "reel" && <ReelTab script={script} />}
        {tab === "linkedin" && <LinkedInTab script={script} />}
        {tab === "instagram" && <InstagramTab script={script} />}
        {tab === "thumb" && <ThumbTab script={script} />}
      </div>
    </div>
  );
}

function ReelTab({ script }) {
  const insights = Array.isArray(script.insights) ? script.insights : [];
  const reelText =
    `HOOK: ${script.hook}\n\n${script.story}\n\n` +
    insights.map((x, i) => `${i + 1}. ${x}`).join("\n") +
    `\n\nCTA: ${script.cta}`;
  return (
    <div className="reel">
      <div className="reel-actions">
        <CopyButton getText={() => reelText} label="Copy script" />
      </div>
      <div className="kv">
        <span className="kv-key">Hook</span>
        <p className="hook">{script.hook}</p>
      </div>
      <div className="kv">
        <span className="kv-key">Story</span>
        <p>{script.story}</p>
      </div>
      <div className="kv">
        <span className="kv-key">Insights</span>
        <ul className="insights">
          {insights.map((x, i) => (
            <li key={i}>
              <span className="insight-n">{i + 1}</span>
              <span>{x}</span>
            </li>
          ))}
        </ul>
      </div>
      <div className="kv">
        <span className="kv-key">Call to action</span>
        <p className="cta">{script.cta}</p>
      </div>
    </div>
  );
}

function LinkedInTab({ script }) {
  return (
    <div className="social">
      <div className="social-actions">
        <CopyButton getText={() => script.linkedin_post || ""} label="Copy post" />
      </div>
      <p className="social-body">{script.linkedin_post}</p>
      <HashRow tags={script.linkedin_hashtags} />
    </div>
  );
}

function InstagramTab({ script }) {
  const words = window.countWords(script.instagram_caption);
  const tags  = window.countHashtags(script.instagram_hashtags);

  const [imgUrl,    setImgUrl]    = React.useState(null);
  const [imgLoading, setImgLoading] = React.useState(false);
  const [imgError,  setImgError]  = React.useState("");

  const generateImage = async () => {
    setImgLoading(true);
    setImgError("");
    const phrase  = (script.trend_phrase || script.phrase || "trending topic").toLowerCase();
    const niche   = (script.niche || "technology").toLowerCase();
    const angle   = script.content_angle || "";
    const prompt  =
      `${phrase}. ${angle}. Cinematic vertical portrait photo, dramatic lighting, ` +
      `dark moody background, photorealistic, professional, no text, no watermark. ` +
      `Theme: ${niche}`;
    try {
      const res  = await fetch(`${window.API_BASE}/api/generate-image`, {
        method:  "POST",
        headers: { "Content-Type": "application/json" },
        body:    JSON.stringify({ prompt, query: phrase, aspect_ratio: "1:1" }),
      });
      if (!res.ok) {
        const e = await res.json().catch(() => ({}));
        throw new Error(e.detail || `Error ${res.status}`);
      }
      const data = await res.json();
      setImgUrl(data.image_url);
    } catch (e) {
      setImgError(e.message || "Image generation failed");
    } finally {
      setImgLoading(false);
    }
  };

  return (
    <div className="social">
      <div className="social-actions">
        <span className="social-meta">{words} words · {tags} tags</span>
        <CopyButton getText={() => script.instagram_caption || ""} label="Copy caption" />
      </div>
      <p className="social-body">{script.instagram_caption}</p>
      <HashRow tags={script.instagram_hashtags} />

      <div style={{ marginTop: "16px" }}>
        <button
          className="btn-gen-img"
          onClick={generateImage}
          disabled={imgLoading}
          style={{
            display: "flex", alignItems: "center", gap: "8px",
            padding: "8px 16px", borderRadius: "8px", cursor: imgLoading ? "wait" : "pointer",
            background: "linear-gradient(135deg,#7c6cff,#a855f7)",
            color: "#fff", border: "none", fontSize: "13px", fontWeight: 600,
          }}
        >
          {imgLoading ? "✦ Generating…" : imgUrl ? "↺ Regenerate Image" : "✦ Generate Post Image"}
        </button>
        {imgError && <p style={{ color: "#f87171", fontSize: "12px", marginTop: "6px" }}>{imgError}</p>}
        {imgUrl && (
          <div style={{ marginTop: "12px", borderRadius: "12px", overflow: "hidden", maxWidth: "340px" }}>
            <img
              src={imgUrl}
              alt="AI generated Instagram post"
              style={{ width: "100%", display: "block", borderRadius: "12px" }}
            />
            <a
              href={imgUrl}
              download={`post-${(script.trend_phrase||"image").replace(/\s+/g,"-")}.png`}
              style={{
                display: "block", textAlign: "center", marginTop: "8px",
                fontSize: "12px", color: "#7c6cff", textDecoration: "underline",
              }}
            >
              ↓ Download image
            </a>
          </div>
        )}
      </div>
    </div>
  );
}

function ThumbTab({ script }) {
  return (
    <div className="thumb">
      <div className="thumb-preview">
        <div className="thumb-grain" />
        <div className="thumb-text">
          <div className="thumb-title">{script.thumbnail_title}</div>
          <div className="thumb-sub">{script.thumbnail_subtitle}</div>
        </div>
        <div className="thumb-badge">
          <Icon name="photo" size={14} /> 1280×720
        </div>
      </div>
      <div className="thumb-fields">
        <div className="kv">
          <span className="kv-key">Title</span>
          <p>{script.thumbnail_title}</p>
        </div>
        <div className="kv">
          <span className="kv-key">Subtitle</span>
          <p>{script.thumbnail_subtitle}</p>
        </div>
      </div>
    </div>
  );
}

function ScriptsSection({ scripts, trends, virality }) {
  if (!scripts || !scripts.length) return null;
  return (
    <section className="section">
      <SectionHead icon="file" title="Script Generation" count={scripts.length} />
      <div className="script-grid">
        {scripts.map((s, i) => (
          <ScriptCard
            key={i}
            script={s}
            trend={trends[i]}
            virality={virality[i]}
          />
        ))}
      </div>
    </section>
  );
}

/* ---------------- Virality ---------------- */
function CircularScore({ score, tone }) {
  const r = 52;
  const c = 2 * Math.PI * r;
  const pct = Math.max(0, Math.min(100, score)) / 100;
  return (
    <div className={"dial tone-" + tone}>
      <svg width="140" height="140" viewBox="0 0 140 140">
        <circle cx="70" cy="70" r={r} className="dial-track" />
        <circle
          cx="70"
          cy="70"
          r={r}
          className="dial-prog"
          strokeDasharray={c}
          strokeDashoffset={c * (1 - pct)}
          transform="rotate(-90 70 70)"
        />
      </svg>
      <div className="dial-center">
        <span className="dial-num">{score}</span>
        <span className="dial-of">/100</span>
      </div>
    </div>
  );
}

const METRIC_META = [
  { key: "views", label: "Views", icon: "eye" },
  { key: "likes", label: "Likes", icon: "heart" },
  { key: "shares", label: "Shares", icon: "share" },
  { key: "saves", label: "Saves", icon: "bookmark" },
];

function ViralityCard({ result, trend }) {
  const verdict = result.verdict || window.verdictOf(result.score);
  const top = window.topFactors(result.factors, 5);
  return (
    <div className="card virality-card">
      <div className="vc-l">
        <CircularScore score={result.score} tone={verdict.tone} />
        <div className={"verdict tone-" + verdict.tone}>
          <span className="verdict-emoji">{verdict.emoji}</span>
          <span className="verdict-label">{verdict.label}</span>
        </div>
        <div className="vc-phrase">{trend ? trend.phrase : ""}</div>
      </div>

      <div className="vc-r">
        <div className="metrics">
          {METRIC_META.map((m) => (
            <div className="metric" key={m.key}>
              <Icon name={m.icon} size={15} className="metric-icon" />
              <span className="metric-val">{window.fmtNum(result.metrics[m.key])}</span>
              <span className="metric-label">{m.label}</span>
            </div>
          ))}
        </div>

        <div className="factors">
          <div className="factors-head">Top contributing factors</div>
          {top.map((f) => (
            <div className="factor" key={f.key}>
              <span className="factor-label">{f.key}</span>
              <div className="bar bar-sm">
                <div
                  className="bar-fill"
                  style={{ width: Math.round(f.value * 100) + "%" }}
                />
              </div>
              <span className="factor-val">{Math.round(f.value * 100)}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function ViralitySection({ virality, trends }) {
  if (!virality || !virality.length) return null;
  return (
    <section className="section">
      <SectionHead icon="gauge" title="Virality Prediction" count={virality.length} />
      <div className="virality-grid">
        {virality.map((v, i) => (
          <ViralityCard key={i} result={v} trend={trends[i]} />
        ))}
      </div>
    </section>
  );
}

Object.assign(window, {
  TrendsSection,
  ScriptsSection,
  ViralitySection,
});
