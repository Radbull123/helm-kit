"""The one stylesheet of the pane (the design book): colours live only in the one dark token block; every rule below uses var(--token)."""

from __future__ import annotations

BOOK_STYLE = """
:root{color-scheme:dark;
--bg:#101012;--card:#19191c;--raised:#212125;--hover:#26262b;--line:#2b2b31;
--strong:#ececf0;--ink:#c6c7ce;--muted:#8a8c96;--faint:#5e6069;
--accent:#a093f5;--accent-bg:#27223f;--accent-solid:#5f50cf;--on-solid:#f4f4f8;--link:#a093f5;
--s-neutral:#8a8c96;--s-blue:#3572d4;--s-purple:#6a58d6;--s-red:#c2494d;--s-green:#2b8a59;--s-amber:#cfa046;
--t-blue:#1b2740;--t-purple:#27223f;--t-red:#3a2022;--t-green:#19301f;--t-amber:#322a17}

/* base */
*{box-sizing:border-box}html,body{height:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:14.5px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,sans-serif;-webkit-font-smoothing:antialiased}
a{color:var(--link);text-decoration:none}a:hover{text-decoration:underline}
:focus-visible{outline:2px solid var(--accent);outline-offset:1px;border-radius:4px}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px}
.muted{color:var(--muted)}.faint{color:var(--faint)}

/* top bar */
.top{height:46px;display:flex;align-items:center;gap:20px;padding:0 18px;border-bottom:1px solid var(--line);background:var(--bg);position:sticky;top:0;z-index:5}
.top b{white-space:nowrap}.top b a{color:var(--strong);font-size:15px}.top nav{display:flex;gap:4px;min-width:0;overflow-x:auto}
.top nav a{color:var(--muted);font-size:13.5px;white-space:nowrap;padding:4px 10px;border-radius:8px}.top nav a:hover{background:var(--hover);text-decoration:none}
.top nav a.cur{color:var(--strong);background:var(--raised);font-weight:600}
.count{font-size:11px;font-weight:700;background:var(--accent-solid);color:var(--on-solid);border-radius:999px;padding:1px 7px;margin-left:6px}
.top form{margin-left:auto}
.field{font:inherit;font-size:13px;padding:5px 12px;border:1px solid var(--line);border-radius:999px;background:var(--card);color:var(--ink);width:min(300px,34vw)}

/* buttons */
.btn{font:inherit;font-size:13px;font-weight:600;line-height:1.4;padding:6px 14px;border-radius:8px;border:1px solid var(--line);background:var(--raised);color:var(--ink);cursor:pointer;white-space:nowrap;display:inline-block}
.btn:hover{border-color:var(--faint);text-decoration:none}
.btn.primary{background:var(--accent-solid);border-color:var(--accent-solid);color:var(--on-solid)}
.btn.quiet{background:transparent;border-color:transparent;color:var(--muted);font-weight:500}.btn.quiet:hover{background:var(--hover)}
.btn[aria-disabled=true]{opacity:.35;pointer-events:none}
/* round tool buttons: sort, filter, one-click choices */
.tool{font-size:13px;padding:4px 12px;border-radius:999px;border:1px solid var(--line);color:var(--ink);white-space:nowrap;display:inline-flex;gap:6px;align-items:center}
.tool:hover{border-color:var(--faint);text-decoration:none}
.tool.on{background:var(--accent-bg);border-color:var(--accent-bg);color:var(--accent);font-weight:600}
.tool .n{color:var(--muted);font-weight:400}.tool.on .n{color:inherit;opacity:.75}
.toolbar{display:flex;flex-direction:column;gap:8px;margin-bottom:16px}
.tools{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.tools .lbl{font-size:11px;color:var(--faint);width:62px;text-transform:uppercase;letter-spacing:.06em;font-weight:600}

/* status pill, priority badge, label */
.pill{display:inline-flex;align-items:center;gap:6px;font-size:11px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;padding:2px 9px 2px 7px;border-radius:6px;line-height:18px;white-space:nowrap;background:var(--raised);color:var(--ink)}
.pill::before{content:"";width:9px;height:9px;border-radius:50%;border:2px solid currentColor;flex:none}
.pill.s-pending::before,.pill.s-open::before{border-style:dashed}
.pill.s-in_progress{background:var(--s-blue);color:var(--on-solid)}
.pill.s-blocked,.pill.s-failed,.pill.s-fail{background:var(--s-red);color:var(--on-solid)}
.pill.s-done,.pill.s-active,.pill.s-answered,.pill.s-pass,.pill.s-succeeded,.pill.s-closed{background:var(--t-green);color:var(--s-green)}
.pill.s-done::before,.pill.s-active::before,.pill.s-answered::before{background:currentColor}
.pill.s-pending-review{background:var(--s-purple);color:var(--on-solid)}
.pill.s-partial,.pill.s-requested{background:var(--t-amber);color:var(--s-amber)}
.pill.s-superseded,.pill.s-revoked,.pill.s-retired{color:var(--faint);text-decoration:line-through}
.pri{font-size:11px;font-weight:700;border-radius:5px;width:28px;text-align:center;line-height:19px;height:19px;display:inline-block;background:var(--raised);color:var(--muted);flex:none}
.pri.P0{background:var(--s-red);color:var(--on-solid)}.pri.P1{background:var(--t-red);color:var(--s-red)}.pri.P2{background:var(--t-amber);color:var(--s-amber)}
.label{font-size:12px;font-weight:600;padding:1px 9px;border-radius:6px;white-space:nowrap;background:var(--raised);color:var(--muted)}
.label.h-purple{background:var(--s-purple);color:var(--on-solid)}.label.h-green{background:var(--s-green);color:var(--on-solid)}.label.h-blue{background:var(--s-blue);color:var(--on-solid)}.label.h-red{background:var(--s-red);color:var(--on-solid)}

/* page, card, board */
.page{max-width:1500px;margin:0 auto;padding:18px 20px 48px}
.page h1{font-size:20px;margin:0 0 14px;color:var(--strong);font-weight:650}.page h1 .n{color:var(--muted);font-weight:400;margin-left:6px}
.page h2,.record h2{font-size:13px;margin:28px 0 10px;color:var(--muted);font-weight:600;text-transform:uppercase;letter-spacing:.06em}
.record h2 .n{color:var(--muted);font-weight:400;margin-left:6px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;display:flex;flex-direction:column;gap:9px}
.card .ct{font-size:15px;font-weight:600;color:var(--strong);line-height:1.35}.card .sub{color:var(--muted);font-size:13px;margin-top:-4px}
.card .kid{display:flex;gap:8px;align-items:center;font-size:11px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--faint)}.card .kid .pri{margin-left:auto}.card .kid .mono{text-transform:none;letter-spacing:0;font-weight:400}
.card .prop{flex-wrap:wrap}.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(290px,1fr));gap:14px}
.card .prop{display:flex;gap:8px;align-items:center;font-size:13px;color:var(--muted)}
.board{display:flex;gap:18px;align-items:flex-start;overflow-x:auto;padding-bottom:8px}
.col{flex:0 0 310px;display:flex;flex-direction:column;gap:10px}.col .ch{display:flex;gap:10px;align-items:center;padding:2px 2px 4px}.col .ch .n{color:var(--muted);font-size:14px}

/* table */
.tbl{background:var(--card);border:1px solid var(--line);border-radius:12px;overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:14px}th,td{text-align:left;padding:8px 12px;border-bottom:1px solid var(--line);vertical-align:top}
tr:last-child td{border-bottom:0}tbody tr:hover td{background:var(--hover)}
th{font-size:11px;color:var(--faint);text-transform:uppercase;letter-spacing:.06em;font-weight:600;white-space:nowrap}
th a{color:inherit}th.sorted a{color:var(--strong)}th .arrow{margin-left:4px}
td.id{white-space:nowrap}td.num{white-space:nowrap;color:var(--muted)}td.title{color:var(--strong)}

/* text sections and facts */
.sec h3{font-size:11px;letter-spacing:.06em;text-transform:uppercase;color:var(--faint);margin:20px 0 5px;font-weight:600}
.sec .body{white-space:pre-wrap;overflow-wrap:anywhere;max-width:76ch}
.facts{display:grid;grid-template-columns:max-content 1fr;gap:9px 16px;font-size:13.5px;margin:0}.facts dt{color:var(--muted)}.facts dd{margin:0;color:var(--ink);overflow-wrap:anywhere}
.item-title{font-size:21px;line-height:1.3;margin:0 0 10px;color:var(--strong);font-weight:650;text-wrap:balance}
.meta{display:flex;gap:8px;flex-wrap:wrap;align-items:center;font-size:13px;color:var(--muted)}

/* the reply: one one-click box for the recommendation, one box for the owner's own words */
.reply h3.you{font-size:14px;font-weight:650;color:var(--strong);margin:28px 0 0}
.box{margin-top:12px;border:1px solid var(--line);border-radius:12px;background:var(--card)}
.box .bh{display:flex;align-items:center;gap:10px;padding:10px 12px 10px 16px;border-bottom:1px solid var(--line)}
.box .bh .lbl{font-size:12px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;color:var(--accent)}.box .bh form{margin:0 0 0 auto}
.box .bb{padding:13px 16px;white-space:pre-wrap;overflow-wrap:anywhere;color:var(--strong)}
.box.own{padding:13px 16px}.box.own label{font-size:12px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;color:var(--muted);display:block;margin-bottom:8px}
.box.own textarea{display:block;width:100%;min-height:104px;resize:vertical;font:inherit;background:var(--bg);color:var(--strong);border:1px solid var(--line);border-radius:8px;padding:9px 11px}
.box.own textarea:focus{outline:2px solid var(--accent);outline-offset:-1px;border-color:transparent}
.acts{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:11px}
.hint{font-size:12.5px;color:var(--muted);margin:9px 2px 0;max-width:76ch}
.note{margin-top:14px;font-size:13px;color:var(--muted);border:1px dashed var(--line);border-radius:10px;padding:10px 14px}
details.tech{margin-top:18px;font-size:12px;color:var(--faint)}details.tech summary{cursor:pointer}

/* inbox: queue left, one item right */
.inbox{display:grid;grid-template-columns:minmax(330px,410px) minmax(0,1fr);height:calc(100% - 46px)}
.queue{border-right:1px solid var(--line);display:flex;flex-direction:column;min-height:0}
.qhead{padding:14px 16px 12px;border-bottom:1px solid var(--line);display:flex;flex-direction:column;gap:8px}
.qtitle{display:flex;align-items:center;gap:8px}.qtitle h1{font-size:16px;margin:0;font-weight:650;color:var(--strong)}.qtitle .n{color:var(--muted);font-weight:400}
.lock{margin-left:auto;display:flex;gap:6px;align-items:center;font-size:12px;color:var(--muted)}.lock form{margin:0}
.dot{width:8px;height:8px;border-radius:50%;background:var(--s-green);display:inline-block}
.qhead .tools .lbl{width:54px}.qhead .tool{font-size:12px;padding:2px 10px}
.rows{overflow:auto;flex:1;min-height:0}
a.row{display:grid;grid-template-columns:28px minmax(0,1fr);gap:2px 10px;padding:10px 16px 10px 14px;border-bottom:1px solid var(--line);border-left:2px solid transparent;color:inherit;scroll-margin-top:90px}
a.row:hover{background:var(--hover);text-decoration:none}a.row.sel{background:var(--accent-bg);border-left-color:var(--accent)}
.row .t{color:var(--strong);font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.row .m{grid-column:2;font-size:12px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.row .pri{margin-top:1px}
.detail{overflow:auto;min-height:0}
.pane{max-width:880px;margin:0 auto;padding:14px 32px 64px}
.dnav{display:flex;flex-wrap:wrap;gap:4px;align-items:center;font-size:12.5px;color:var(--muted);margin-bottom:18px}.dnav .pos{margin:0 8px}.dnav .rec{margin-left:auto}
.back{display:none}

/* record page: text left, facts right */
.record{display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:32px;align-items:start}
.rail{border:1px solid var(--line);border-radius:12px;background:var(--card);padding:16px;position:sticky;top:62px}
.foot{font-size:12px;color:var(--faint);padding:10px 20px}

@media (max-width:900px){
 .inbox{display:block;height:auto}.queue{border-right:0}.rows,.detail{overflow:visible}
 .pane{padding:12px 16px 40px}.back{display:inline-block}.top .field{display:none}
 .record{grid-template-columns:minmax(0,1fr)}.rail{position:static}.page{padding:14px 16px 40px}
}

/* additions of the build */
.dnav>*{white-space:nowrap}
.inbox .record{grid-template-columns:minmax(0,1fr)}.inbox .rail{position:static}
main{display:contents}
td.id a,.kid a,.wid{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px}
.qhead .lock{margin-left:0}.qnote{font-size:12px;color:var(--muted)}
.box.own label{font-size:inherit;font-weight:inherit;letter-spacing:normal;text-transform:none;color:inherit;margin-bottom:0}
.box.own label .lt{font-size:12px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;color:var(--muted);display:block;margin-bottom:8px}
.box .bh form,.box.own form{margin:0}
.rows .empty{padding:14px 16px}
.stack{display:flex;flex-direction:column;gap:14px}
.card .kid .kind{flex:none}
.tools form{margin:0;display:flex;gap:6px;align-items:center}
.swatch{display:flex;gap:10px;align-items:center}.swatch i{width:34px;height:34px;border-radius:8px;border:1px solid var(--line);display:block}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px}
.lead{max-width:76ch;margin:-6px 0 0}.rules{margin:0;padding-left:20px;max-width:80ch}
@media (max-width:900px){.inbox.opened .queue{display:none}.inbox.listing .detail{display:none}}
"""
TOKEN_GROUPS = (
    ("Ground and surfaces", ("bg", "card", "raised", "hover", "line")),
    ("Text", ("strong", "ink", "muted", "faint")),
    ("Accent", ("accent", "accent-bg", "accent-solid", "on-solid")),
    ("Status, solid", ("s-blue", "s-purple", "s-red", "s-green", "s-amber")),
    ("Status, tint", ("t-blue", "t-purple", "t-red", "t-green", "t-amber")),
)
SWATCH_STYLE = "".join(f".sw-{name}{{background:var(--{name})}}" for _, names in TOKEN_GROUPS for name in names)
DESIGN_STYLE = BOOK_STYLE + SWATCH_STYLE

