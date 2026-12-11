"""The app's stylesheet. Injected once per rerun as a style-only st.html block."""

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600&display=swap');

:root {
  --bg: #07080C;
  --surface: rgba(255,255,255,.035);
  --surface-2: rgba(255,255,255,.06);
  --border: rgba(255,255,255,.08);
  --border-strong: rgba(255,255,255,.14);
  --text: #E7E9EE;
  --muted: #8A90A2;
  --faint: #565C6E;
  --violet: #8B5CF6;
  --cyan: #22D3EE;
  --grad: linear-gradient(135deg,#8B5CF6 0%,#6366F1 45%,#22D3EE 100%);
  --green: #34D399; --amber: #FBBF24; --red: #F87171; --blue: #60A5FA;
  --radius: 18px;
  --mono: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace;
  --sans: 'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif;
}

/* ---------- canvas ---------- */
.stApp {
  font-family: var(--sans);
  background:
    radial-gradient(1100px 560px at 8% -12%, rgba(139,92,246,.20), transparent 60%),
    radial-gradient(900px 480px at 100% -5%, rgba(34,211,238,.10), transparent 60%),
    var(--bg);
}
.stApp p, .stApp label, .stApp input, .stApp textarea, .stApp button { font-family: var(--sans); }
header[data-testid="stHeader"] { background: transparent; }
[data-testid="stAppDeployButton"], footer { display: none !important; }
.block-container { max-width: 1180px; padding-top: 2.2rem; padding-bottom: 5rem; }
h1, h2, h3 { letter-spacing: -.02em; }

/* ---------- sidebar ---------- */
[data-testid="stSidebar"] {
  background: rgba(9,10,15,.82);
  border-right: 1px solid var(--border);
  backdrop-filter: blur(14px);
}

/* ---------- panels (st.container(key="panel_*")) ---------- */
[class*="st-key-panel"] {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 1.4rem 1.4rem 1.2rem;
  box-shadow: 0 1px 0 rgba(255,255,255,.04) inset, 0 30px 60px -40px rgba(0,0,0,.8);
}

/* ---------- inputs ---------- */
[data-baseweb="textarea"], [data-baseweb="input"], [data-baseweb="select"] > div {
  background: rgba(0,0,0,.35) !important;
  border: 1px solid var(--border) !important;
  border-radius: 12px !important;
  transition: border-color .15s, box-shadow .15s;
}
[data-baseweb="textarea"]:focus-within, [data-baseweb="input"]:focus-within {
  border-color: rgba(139,92,246,.7) !important;
  box-shadow: 0 0 0 4px rgba(139,92,246,.15);
}
.stTextArea textarea, .stTextInput input { background: transparent !important; font-size: .92rem; line-height: 1.55; }
.stTextArea textarea::placeholder, .stTextInput input::placeholder { color: var(--faint) !important; opacity: 1; }
[data-testid="stFileUploaderDropzone"] {
  background: rgba(0,0,0,.25);
  border: 1px dashed var(--border-strong);
  border-radius: 14px;
}
[data-testid="stWidgetLabel"] p { color: var(--muted); font-size: .8rem; font-weight: 500; }

/* ---------- buttons ---------- */
.stButton > button, .stDownloadButton > button, [data-testid="stFormSubmitButton"] > button {
  border-radius: 12px;
  border: 1px solid var(--border-strong);
  background: var(--surface-2);
  color: var(--text);
  font-weight: 600;
  padding: .65rem 1.2rem;
  transition: transform .12s ease, box-shadow .2s ease, border-color .2s;
}
.stButton > button:hover, .stDownloadButton > button:hover, [data-testid="stFormSubmitButton"] > button:hover {
  border-color: rgba(139,92,246,.6); color: #fff; transform: translateY(-1px);
}
button[kind="primary"], button[kind="primaryFormSubmit"],
[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"] {
  background: var(--grad) !important;
  border: none !important;
  color: #fff !important;
  box-shadow: 0 10px 32px -10px rgba(139,92,246,.75);
}
button[kind="primary"]:hover, button[kind="primaryFormSubmit"]:hover { box-shadow: 0 14px 40px -10px rgba(99,102,241,.9); }

/* ---------- tabs (role selectors survive Streamlit's markup changes) ---------- */
[role="tablist"] {
  gap: 4px; width: fit-content; border: 1px solid var(--border) !important;
  background: var(--surface); padding: 4px; border-radius: 14px;
}
[role="tablist"]::after, [role="tablist"] + div:empty, .react-aria-SelectionIndicator,
[data-baseweb="tab-highlight"], [data-baseweb="tab-border"] { display: none !important; }
[role="tab"] {
  border-radius: 10px; padding: 8px 16px !important; height: auto; margin: 0 !important;
  background: transparent; border: none !important; cursor: pointer; transition: background .15s;
}
[role="tab"] p { font-size: .86rem !important; font-weight: 500; color: var(--muted); }
[role="tab"]:hover p { color: var(--text); }
[role="tab"][aria-selected="true"] { background: var(--surface-2); box-shadow: 0 0 0 1px var(--border-strong) inset; }
[role="tab"][aria-selected="true"] p { color: #fff; }
[role="tabpanel"] { padding-top: 1.4rem; }

/* ---------- forms ---------- */
[data-testid="stForm"] {
  background: var(--surface); border: 1px solid var(--border);
  border-radius: var(--radius); padding: 1.5rem;
}

/* ================= custom components (ja-*) ================= */
.ja-eyebrow { font: 600 .72rem/1 var(--mono); letter-spacing: .14em; text-transform: uppercase; color: var(--muted); }
.ja-muted { color: var(--muted); }
.ja-mono { font-family: var(--mono); }

/* hero */
.ja-hero { margin: .4rem 0 2rem; }
.ja-hero .ja-pill {
  display: inline-flex; align-items: center; gap: .5rem;
  padding: .35rem .75rem; border-radius: 999px;
  border: 1px solid var(--border-strong); background: var(--surface);
  font: 500 .74rem var(--mono); color: var(--muted);
}
.ja-hero .ja-pill i { width: 6px; height: 6px; border-radius: 50%; background: var(--green); box-shadow: 0 0 10px var(--green); }
.ja-title {
  margin: 1rem 0 .6rem; font-size: clamp(2.2rem, 4.6vw, 3.4rem); font-weight: 800; line-height: 1.04; letter-spacing: -.035em;
  background: linear-gradient(180deg,#fff 0%,#C9CBD6 100%); -webkit-background-clip: text; background-clip: text; color: transparent;
}
.ja-title em { font-style: normal; background: var(--grad); -webkit-background-clip: text; background-clip: text; color: transparent; }
.ja-hero.is-compact { margin: 0 0 1.6rem; display: flex; align-items: center; justify-content: space-between; gap: 1rem; }
.ja-hero.is-compact .ja-title { margin: 0; font-size: 1.6rem; }
.ja-sub { max-width: 640px; color: var(--muted); font-size: 1.02rem; line-height: 1.6; }

/* section label */
.ja-label { display: flex; align-items: center; gap: .6rem; margin-bottom: .9rem; }
.ja-label b { font: 600 .7rem var(--mono); color: var(--violet); padding: .2rem .45rem; border-radius: 6px; background: rgba(139,92,246,.12); }
.ja-label span { font-weight: 600; font-size: .98rem; color: var(--text); }
.ja-hint { color: var(--faint); font-size: .78rem; margin-top: .4rem; }

/* generic card */
.ja-card {
  background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
  padding: 1.3rem 1.4rem; box-shadow: 0 1px 0 rgba(255,255,255,.04) inset;
}

/* pipeline */
.ja-run-head { display: flex; align-items: center; gap: .6rem; font-weight: 600; margin-bottom: 1.3rem; }
.ja-live { width: 8px; height: 8px; border-radius: 50%; background: var(--violet); box-shadow: 0 0 0 0 rgba(139,92,246,.7); animation: ja-pulse 1.4s infinite; }
.ja-live.is-idle { animation: none; background: var(--green); box-shadow: 0 0 10px var(--green); }
.ja-pipe { display: flex; align-items: flex-start; }
.ja-step { flex: 1; position: relative; text-align: center; }
.ja-step::before { content: ""; position: absolute; top: 9px; left: -50%; width: 100%; height: 2px; background: var(--border); }
.ja-step:first-child::before { display: none; }
.ja-step.is-done::before, .ja-step.is-active::before { background: linear-gradient(90deg,#8B5CF6,#22D3EE); }
.ja-dot {
  position: relative; z-index: 1; width: 20px; height: 20px; margin: 0 auto; border-radius: 50%;
  background: #0D0F15; border: 2px solid var(--border-strong);
}
.ja-step.is-done .ja-dot { background: var(--grad); border-color: transparent; }
.ja-step.is-done .ja-dot::after { content: "✓"; position: absolute; inset: 0; display: grid; place-items: center; font-size: 11px; font-weight: 800; color: #fff; }
.ja-step.is-active .ja-dot { border-color: var(--cyan); box-shadow: 0 0 0 6px rgba(34,211,238,.12), 0 0 18px rgba(34,211,238,.6); animation: ja-glow 1.4s ease-in-out infinite; }
.ja-step.is-skipped .ja-dot { border-style: dashed; opacity: .45; }
.ja-step-label { margin-top: .55rem; font: 500 .72rem var(--mono); color: var(--faint); letter-spacing: .02em; }
.ja-step.is-done .ja-step-label, .ja-step.is-active .ja-step-label { color: var(--text); }
.ja-step.is-skipped .ja-step-label { text-decoration: line-through; }
.ja-log { margin-top: 1.4rem; padding-top: 1rem; border-top: 1px solid var(--border); font: .8rem/1.9 var(--mono); }
.ja-log div { display: flex; gap: .9rem; color: var(--muted); animation: ja-in .3s ease both; }
.ja-log div:last-child { color: var(--text); }
.ja-log time { color: var(--faint); min-width: 3.6rem; }
.ja-log em { font-style: normal; color: var(--violet); min-width: 6.5rem; }
@keyframes ja-pulse { 0% { box-shadow: 0 0 0 0 rgba(139,92,246,.7); } 70% { box-shadow: 0 0 0 10px rgba(139,92,246,0); } 100% { box-shadow: 0 0 0 0 rgba(139,92,246,0); } }
@keyframes ja-glow { 50% { box-shadow: 0 0 0 9px rgba(34,211,238,.06), 0 0 26px rgba(34,211,238,.8); } }
@keyframes ja-in { from { opacity: 0; transform: translateY(4px); } to { opacity: 1; transform: none; } }

/* scorecard */
.ja-score { display: grid; grid-template-columns: 180px 1fr; gap: 2rem; align-items: center; }
.ja-ring { position: relative; width: 168px; height: 168px; }
.ja-ring::before {
  content: ""; position: absolute; inset: 0; border-radius: 50%;
  background: conic-gradient(var(--c) calc(var(--p) * 1%), rgba(255,255,255,.07) 0);
  -webkit-mask: radial-gradient(farthest-side, transparent calc(100% - 11px), #000 calc(100% - 10px));
          mask: radial-gradient(farthest-side, transparent calc(100% - 11px), #000 calc(100% - 10px));
}
.ja-ring::after { content: ""; position: absolute; inset: 14px; border-radius: 50%; box-shadow: 0 0 60px -10px var(--c); opacity: .45; }
.ja-ring-val { position: absolute; inset: 0; display: grid; place-content: center; text-align: center; }
.ja-ring-val strong { font: 700 2.6rem/1 var(--sans); letter-spacing: -.04em; color: #fff; }
.ja-ring-val strong small { font-size: 1.1rem; color: var(--muted); font-weight: 600; }
.ja-ring-val span { margin-top: .35rem; font: 500 .68rem var(--mono); letter-spacing: .14em; text-transform: uppercase; color: var(--muted); }
.ja-role { font-size: 1.7rem; font-weight: 700; letter-spacing: -.025em; color: #fff; margin: .45rem 0 .8rem; line-height: 1.2; }
.ja-verdict {
  display: inline-flex; align-items: center; gap: .5rem; padding: .4rem .85rem; border-radius: 999px;
  font-weight: 600; font-size: .86rem; color: var(--c);
  background: color-mix(in srgb, var(--c) 12%, transparent); border: 1px solid color-mix(in srgb, var(--c) 35%, transparent);
}
.ja-verdict::before { content: ""; width: 7px; height: 7px; border-radius: 50%; background: var(--c); box-shadow: 0 0 10px var(--c); }
.ja-stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: 1rem; margin-top: 1.4rem; }
.ja-stat .ja-eyebrow { font-size: .64rem; }
.ja-stat b { display: block; margin: .45rem 0 .5rem; font: 600 1.35rem var(--sans); color: #fff; }
.ja-bar { height: 5px; border-radius: 99px; background: rgba(255,255,255,.07); overflow: hidden; }
.ja-bar i { display: block; height: 100%; border-radius: 99px; background: var(--c, var(--grad)); }

/* chips */
.ja-chips { display: flex; flex-wrap: wrap; gap: .45rem; }
.ja-chip {
  display: inline-flex; align-items: center; padding: .28rem .65rem; border-radius: 8px;
  font: 500 .76rem var(--mono); color: var(--muted); background: var(--surface-2); border: 1px solid var(--border);
}
.ja-chip.is-red { color: #FCA5A5; background: rgba(248,113,113,.08); border-color: rgba(248,113,113,.25); }
.ja-chip.is-violet { color: #C4B5FD; background: rgba(139,92,246,.10); border-color: rgba(139,92,246,.28); }
.ja-chip.is-cyan { color: #A5F3FC; background: rgba(34,211,238,.08); border-color: rgba(34,211,238,.25); }
.ja-alert { border-color: rgba(248,113,113,.22); background: linear-gradient(180deg, rgba(248,113,113,.06), transparent); }
.ja-alert h4, .ja-card h4 { margin: 0 0 .25rem; font-size: .95rem; font-weight: 600; color: #fff; }
.ja-alert p, .ja-card > p { margin: 0 0 .9rem; color: var(--muted); font-size: .85rem; }

/* evidence */
.ja-summary { display: flex; gap: 1.6rem; margin-bottom: 1.1rem; font: 500 .8rem var(--mono); color: var(--muted); }
.ja-summary span::before { content: ""; display: inline-block; width: 8px; height: 8px; border-radius: 2px; margin-right: .5rem; background: var(--c); }
.ja-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .9rem; }
.ja-ev {
  position: relative; overflow: hidden; padding: 1.05rem 1.15rem 1rem 1.3rem;
  background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
  transition: border-color .2s, transform .2s;
}
.ja-ev:hover { border-color: var(--border-strong); transform: translateY(-1px); }
.ja-ev::before { content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 3px; background: var(--c); box-shadow: 0 0 14px var(--c); }
.ja-ev-top { display: flex; align-items: center; gap: .5rem; margin-bottom: .7rem; }
.ja-badge { font: 600 .68rem var(--mono); text-transform: uppercase; letter-spacing: .08em; color: var(--c); }
.ja-conf { margin-left: auto; display: flex; align-items: center; gap: .5rem; font: .7rem var(--mono); color: var(--faint); }
.ja-conf .ja-bar { width: 52px; }
.ja-ev-req { font-weight: 600; font-size: .93rem; line-height: 1.45; color: #fff; }
.ja-quote {
  margin: .75rem 0 0; padding: .6rem .8rem; border-radius: 10px;
  background: rgba(0,0,0,.3); border: 1px solid var(--border);
  font-size: .84rem; line-height: 1.55; color: #CFD3DE;
}
.ja-quote::before { content: "“"; color: var(--violet); font-weight: 700; margin-right: .15rem; }
.ja-none { margin-top: .7rem; font-size: .82rem; color: var(--faint); font-style: italic; }
.ja-reason { margin-top: .6rem; font-size: .8rem; line-height: 1.5; color: var(--muted); }

/* gap plan */
.ja-gap h4 { display: flex; align-items: center; gap: .6rem; }
.ja-kv { display: grid; grid-template-columns: 9rem 1fr; gap: .4rem 1rem; margin-top: .7rem; font-size: .86rem; line-height: 1.55; }
.ja-kv dt { margin: 0; padding: 0; font: 500 .7rem/1.9 var(--mono); text-transform: uppercase; letter-spacing: .08em; color: var(--faint); }
.ja-kv dd { margin: 0; color: #D5D8E2; }

/* letter */
.ja-paper {
  padding: 2.4rem 2.6rem; border-radius: 16px;
  background: linear-gradient(180deg, rgba(255,255,255,.055), rgba(255,255,255,.025));
  border: 1px solid var(--border-strong);
  font-size: .98rem; line-height: 1.8; color: #E4E6EC;
  box-shadow: 0 40px 80px -50px rgba(139,92,246,.45);
}
.ja-critic-score { display: flex; align-items: baseline; gap: .4rem; margin: .5rem 0 .2rem; }
.ja-critic-score b { font: 700 2.6rem/1 var(--sans); letter-spacing: -.04em; background: var(--grad); -webkit-background-clip: text; background-clip: text; color: transparent; }
.ja-critic-score span { color: var(--muted); font-weight: 600; }
.ja-dim { margin-top: .9rem; }
.ja-dim-head { display: flex; justify-content: space-between; font-size: .8rem; margin-bottom: .35rem; text-transform: capitalize; }
.ja-dim-head span:last-child { font-family: var(--mono); color: var(--muted); }
.ja-dim p { margin: .35rem 0 0; font-size: .74rem; color: var(--faint); line-height: 1.45; }
.ja-fixes { margin: 1rem 0 0; padding-left: 1rem; color: var(--muted); font-size: .8rem; line-height: 1.6; }

/* resume diff */
.ja-headline { font-size: 1.3rem; font-weight: 700; letter-spacing: -.02em; color: #fff; margin: .4rem 0 .6rem; }
.ja-diff { display: grid; grid-template-columns: 1fr 1fr; border: 1px solid var(--border); border-radius: 14px; overflow: hidden; margin-bottom: .7rem; }
.ja-diff > div { padding: .85rem 1rem; font-size: .85rem; line-height: 1.55; }
.ja-was { background: rgba(248,113,113,.04); color: var(--muted); border-right: 1px solid var(--border); }
.ja-now { background: rgba(52,211,153,.05); color: #E7F9F1; }
.ja-diff .ja-eyebrow { display: block; margin-bottom: .4rem; font-size: .62rem; }
.ja-was .ja-eyebrow { color: #F87171; }
.ja-now .ja-eyebrow { color: #34D399; }

/* timeline */
.ja-tl { list-style: none; margin: 0 !important; padding: 0 !important; position: relative; }
.ja-tl li { margin: 0 !important; }
.ja-tl::before { content: ""; position: absolute; left: 15px; top: 6px; bottom: 6px; width: 1px; background: linear-gradient(180deg, var(--violet), var(--cyan), transparent); }
.ja-tl li { position: relative; display: flex; gap: 1rem; padding: .45rem 0; font: .82rem/1.6 var(--mono); color: #CBD0DB; }
.ja-tl li b { flex: none; width: 31px; height: 22px; display: grid; place-items: center; border-radius: 7px; font-size: .66rem; color: var(--muted); background: #0D0F15; border: 1px solid var(--border-strong); z-index: 1; }

/* empty / error */
.ja-empty { padding: 2.4rem; text-align: center; color: var(--faint); border: 1px dashed var(--border-strong); border-radius: var(--radius); font-size: .9rem; }
.ja-error { border-color: rgba(248,113,113,.3); background: rgba(248,113,113,.06); color: #FECACA; }

/* sidebar bits */
.ja-side h5 { margin: 1.3rem 0 .6rem; font: 600 .66rem var(--mono); letter-spacing: .14em; text-transform: uppercase; color: var(--faint); }
.ja-side .ja-row { display: flex; justify-content: space-between; gap: .8rem; padding: .38rem 0; font-size: .8rem; border-bottom: 1px solid var(--border); }
.ja-side .ja-row span:first-child { color: var(--muted); }
.ja-side .ja-row span:last-child { font-family: var(--mono); color: var(--text); text-align: right; word-break: break-all; }
.ja-brand { display: flex; align-items: center; gap: .65rem; font-weight: 700; letter-spacing: -.01em; }
.ja-brand i { width: 28px; height: 28px; border-radius: 9px; background: var(--grad); box-shadow: 0 6px 20px -6px rgba(139,92,246,.9); }

@media (max-width: 900px) {
  .ja-grid, .ja-diff, .ja-stats { grid-template-columns: 1fr; }
  .ja-score { grid-template-columns: 1fr; justify-items: start; }
  .ja-step-label { font-size: .6rem; }
}
</style>
"""
