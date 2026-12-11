"""The app's stylesheet. Injected once per rerun as a style-only st.html block."""

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:opsz,wght@14..32,400..800&display=swap');

/* \\3C is '<': st.html's sanitizer drops any style block containing '<' plus a letter. */
@property --p { syntax: '\\3C number>'; inherits: false; initial-value: 0; }

:root {
  interpolate-size: allow-keywords;
  --bg: #050507;
  --stroke: rgba(255,255,255,.10);
  --stroke-hi: rgba(255,255,255,.18);
  --fill: rgba(255,255,255,.06);
  --fill-hi: rgba(255,255,255,.11);
  --text: #F5F5F7;
  --text-2: rgba(235,235,245,.62);
  --text-3: rgba(235,235,245,.34);
  --blue: #0A84FF; --green: #30D158; --orange: #FF9F0A; --red: #FF453A;
  --purple: #BF5AF2; --teal: #64D2FF; --indigo: #5E5CE6;
  --r-xl: 30px; --r-lg: 22px; --r-md: 16px;
  --ease: cubic-bezier(.22, 1, .36, 1);
  --font: -apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "Inter", system-ui, sans-serif;
  --serif: "New York", ui-serif, "Iowan Old Style", Charter, Georgia, serif;
  --mono: "SF Mono", ui-monospace, "JetBrains Mono", Menlo, Consolas, monospace;
}

/* ================= canvas ================= */
.stApp {
  isolation: isolate;
  font-family: var(--font);
  font-feature-settings: "cv11", "ss01", "ss03";
  -webkit-font-smoothing: antialiased;
  background:
    radial-gradient(900px 600px at 50% 115%, rgba(100,210,255,.10), transparent 70%),
    var(--bg);
}
.stApp p, .stApp label, .stApp input, .stApp textarea, .stApp button { font-family: var(--font); }
.stApp::before, .stApp::after {
  content: ""; position: fixed; z-index: 0; pointer-events: none; border-radius: 50%;
  filter: blur(100px);
}
.stApp::before {
  width: 760px; height: 760px; top: -320px; left: -200px; opacity: .55;
  background: radial-gradient(circle, var(--indigo), transparent 65%);
  animation: drift-a 26s ease-in-out infinite alternate;
}
.stApp::after {
  width: 680px; height: 680px; top: -260px; right: -220px; opacity: .40;
  background: radial-gradient(circle, var(--blue), transparent 62%);
  animation: drift-b 32s ease-in-out infinite alternate;
}
@keyframes drift-a { to { transform: translate(140px, 90px) scale(1.12); } }
@keyframes drift-b { to { transform: translate(-120px, 140px) scale(.92); } }

[data-testid="stAppViewContainer"] { position: relative; z-index: 1; background: transparent; }
[data-testid="stMain"], [data-testid="stHeader"] { background: transparent !important; }
[data-testid="stDecoration"], [data-testid="stAppDeployButton"], footer { display: none !important; }
.block-container { max-width: 1080px; padding-top: 2.4rem; padding-bottom: 6rem; }

/* ================= glass ================= */
[class*="st-key-panel"], [data-testid="stForm"], .ja-glass {
  position: relative;
  background: linear-gradient(180deg, rgba(255,255,255,.075), rgba(255,255,255,.028));
  -webkit-backdrop-filter: blur(40px) saturate(170%);
          backdrop-filter: blur(40px) saturate(170%);
  border: 1px solid var(--stroke) !important;
  border-radius: var(--r-xl) !important;
  box-shadow: inset 0 1px 0 rgba(255,255,255,.14), 0 40px 90px -50px rgba(0,0,0,.95);
}
/* specular rim: the "liquid glass" edge highlight */
[class*="st-key-panel"]::before, .ja-glass::before {
  content: ""; position: absolute; inset: -1px; border-radius: inherit; padding: 1px; pointer-events: none;
  background: linear-gradient(140deg, rgba(255,255,255,.38), rgba(255,255,255,0) 32%, rgba(255,255,255,0) 68%, rgba(255,255,255,.12));
  -webkit-mask: linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0);
  -webkit-mask-composite: xor; mask-composite: exclude;
}
[class*="st-key-panel"] { padding: 1.6rem 1.6rem 1.4rem; }
[data-testid="stForm"] { padding: 1.8rem 1.9rem !important; }
.ja-glass { padding: 1.8rem 2rem; }

