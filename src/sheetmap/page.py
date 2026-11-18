"""The standalone page: sheet images laid out in sections and grids, with optional review tools."""

import base64
from html import escape
import json

from sheetmap.layout import Grid, Slot, join


GENERATOR = '<meta name="generator" content="sheetmap">'

REVIEW_UI = """
<button id="open-summary" type="button" class="primary">Review summary (0)</button>
<dialog id="edit-dialog" aria-labelledby="edit-title">
<h2 id="edit-title">Review range</h2><div id="edit-context"></div>
<label for="new-range">Replacement cell or range, optional</label>
<input id="new-range" type="text" placeholder="For example: Analysis!F34:P36">
<label for="review-note">What should change?</label>
<textarea id="review-note" rows="3" placeholder="Describe the change, or add a reason for removal."></textarea>
<label class="scope" id="scope-option"><input id="wider-scope" type="checkbox"> <span id="scope-text"></span></label>
<p id="edit-error" role="alert"></p>
<div class="actions"><button id="save-remove" type="button" class="danger">Mark for removal</button>
<button id="save-change" type="button" class="primary">Save change</button>
<button id="clear-request" type="button">Undo request</button>
<button id="cancel-edit" type="button">Cancel</button></div>
</dialog>
<dialog id="summary-dialog" aria-labelledby="summary-title">
<h2 id="summary-title">Review summary</h2>
<p>Copy this text to pass the requests on. Nothing in the workbooks or their mappings has been changed.</p>
<textarea id="summary-text" readonly aria-label="Requested mapping changes"></textarea>
<p id="copy-status" role="status"></p>
<div class="actions"><button id="copy-summary" type="button" class="primary">Copy summary</button>
<button id="close-summary" type="button">Close</button></div>
</dialog>
"""

SCRIPT = r"""
const storageKey=__STORAGE_KEY__;
const $=id=>document.getElementById(id);
const buttons=[...document.querySelectorAll('.range-review')];
const fields=new Map(buttons.map(button=>{const field=JSON.parse(button.dataset.field);return[field.id,field]}));
const requests=new Map();
let storageAvailable=true;
try{
 const saved=JSON.parse(localStorage.getItem(storageKey)||'[]');
 if(Array.isArray(saved))for(const request of saved){
  const field=fields.get(request?.id);
  if(field&&request.current===field.current&&['remove','change'].includes(request.action)
   &&typeof request.note==='string'&&typeof request.replacement==='string'&&typeof request.widerScope==='boolean'){
   requests.set(field.id,{...field,action:request.action,note:request.note,replacement:request.replacement,
    widerScope:request.widerScope&&Boolean(field.scope)});
  }
 }
}catch{storageAvailable=false}
const edit=$('edit-dialog'), summaryDialog=$('summary-dialog'), replacement=$('new-range'), note=$('review-note');
const widerScope=$('wider-scope'), summary=$('summary-text');
let selected=null;
function context(field){
 return ['Map: '+field.map,...Object.entries(field.details).map(([name,value])=>name+': '+value),
  'Workbook: '+field.workbook,'Sheet: '+field.sheet,'Label: '+field.label,
  'Current: '+field.current+' ('+field.kind+')'];
}
function summaryText(){
 if(!requests.size)return 'No changes marked yet. Click a coloured label to add a request.';
 const blocks=[...requests.values()].map(request=>[
  ...context(request),
  ...(request.scope?['Scope: '+(request.widerScope?request.scope:'Only this map')]:[]),
  'Action: '+request.action.toUpperCase(),
  ...(request.action==='change'&&request.replacement?['Replacement: '+request.replacement]:[]),
  ...(request.note?['Note: '+request.note]:[])
 ].join('\n'));
 return 'Requested mapping changes ('+requests.size+')\n\n'+blocks.join('\n\n');
}
function update(){
 for(const button of buttons){
  const request=requests.get(JSON.parse(button.dataset.field).id);
  if(request)button.dataset.action=request.action;else delete button.dataset.action;
 }
 $('open-summary').textContent='Review summary ('+requests.size+')';
 summary.value=summaryText();
 $('copy-summary').disabled=!requests.size;
 try{localStorage.setItem(storageKey,JSON.stringify([...requests.values()]))}catch{storageAvailable=false}
 $('copy-status').textContent=storageAvailable?'Requests are saved in this browser.'
  :'Browser storage is unavailable. Copy the summary before refreshing or closing this page.';
}
for(const button of buttons)button.addEventListener('click',()=>{
 selected=JSON.parse(button.dataset.field);
 const request=requests.get(selected.id);
 $('edit-title').textContent=selected.label;
 $('edit-context').textContent=context(selected).join('\n');
 replacement.value=request?.replacement||'';note.value=request?.note||'';
 $('scope-option').hidden=!selected.scope;$('scope-text').textContent=selected.scope||'';
 widerScope.checked=request?.widerScope||false;
 $('clear-request').disabled=!request;
 $('edit-error').textContent='';edit.showModal();
});
function save(action){
 const value=replacement.value.trim(), explanation=note.value.trim();
 if(action==='change'&&!value&&!explanation){
  $('edit-error').textContent='Enter a replacement cell or range, or describe the change.';return;
 }
 requests.set(selected.id,{...selected,action,replacement:action==='change'?value:'',note:explanation,
  widerScope:Boolean(selected.scope)&&widerScope.checked});
 update();edit.close();
}
$('save-remove').addEventListener('click',()=>save('remove'));
$('save-change').addEventListener('click',()=>save('change'));
$('clear-request').addEventListener('click',()=>{requests.delete(selected.id);update();edit.close()});
$('cancel-edit').addEventListener('click',()=>edit.close());
$('open-summary').addEventListener('click',()=>{update();summaryDialog.showModal()});
$('close-summary').addEventListener('click',()=>summaryDialog.close());
$('copy-summary').addEventListener('click',async()=>{
 try{await navigator.clipboard.writeText(summary.value);$('copy-status').textContent='Copied to the clipboard.'}
 catch{
  summary.focus();summary.select();
  $('copy-status').textContent='Summary selected. Press Ctrl+C or Cmd+C to copy it.';
 }
});
update();
"""


