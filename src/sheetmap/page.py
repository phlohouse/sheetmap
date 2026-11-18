"""The standalone review page: embedded sheet images with clickable region labels."""

from html import escape
import json


GENERATOR = '<meta name="generator" content="sheetmap">'

STYLES = """
body{margin:24px;background:white;color:#172033;font:15px system-ui,sans-serif}
h1{font-size:26px;margin:0 0 8px}h2{font-size:21px;margin-bottom:6px}
p{color:#64748b;line-height:1.5}article{margin:42px 0 60px}
img{display:block;width:auto;height:auto;max-width:none}
.sheet-image{position:relative;border:1px solid #e2e8f0}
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
dialog::backdrop{background:#17203366}dialog h2{margin:0 0 10px}
label{display:block;margin:16px 0 5px;font-size:13px}
input[type=text],textarea{box-sizing:border-box;width:100%;padding:9px;border:1px solid #cbd5e1;border-radius:4px;
font:13px ui-monospace,monospace}
textarea{resize:vertical}#summary-text{min-height:300px}
#edit-context{white-space:pre-wrap;font:12px ui-monospace,monospace;line-height:1.6;color:#475569;background:#f8fafc;
padding:12px}
.scope{display:flex;gap:8px;align-items:center}.scope[hidden]{display:none}
.actions{display:flex;flex-wrap:wrap;gap:9px;margin-top:18px}#edit-error,#copy-status{font-size:13px}
@media print{#open-summary,.range-review,dialog{display:none}}
"""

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


def render_page(title: str, panels: list[str], storage_key: str) -> str:
    script = SCRIPT.replace("__STORAGE_KEY__", json.dumps(storage_key))
    return (
        f'<!doctype html><html lang="en"><meta charset="utf-8">{GENERATOR}'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(title)}</title><style>{STYLES}</style>"
        f"<main><h1>{escape(title)}</h1>{''.join(panels)}</main>{REVIEW_UI}<script>{script}</script></html>\n"
    )
