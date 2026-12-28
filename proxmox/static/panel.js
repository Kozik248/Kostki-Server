'use strict';
const $=id=>document.getElementById(id);
const token=document.querySelector('meta[name=csrf]').content;
let timer, initialized=false, polling=false;
function tell(msg, error=false){
  clearTimeout(timer);
  $('message').textContent=msg;
  $('message').classList.toggle('bad',error);
  $('message').hidden=false;
  timer=setTimeout(()=>$('message').hidden=true,6500);
}
async function call(url,body){
  const res=await fetch(url,body?{method:'POST',headers:{'X-CSRF-Token':token},body}: {});
  if(res.status===401){location.reload();return}
  const data=await res.json().catch(()=>({error:'Sprawdź połączenie lub zaloguj się ponownie.'}));
  if(!res.ok||data.error)throw Error(data.error||'Usługa niedostępna');
  return data;
}
const post=(path,form)=>call(path,form?new FormData(form):new URLSearchParams());
const states={active:'Działa',failed:'Błąd',inactive:'Zatrzymany',activating:'Uruchamianie',deactivating:'Zatrzymywanie'};
const size=n=> n>1073741824?(n/1073741824).toFixed(1)+' GB':Math.round(n/1048576)+' MB';
async function refresh(){
  if(polling)return;
  polling=true;
  try{
    const s=await call('/status');
    $('host').textContent=s.domain.toUpperCase();
    $('sync').textContent='Odczyt '+new Date().toLocaleTimeString('pl-PL');
    $('count').textContent=s.games.length;
    $('players').textContent=s.games.reduce((a,g)=>a+g.players,0);
    $('disk').textContent=size(s.disk[1]-s.disk[0]);
    $('ram').textContent=size(Object.values(s.services).reduce((a,v)=>a+(Number(v.MemoryCurrent)||0),0));
    $('network').textContent='Nginx '+s.proxy+' → '+s.ip+':8080   ·   LAN '+s.ip+':8787   ·   https://'+s.domain;
    $('addr-master').textContent='https://'+s.domain+'/v1/games';
    $('addr-world').textContent=s.config.name+'  ·  UDP '+s.config.port+'  ·  '+(s.config.public?'HTTPS':'LAN');
    for(const unit of ['master','world']){
      const v=s.services[unit], state=v.ActiveState, tag=$('state-'+unit);
      tag.textContent=states[state]||'Brak danych';
      tag.className='badge '+(state==='active'?'good':state==='failed'?'bad':'');
      $('since-'+unit).textContent=unit==='world'&&!s.world_ready?'Brak plików gry':state==='active'?'Start  '+v.ActiveEnterTimestamp:'Ostatni wynik  '+(v.Result||'—');
    }
    for(const b of document.querySelectorAll('button[data-unit]')){
      if(b.dataset.action==='logs')continue;
      const u=b.dataset.unit,state=s.services[u].ActiveState;
      b.disabled=u==='update'?(!s.signed||state==='activating'):(
        (u==='world'&&!s.world_ready)||['activating','deactivating'].includes(state)||
        (b.dataset.action==='start'?state==='active':state!=='active'));
    }
    $('games').replaceChildren();
    for(const g of s.games){
      const row=document.createElement('tr');
      for(const field of [g.name,g.kind,g.address+':'+g.port,g.players]){
        const cell=document.createElement('td');cell.textContent=field;row.append(cell);
      }
      $('games').append(row);
    }
    $('empty').textContent=s.unavailable.length?'Brak danych z listy '+s.unavailable.join(', '):s.games.length?'':'Czekam na pierwsze zgłoszenie gry.';
    $('version').textContent='v'+s.version;
    $('updateStatus').textContent=s.update;
    $('signing').textContent=s.signed?'Weryfikacja podpisu wydawcy jest aktywna.':'Aby włączyć aktualizacje, dodaj klucz publiczny wydawcy z konsoli.';
    $('autoForm').elements.auto.disabled=!s.signed;
    if(!initialized){
      for(const [key,val] of Object.entries(s.config)){
        const f=$('worldForm').elements.namedItem(key);
        if(f) {if(f.type==='checkbox')f.checked=val;else f.value=val}
      }
      $('autoForm').elements.auto.checked=s.auto;
      initialized=true;
    }
  }catch(e){$('sync').textContent='Brak połączenia';tell(e.message,true)}
  finally{polling=false}
}
for(const form of document.forms){
  form.onsubmit=async e=>{
    e.preventDefault();
    try{
      await post({login:'/login',worldForm:'/settings',autoForm:'/automatic'}[form.id],form);
      if(form.id==='login'){location.reload();return}
      tell(form.id==='worldForm'?'Zapisano. Uruchom świat ponownie, aby zastosować zmiany.':'Zapisano ustawienia aktualizacji.');
      await refresh();
    }catch(err){tell(err.message,true)}
  }
}
if($('logout')){
  $('logout').onclick=async()=>{await post('/logout');location.reload()};
  $('refresh').onclick=refresh;
  for(const tab of document.querySelectorAll('[data-tab]')){
    tab.onclick=()=>{for(const t of document.querySelectorAll('[data-tab]')){
      t.classList.toggle('selected',t===tab);$(t.dataset.tab).hidden=t!==tab;
    }};
  }
  for(const btn of document.querySelectorAll('[data-action]')){
    btn.onclick=async()=>{
      const {unit,action}=btn.dataset;
      if(['stop','restart'].includes(action)&&!confirm(unit==='world'?'Gracze zostaną rozłączeni. Postęp od ostatniego autozapisu może zniknąć. Kontynuować?':'Lista będzie chwilowo niedostępna. Kontynuować?'))return;
      btn.disabled=true;
      try{
        const result=await post('/control/'+unit+'/'+action);
        if(action==='logs')$('output').textContent=result.output||'Brak wpisów.';
        else {tell('Przekazano polecenie do usługi.');setTimeout(refresh,1000)}
      }catch(err){tell(err.message,true)}
      finally{btn.disabled=false}
    };
  }
  refresh();setInterval(()=>{if(!document.hidden)refresh()},8000);
}