STYLES = """
:root{--ink:#172033;--muted:#64748b;--line:#e2e8f0;--page:#f8fafc}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{padding:28px 32px 64px}
header{margin-bottom:28px}
h1{font-size:24px;line-height:1.25;margin:0}
h2{font-size:17px;line-height:1.3;margin:0}
.meta{color:var(--muted);margin:4px 0 0;font-size:14px}
.legend{display:flex;flex-wrap:wrap;gap:6px 16px;margin:12px 0 0;padding:0;list-style:none;font-size:13px;
color:var(--muted)}
.legend li{display:flex;align-items:center;gap:6px}
.swatch{width:12px;height:12px;border-radius:3px;border:2px solid;display:inline-block}
section{margin:0 0 40px}
section>h2{margin-bottom:14px}
.scroll{overflow-x:auto;padding-bottom:4px}
.gallery{display:flex;flex-wrap:wrap;gap:24px;align-items:flex-start}
.grid{display:grid;gap:24px;align-items:start}
.grid>*{min-width:0}
.column-head,.row-head{font-weight:600;font-size:14px;color:var(--ink)}
.column-head{align-self:end;padding:0 2px}
.row-head{padding:12px 2px 0;position:sticky;left:0}
.gap{border:1px dashed var(--line);border-radius:8px;padding:16px;color:var(--muted);font-size:13px;
text-align:center}
figure{margin:0;max-width:100%;justify-self:start;background:white;border:1px solid var(--line);border-radius:8px;
box-shadow:0 1px 2px #0f172a0d;overflow:hidden}
figcaption{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 10px;padding:10px 14px;
border-bottom:1px solid var(--line)}
figcaption strong{font-size:15px}figcaption span{color:var(--muted);font-size:13px}
.frame{overflow-x:auto}
.sheet-image{position:relative}
img{display:block;max-width:none}
.fit img{width:100%;height:auto}
.grid>.column-head{margin-bottom:-12px}
@media print{body{background:white}main{padding:0}figure{break-inside:avoid;box-shadow:none}.scroll{overflow:visible}}
"""

REVIEW_STYLES = """
.range-review{position:absolute;border:0;padding:0;background:transparent;cursor:pointer}
.range-review:hover,.range-review:focus-visible{outline:2px solid #172033;background:#ffffff33}
.range-review[data-action="remove"]{outline:2px solid #dc2626;background:#ef444433}
.range-review[data-action="remove"]:after{content:'';position:absolute;left:0;right:0;top:50%;
border-top:2px solid #b91c1c}
.range-review[data-action="change"]{outline:2px solid #d97706;background:#f59e0b33}
button{font:inherit;cursor:pointer;border:1px solid #cbd5e1;border-radius:5px;background:white;padding:8px 12px}
button.primary{background:#172033;color:white;border-color:#172033}
button.danger{color:#b91c1c;border-color:#fca5a5}
button:disabled{opacity:.45;cursor:default}
#open-summary{position:fixed;right:20px;bottom:20px;z-index:5;box-shadow:0 2px 12px #0002}
dialog{border:1px solid #cbd5e1;border-radius:9px;max-width:min(680px,90vw);width:640px;padding:24px;color:#172033}
dialog::backdrop{background:#17203366}dialog h2{margin:0 0 10px}dialog p{color:var(--muted)}
label{display:block;margin:16px 0 5px;font-size:13px}
input[type=text],textarea{width:100%;padding:9px;border:1px solid #cbd5e1;border-radius:4px;
font:13px ui-monospace,monospace}
textarea{resize:vertical}#summary-text{min-height:300px}
#edit-context{white-space:pre-wrap;font:12px ui-monospace,monospace;line-height:1.6;color:#475569;background:#f8fafc;
padding:12px}
.scope{display:flex;gap:8px;align-items:center}.scope[hidden]{display:none}
.actions{display:flex;flex-wrap:wrap;gap:9px;margin-top:18px}#edit-error,#copy-status{font-size:13px}
@media print{#open-summary,.range-review,dialog{display:none}}
"""