/* ================= inputs ================= */
[data-baseweb="textarea"], [data-baseweb="input"], [data-baseweb="select"] > div {
  background: rgba(255,255,255,.045) !important;
  border: 1px solid transparent !important;
  border-radius: var(--r-md) !important;
  transition: background .35s var(--ease), border-color .35s var(--ease), box-shadow .35s var(--ease);
}
[data-baseweb="textarea"]:hover, [data-baseweb="input"]:hover { background: rgba(255,255,255,.06) !important; }
[data-baseweb="textarea"]:focus-within, [data-baseweb="input"]:focus-within {
  background: rgba(255,255,255,.07) !important;
  border-color: rgba(10,132,255,.65) !important;
  box-shadow: 0 0 0 4px rgba(10,132,255,.18);
}
.stTextArea textarea, .stTextInput input {
  background: transparent !important; color: var(--text); font-size: 15px; line-height: 1.6; letter-spacing: -.005em;
}
.stTextArea textarea::placeholder, .stTextInput input::placeholder { color: var(--text-3) !important; opacity: 1; }
[data-testid="stFileUploaderDropzone"] {
  background: rgba(255,255,255,.035); border: 1px dashed rgba(255,255,255,.16);
  border-radius: var(--r-md); transition: background .3s var(--ease), border-color .3s var(--ease);
}
[data-testid="stFileUploaderDropzone"]:hover { background: rgba(255,255,255,.06); border-color: rgba(10,132,255,.6); }
[data-testid="stFileUploaderDropzoneInstructions"] small { color: var(--text-3); }
[data-testid="stWidgetLabel"] p { color: var(--text-2); font-size: 13px; font-weight: 500; letter-spacing: -.005em; }