def render_page(title: str, grids: list[Grid], *, fit: bool, legend: dict[str, str], storage_key: str | None) -> str:
    """Build the page. ``storage_key`` turns on the review tools; ``None`` leaves the page without script."""
    figures = [slot.figure for grid in grids for row in grid.rows for slot in row if slot]
    maps = list(dict.fromkeys(figure.map_key for figure in figures))
    workbooks = list(dict.fromkeys(figure.workbook for figure in figures))
    if len(maps) == 1:
        meta = join(figures[0].subtitle, figures[0].workbook)
    else:
        meta = join(f"{len(maps)} maps", ", ".join(workbooks))
    # A single section named like the page needs no heading of its own.
    if len(grids) == 1 and grids[0].heading in (title, figures[0].map_name if len(maps) == 1 else None):
        grids[0].heading = None
    swatches = "".join(
        f'<li><span class="swatch" style="border-color:{colour};background:{colour}29"></span>{escape(kind)}</li>'
        for kind, colour in legend.items()
    )
    review = storage_key is not None
    script = f"<script>{SCRIPT.replace('__STORAGE_KEY__', json.dumps(storage_key))}</script>" if review else ""
    return (
        f'<!doctype html><html lang="en"><meta charset="utf-8">{GENERATOR}'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(title)}</title><style>{STYLES}{REVIEW_STYLES if review else ''}</style>"
        f'<main{' class="fit"' if fit else ""}><header><h1>{escape(title)}</h1><p class="meta">{escape(meta)}</p>'
        f'<ul class="legend" aria-label="Region kinds">{swatches}</ul></header>'
        f"{''.join(_section(grid, fit) for grid in grids)}</main>{REVIEW_UI if review else ''}{script}</html>\n"
    )


def _section(grid: Grid, fit: bool) -> str:
    heading = f"<h2>{escape(grid.heading)}</h2>" if grid.heading else ""
    if grid.flow:
        # Flowing images keep their full size; fit applies to grids, where columns set the width.
        body = '<div class="gallery">' + "".join(_figure(slot, False) for slot in grid.rows[0] if slot) + "</div>"
        return f"<section>{heading}{body}</section>"
    widths = grid.column_widths
    # Fitted columns share the window in proportion to their full widths, so every image scales alike.
    tracks = [f"minmax(0,{width}fr)" if fit else f"minmax({width}px,max-content)" for width in widths]
    if grid.row_headers is not None:
        tracks.insert(0, "max-content")
    cells = []
    if grid.column_headers is not None:
        if grid.row_headers is not None:
            cells.append("<div></div>")
        cells.extend(f'<div class="column-head">{escape(name)}</div>' for name in grid.column_headers)
    for index, row in enumerate(grid.rows):
        if grid.row_headers is not None:
            cells.append(f'<div class="row-head">{escape(grid.row_headers[index])}</div>')
        for column, slot in enumerate(row):
            if slot:
                cells.append(_figure(slot, fit, widths[column]))
            elif grid.gaps_say:
                cells.append(f'<div class="gap">{escape(grid.gaps_say)}</div>')
            else:
                cells.append("<div></div>")
    grid_html = f'<div class="grid" style="grid-template-columns:{" ".join(tracks)}">{"".join(cells)}</div>'
    return f'<section>{heading}<div class="scroll">{grid_html}</div></section>'


def _figure(slot: Slot, fit: bool, column_width: int = 0) -> str:
    figure = slot.figure
    notes = [_count(figure.regions, "region")]
    cut = [_count(figure.rows, "row")] * figure.rows_cut + [_count(figure.cols, "column")] * figure.cols_cut
    if cut:
        notes.append("preview of the first " + " and ".join(cut))
    caption = f"<strong>{escape(slot.caption)}</strong>" if slot.caption else ""
    encoded = base64.b64encode(figure.png).decode("ascii")
    alt = escape(f"{figure.sheet} with highlighted and labelled ranges", quote=True)
    # Review buttons are placed in percentages, so they stay on their labels when an image is scaled.
    if fit:
        figure_style = f' style="width:{figure.width / column_width * 100:.4f}%;max-width:{figure.width + 2}px"'
        size = "width:100%"
    else:
        figure_style, size = "", f"width:{figure.width}px"
    return (
        f"<figure{figure_style}><figcaption>{caption}<span>{escape(join(*notes))}</span></figcaption>"
        f'<div class="frame"><div class="sheet-image" style="{size}">'
        f'<img src="data:image/png;base64,{encoded}" width="{figure.width}" height="{figure.height}" alt="{alt}">'
        f"{''.join(figure.buttons)}</div></div></figure>"
    )


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" + ("" if number == 1 else "s")