/* ================= buttons ================= */
.stButton > button, .stDownloadButton > button, [data-testid="stFormSubmitButton"] > button {
  min-height: 48px; padding: 0 1.6rem; border-radius: 999px;
  background: rgba(255,255,255,.08); border: 1px solid var(--stroke); color: var(--text);
  -webkit-backdrop-filter: blur(20px); backdrop-filter: blur(20px);
  transition: transform .5s var(--ease), background .3s var(--ease), box-shadow .5s var(--ease);
}
.stButton > button p, .stDownloadButton > button p, [data-testid="stFormSubmitButton"] > button p { font-weight: 600; font-size: 15px; letter-spacing: -.01em; }
.stButton > button:hover, .stDownloadButton > button:hover, [data-testid="stFormSubmitButton"] > button:hover {
  background: rgba(255,255,255,.14); border-color: var(--stroke-hi); color: #fff; transform: translateY(-1px) scale(1.015);
}
.stButton > button:active, [data-testid="stFormSubmitButton"] > button:active { transform: scale(.97); }
button[kind="primary"], button[kind="primaryFormSubmit"],
[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"] {
  background: #F5F5F7 !important; border: none !important; color: #000 !important;
  box-shadow: 0 12px 40px -12px rgba(255,255,255,.5), inset 0 -2px 0 rgba(0,0,0,.08);
}
button[kind="primary"] p, button[kind="primaryFormSubmit"] p { color: #000 !important; }
button[kind="primary"]:hover, button[kind="primaryFormSubmit"]:hover {
  background: #fff !important; box-shadow: 0 16px 56px -12px rgba(255,255,255,.65);
}

/* segmented control (st.segmented_control) */
[data-testid="stButtonGroup"] > div {
  gap: 2px !important; padding: 4px; border-radius: 999px; width: fit-content;
  background: rgba(255,255,255,.06); border: 1px solid var(--stroke);
}
[data-testid="stButtonGroup"] button {
  border: none !important; border-radius: 999px !important; min-height: 36px; padding: 0 1rem;
  background: transparent !important; color: var(--text-2) !important;
  transition: background .35s var(--ease), box-shadow .35s var(--ease), color .2s;
}
[data-testid="stButtonGroup"] button[kind$="Active"], [data-testid="stButtonGroup"] button[aria-checked="true"] {
  background: rgba(255,255,255,.16) !important; color: #fff !important;
  box-shadow: 0 2px 12px rgba(0,0,0,.35), inset 0 1px 0 rgba(255,255,255,.2);
}

/* ================= tabs as a segmented control ================= */
[data-testid="stTabs"] [role="tablist"], [role="tablist"] {
  gap: 2px; width: fit-content; margin: 0 auto; padding: 4px; border-radius: 999px;
  background: rgba(255,255,255,.06); border: 1px solid var(--stroke) !important;
  -webkit-backdrop-filter: blur(30px); backdrop-filter: blur(30px);
}
[role="tablist"]::after, .react-aria-SelectionIndicator,
[data-baseweb="tab-highlight"], [data-baseweb="tab-border"] { display: none !important; }
[role="tab"] {
  border: none !important; border-radius: 999px; padding: 8px 20px !important; margin: 0 !important;
  height: auto; background: transparent; cursor: pointer;
  transition: background .4s var(--ease), box-shadow .4s var(--ease);
}
[role="tab"] p { font-size: 14px !important; font-weight: 500; color: var(--text-2); transition: color .2s; }
[role="tab"]:hover p { color: var(--text); }
[role="tab"][aria-selected="true"] {
  background: rgba(255,255,255,.16);
  box-shadow: 0 2px 12px rgba(0,0,0,.4), inset 0 1px 0 rgba(255,255,255,.22);
}
[role="tab"][aria-selected="true"] p { color: #fff; }
[role="tabpanel"] { padding-top: 1.8rem; animation: rise .7s var(--ease) both; }

/* ================= misc widgets ================= */
[data-testid="stExpander"] details {
  border: 1px solid var(--stroke); border-radius: var(--r-md); background: rgba(255,255,255,.03);
}
[data-testid="stExpander"] summary p { font-size: 14px; color: var(--text-2); }
[data-testid="stSidebar"] {
  background: rgba(12,12,16,.72); border-right: 1px solid var(--stroke);
  -webkit-backdrop-filter: blur(40px) saturate(160%); backdrop-filter: blur(40px) saturate(160%);
}

/* ================= motion ================= */
.ja-rise { animation: rise .8s var(--ease) both; animation-delay: calc(var(--i, 0) * 80ms); }
@keyframes rise { from { opacity: 0; transform: translateY(16px) scale(.985); filter: blur(6px); } to { opacity: 1; transform: none; filter: none; } }
@keyframes grow { from { transform: scaleX(0); } }
@keyframes spin { to { transform: rotate(360deg); } }
@keyframes ring-fill { from { --p: 0; } to { --p: var(--target); } }
@keyframes breathe { 50% { transform: scale(1.06); opacity: .9; } }

/* ================= components (ja-*) ================= */
.ja-hero { text-align: center; margin: 3.2rem 0 2.8rem; }
.ja-hero-title {
  font-size: clamp(2.9rem, 6.8vw, 5.2rem); font-weight: 700; line-height: 1.02; letter-spacing: -.055em; color: var(--text);
}
.ja-hero-title span {
  background: linear-gradient(90deg, var(--purple), var(--blue) 50%, var(--teal));
  -webkit-background-clip: text; background-clip: text; color: transparent;
}
.ja-hero-sub { margin-top: 1.1rem; font-size: 19px; color: var(--text-2); letter-spacing: -.015em; }

.ja-bar-top { display: flex; align-items: center; justify-content: space-between; margin: 0 0 1.8rem; }
.ja-brand { display: inline-flex; align-items: center; gap: .6rem; font-weight: 600; font-size: 17px; letter-spacing: -.02em; color: var(--text); }
.ja-brand i {
  width: 22px; height: 22px; border-radius: 7px;
  background: conic-gradient(from 210deg, var(--purple), var(--blue), var(--teal), var(--purple));
  box-shadow: 0 4px 18px -4px rgba(10,132,255,.8);
}
.ja-pill {
  display: inline-flex; align-items: center; gap: .45rem; padding: .35rem .8rem; border-radius: 999px;
  font: 500 12px var(--mono); color: var(--text-3); background: var(--fill); border: 1px solid var(--stroke);
}
.ja-pill i { width: 6px; height: 6px; border-radius: 50%; background: var(--green); box-shadow: 0 0 8px var(--green); }

.ja-label { display: flex; align-items: center; gap: .7rem; margin-bottom: 1.1rem; font-size: 17px; font-weight: 600; letter-spacing: -.02em; color: var(--text); }
.ja-label b {
  display: grid; place-items: center; width: 26px; height: 26px; border-radius: 50%;
  font-size: 13px; font-weight: 600; color: var(--blue); background: rgba(10,132,255,.14);
}

/* progress orb */
.ja-run { display: flex; flex-direction: column; align-items: center; text-align: center; padding: 2.8rem 2rem 2.4rem; }
.ja-orb {
  position: relative; width: 76px; height: 76px; border-radius: 50%;
  background: conic-gradient(var(--purple), var(--blue), var(--teal), var(--green), var(--purple));
  animation: spin 2.8s linear infinite;
}
.ja-orb::before { content: ""; position: absolute; inset: -16px; border-radius: 50%; background: inherit; filter: blur(24px); opacity: .65; animation: breathe 2.4s ease-in-out infinite; }
.ja-orb::after { content: ""; position: absolute; inset: 5px; border-radius: 50%; background: radial-gradient(circle at 35% 30%, rgba(255,255,255,.22), #09090D 62%); }
.ja-orb.is-idle { animation: none; background: var(--green); }
.ja-orb.is-idle::before { animation: none; opacity: .35; }
.ja-run-stage { margin-top: 1.6rem; font-size: 24px; font-weight: 600; letter-spacing: -.03em; color: var(--text); }
.ja-run-msg { margin-top: .35rem; max-width: 34rem; font-size: 15px; color: var(--text-2); min-height: 1.4em; }
.ja-dots { display: flex; gap: 6px; margin-top: 1.6rem; }
.ja-dot { width: 7px; height: 7px; border-radius: 99px; background: rgba(255,255,255,.18); transition: width .6s var(--ease), background .4s; }
.ja-dot.is-done { background: rgba(255,255,255,.85); }
.ja-dot.is-active { width: 28px; background: linear-gradient(90deg, var(--blue), var(--teal)); box-shadow: 0 0 12px rgba(10,132,255,.7); }
.ja-dot.is-skipped { background: transparent; box-shadow: inset 0 0 0 1px rgba(255,255,255,.2); }
.ja-run-time { margin-top: 1rem; font: 500 12px var(--mono); color: var(--text-3); }

/* scorecard */
.ja-score { display: grid; grid-template-columns: auto 1fr 240px; gap: 2.4rem; align-items: center; }
.ja-ring { position: relative; width: 152px; height: 152px; }
.ja-ring::before {
  content: ""; position: absolute; inset: 0; border-radius: 50%;
  background: conic-gradient(var(--c) calc(var(--p) * 1%), rgba(255,255,255,.08) 0);
  -webkit-mask: radial-gradient(farthest-side, transparent calc(100% - 10px), #000 calc(100% - 9px));
          mask: radial-gradient(farthest-side, transparent calc(100% - 10px), #000 calc(100% - 9px));
  --p: var(--target);
  animation: ring-fill 1.6s var(--ease) .2s both;
}
.ja-ring::after { content: ""; position: absolute; inset: 18px; border-radius: 50%; box-shadow: 0 0 70px -12px var(--c); opacity: .55; }
.ja-ring-val { position: absolute; inset: 0; display: grid; place-content: center; text-align: center; }
.ja-ring-val b { font-size: 50px; font-weight: 700; line-height: 1; letter-spacing: -.05em; color: #fff; }
.ja-ring-val b small { font-size: 20px; font-weight: 600; color: var(--text-3); margin-left: 2px; }
.ja-ring-val span { margin-top: .3rem; font-size: 12px; font-weight: 500; color: var(--text-3); }
.ja-company { font-size: 14px; font-weight: 500; color: var(--text-2); }
.ja-role { margin: .25rem 0 .9rem; font-size: 30px; font-weight: 700; line-height: 1.15; letter-spacing: -.035em; color: #fff; }
.ja-verdict {
  display: inline-flex; align-items: center; gap: .45rem; padding: .4rem .9rem; border-radius: 999px;
  font-size: 14px; font-weight: 600; color: var(--c);
  background: color-mix(in srgb, var(--c) 14%, transparent);
  box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--c) 30%, transparent);
}
.ja-verdict::before { content: ""; width: 7px; height: 7px; border-radius: 50%; background: var(--c); box-shadow: 0 0 10px var(--c); }
.ja-meter + .ja-meter { margin-top: 1.1rem; }
.ja-meter-head { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: .45rem; font-size: 13px; color: var(--text-2); }
.ja-meter-head b { font-size: 17px; font-weight: 600; color: #fff; letter-spacing: -.02em; }
.ja-bar { height: 6px; border-radius: 99px; background: rgba(255,255,255,.08); overflow: hidden; }
.ja-bar i {
  display: block; height: 100%; border-radius: 99px; transform-origin: left;
  background: var(--c, linear-gradient(90deg, var(--blue), var(--teal)));
  animation: grow 1.4s var(--ease) .3s both;
}

/* gaps strip */
.ja-strip { display: flex; align-items: center; gap: .9rem; flex-wrap: wrap; padding: 1.1rem 1.4rem; }
.ja-strip-label { display: inline-flex; align-items: center; gap: .5rem; font-size: 14px; font-weight: 600; color: var(--text); }
.ja-strip-label::before { content: ""; width: 8px; height: 8px; border-radius: 50%; background: var(--red); box-shadow: 0 0 10px var(--red); }

/* chips */
.ja-chips { display: flex; flex-wrap: wrap; gap: .45rem; }
.ja-chip {
  display: inline-flex; align-items: center; padding: .38rem .85rem; border-radius: 999px;
  font-size: 13px; font-weight: 500; color: var(--text-2); background: var(--fill); box-shadow: inset 0 0 0 1px var(--stroke);
}
.ja-chip.is-red { color: #FF8A80; background: rgba(255,69,58,.12); box-shadow: inset 0 0 0 1px rgba(255,69,58,.28); }
.ja-chip.is-blue { color: #7CC0FF; background: rgba(10,132,255,.12); box-shadow: inset 0 0 0 1px rgba(10,132,255,.28); }
.ja-chip.is-purple { color: #DDA6FF; background: rgba(191,90,242,.12); box-shadow: inset 0 0 0 1px rgba(191,90,242,.28); }

/* evidence */
.ja-tiles { display: grid; grid-template-columns: repeat(3, 1fr); gap: .9rem; margin-bottom: 1rem; }
.ja-tile { padding: 1.3rem 1.5rem; }
.ja-tile b { display: block; font-size: 38px; font-weight: 700; line-height: 1; letter-spacing: -.05em; color: #fff; }
.ja-tile span { display: inline-flex; align-items: center; gap: .45rem; margin-top: .5rem; font-size: 13px; color: var(--text-2); }
.ja-tile span::before { content: ""; width: 7px; height: 7px; border-radius: 50%; background: var(--c); box-shadow: 0 0 10px var(--c); }
.ja-list { padding: .4rem 0; }
.ja-ev + .ja-ev { border-top: 1px solid rgba(255,255,255,.06); }
.ja-ev summary {
  display: flex; align-items: center; gap: .9rem; padding: 1.05rem 1.6rem; cursor: pointer; list-style: none;
  transition: background .3s var(--ease);
}
.ja-ev summary::-webkit-details-marker { display: none; }
.ja-ev summary:hover { background: rgba(255,255,255,.035); }
.ja-ev summary > i { flex: none; width: 9px; height: 9px; border-radius: 50%; background: var(--c); box-shadow: 0 0 10px var(--c); }
.ja-ev-req { flex: 1; font-size: 15px; font-weight: 500; letter-spacing: -.01em; color: var(--text); }
.ja-tag { font-size: 11px; font-weight: 600; letter-spacing: .02em; padding: .18rem .5rem; border-radius: 6px; color: var(--text-3); background: var(--fill); }
.ja-tag.is-must { color: #7CC0FF; background: rgba(10,132,255,.12); }
.ja-chev { width: 8px; height: 8px; margin-left: .3rem; border-right: 1.5px solid var(--text-3); border-bottom: 1.5px solid var(--text-3); transform: rotate(45deg) translateY(-2px); transition: transform .45s var(--ease); }
.ja-ev[open] .ja-chev { transform: rotate(225deg) translateY(-2px); }
.ja-ev::details-content { block-size: 0; overflow: hidden; transition: block-size .5s var(--ease), content-visibility .5s allow-discrete; }
.ja-ev[open]::details-content { block-size: auto; }
.ja-ev-body { padding: 0 1.6rem 1.2rem 3.2rem; }
.ja-quote {
  margin: 0; padding: .9rem 1.1rem; border-radius: 14px; background: rgba(255,255,255,.045);
  font-family: var(--serif); font-size: 15.5px; line-height: 1.6; color: #E9E9EE;
}
.ja-none { font-size: 14px; color: var(--text-3); }
.ja-ev-meta { display: flex; align-items: center; gap: .9rem; margin-top: .8rem; font-size: 13px; color: var(--text-3); }
.ja-ev-meta .ja-bar { width: 72px; height: 4px; }

/* gap plan */
.ja-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: .9rem; }
.ja-gap { padding: 1.5rem 1.6rem; }
.ja-gap h4 { margin: .7rem 0 .55rem; padding: 0; font-size: 18px; font-weight: 600; letter-spacing: -.025em; line-height: 1.3; color: #fff; }
.ja-gap p { margin: 0; font-size: 15px; line-height: 1.55; color: var(--text-2); }
.ja-gap p + p { margin-top: .7rem; color: var(--text-3); font-size: 14px; }
.ja-lede { font-size: 19px; line-height: 1.5; letter-spacing: -.02em; color: var(--text); margin: .9rem 0 0; }

/* letter */
.ja-paper { padding: 3rem 3.2rem; font-family: var(--serif); font-size: 17.5px; line-height: 1.75; color: #ECECF1; }
.ja-critic { text-align: left; }
.ja-critic-score { display: flex; align-items: baseline; gap: .35rem; margin: .4rem 0 .8rem; }
.ja-critic-score b {
  font-size: 56px; font-weight: 700; line-height: 1; letter-spacing: -.06em;
  background: linear-gradient(135deg, #fff, var(--teal)); -webkit-background-clip: text; background-clip: text; color: transparent;
}
.ja-critic-score span { font-size: 17px; font-weight: 600; color: var(--text-3); }
.ja-dim { margin-top: 1.1rem; }
.ja-dim .ja-meter-head { text-transform: capitalize; }
.ja-fixes { margin: 1.2rem 0 0; padding-left: 1.1rem; font-size: 13px; line-height: 1.6; color: var(--text-2); }
.ja-eyebrow { font-size: 13px; font-weight: 500; color: var(--text-3); }

/* tailored resume */
.ja-headline { margin: .4rem 0 .5rem; font-size: 26px; font-weight: 700; letter-spacing: -.035em; color: #fff; }
.ja-change { padding: 1.15rem 1.6rem; }
.ja-change + .ja-change { border-top: 1px solid rgba(255,255,255,.06); }
.ja-change s { display: block; font-size: 14px; color: var(--text-3); text-decoration-color: rgba(255,69,58,.6); }
.ja-change div { display: flex; gap: .7rem; align-items: baseline; margin-top: .35rem; font-size: 15.5px; line-height: 1.5; color: var(--text); }
.ja-change div::before { content: ""; flex: none; width: 7px; height: 7px; border-radius: 50%; background: var(--green); box-shadow: 0 0 8px var(--green); transform: translateY(-2px); }
.ja-section { margin-top: 1.6rem; }
.ja-section .ja-eyebrow { display: block; margin-bottom: .7rem; }

/* trace */
.ja-tl { margin: 0 !important; padding: .6rem 0 !important; list-style: none; }
.ja-tl li { display: flex; gap: 1rem; margin: 0 !important; padding: .7rem 1.6rem; font-size: 14px; line-height: 1.5; color: var(--text-2); }
.ja-tl li + li { border-top: 1px solid rgba(255,255,255,.05); }
.ja-tl li > span:first-child { flex: none; width: 1.6rem; font: 500 12px/1.9 var(--mono); color: var(--text-3); }
.ja-tl b { font-weight: 600; color: var(--text); }

/* states */
.ja-empty { padding: 3rem 2rem; text-align: center; font-size: 15px; color: var(--text-3); }
.ja-error { display: flex; align-items: center; gap: .8rem; padding: 1.1rem 1.4rem; font-size: 15px; color: #FFB4AE; }
.ja-error > i { flex: none; width: 8px; height: 8px; border-radius: 50%; background: var(--red); box-shadow: 0 0 10px var(--red); }

/* sidebar */
.ja-side h5 { margin: 1.6rem 0 .5rem; padding: 0; font-size: 12px; font-weight: 600; color: var(--text-3); }
.ja-side .ja-row { display: flex; justify-content: space-between; gap: .8rem; padding: .45rem 0; font-size: 13px; }
.ja-side .ja-row span:first-child { color: var(--text-2); }
.ja-side .ja-row span:last-child { font-family: var(--mono); font-size: 12px; color: var(--text); text-align: right; word-break: break-all; }

@media (max-width: 900px) {
  .ja-score { grid-template-columns: 1fr; justify-items: start; gap: 1.4rem; }
  .ja-score > :last-child { width: 100%; }
  .ja-grid, .ja-tiles { grid-template-columns: 1fr; }
  .ja-paper { padding: 2rem 1.6rem; }
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation: none !important; transition: none !important; }
}
</style>
"""
