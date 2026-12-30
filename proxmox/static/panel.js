'use strict';
const $=id=>document.getElementById(id);
const token=document.querySelector('meta[name=csrf]').content;
let timer, initialized=false, polling=false, disconnected=false;
const networkForm=$('networkForm');
function networkFields(){
  const enabled=$('enableDomain').checked;
  $('proxyFields').hidden=!enabled;
  for(const name of ['domain','proxy']) networkForm.elements.namedItem(name).disabled=!enabled;
  $('networkHint').textContent=enabled?'Ustawienia zaczną działać po zapisaniu.':'Po zapisaniu dostęp przez domenę zostanie wyłączony. Lista publiczna tego katalogu będzie niedostępna.';
}
function networkStatus(s, reset){
  $('networkState').textContent=s.domain?'LAN + HTTPS':'Tylko LAN';
  $('networkState').className='badge good';
  $('localURL').textContent='http://'+s.ip+':8080';
  $('lanCatalog').textContent=s.ip+':8787';
  $('addr-master').textContent=(s.domain?'https://'+s.domain:'http://'+s.ip+':8787')+'/v1/games';
  const publish=$('worldForm').elements.namedItem('public');
  publish.disabled=!s.domain;
  if(!s.domain)publish.checked=false;
  $('publicHelp').textContent=s.domain?'Domena katalogu • '+s.domain:'Aby publikować przez HTTPS, skonfiguruj dostęp w zakładce Sieć.';
  if(reset){
    $('enableDomain').disabled=false;
    $('enableDomain').checked=Boolean(s.domain);
    $('saveNetwork').disabled=false;
    for(const key of ['domain','proxy'])networkForm.elements.namedItem(key).value=s[key];
    networkFields();
  }
}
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
  if(!res.ok||data.error){
    const error=Error(data.error||'Usługa niedostępna');
    error.status=res.status;
    throw error;
  }
  return data;
}
const post=(path,form)=>call(path,form?new FormData(form):new URLSearchParams());
const states={active:'Działa',failed:'Błąd',inactive:'Zatrzymany',activating:'Uruchamianie',deactivating:'Zatrzymywanie'};
const size=n=> n>1073741824?(n/1073741824).toFixed(1)+' GB':Math.round(n/1048576)+' MB';
let releasePending=false, updateRunning=false, releaseAvailable=false;
let lastRun, watching=false, reloading=false;
function paintProgress(data){
  const failed=data.phase==='failed', rollback=data.phase==='rollback';
  const box=$('updateProgress'), bar=$('updateBar');
  box.hidden=false;
  box.classList.toggle('problem',failed||rollback);
  $('updateTitle').textContent=failed?'Błąd aktualizacji':rollback?'Przywracanie serwera':
    data.phase==='done'?'Aktualizacja zakończona':data.phase==='current'?'Serwer aktualny':'Aktualizacja serwera';
  $('updateStep').textContent=data.message;
  $('updatePercent').textContent=data.percent==null?'':data.percent+'%';
  bar.hidden=failed;
  if(data.percent==null)bar.removeAttribute('value');
  else bar.value=data.percent;
}
function beginUpdate(data){
  updateRunning=true;
  $('releaseState').textContent='Instalowanie…';
  $('releaseState').className='badge';
  $('releaseShortcut').textContent='Aktualizacja w toku';
  $('releaseShortcut').classList.remove('available');
  $('updateDot').hidden=true;
  installState();
  $('checkRelease').disabled=true;
  for(const button of document.querySelectorAll('button[data-unit]:not([data-action="logs"])'))button.disabled=true;
  paintProgress(data);
}
function finishUpdate(data){
  reloading=true;
  $('sync').textContent='Odświeżanie panelu…';
  installState();
  paintProgress(data);
  const tab=document.querySelector('nav .selected').dataset.tab;
  try{sessionStorage.setItem('kostkiUpdate',JSON.stringify({id:data.id,tab}))}catch{}
  setTimeout(()=>location.reload(),data.phase==='failed'?1800:850);
}
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function watchUpdate(previous){
  if(watching)return;
  watching=true;
  const since=Date.now();
  let failures=0;
  while(!reloading&&!disconnected){
    try{
      const response=await fetch('/update-progress',{cache:'no-store',signal:AbortSignal.timeout(6000)});
      if(response.status===401){reloading=true;location.reload();return}
      if(!response.ok)throw Error();
      const data=await response.json();
      failures=0;
      if(['running','rollback'].includes(data.phase)){
        paintProgress(data);
        $('sync').textContent='Aktualizacja w toku';
      }else if(['done','current','failed'].includes(data.phase)&&data.id!==previous){
        finishUpdate(data);
        return;
      }else if(Date.now()-since>20000){
        // A queued job may never start. Never claim success from a previous run.
        watching=false;
        updateRunning=false;
        $('checkRelease').disabled=releasePending;
        installState();
        paintProgress({phase:'failed',message:'Nie udało się potwierdzić aktualizacji. Sprawdź dziennik usługi.'});
        refresh();
        checkRelease();
        return;
      }
    }catch{
      failures++;
      $('sync').textContent='Ponawianie połączenia…';
      $('updateStep').textContent='Czekam na połączenie z panelem. Po restarcie postęp odświeży się automatycznie.';
    }
    await wait(failures?Math.min(1000*failures,8000):750);
  }
}
function observeUpdate(data){
  if(updateRunning||reloading||!data)return;
  const changed=lastRun!==undefined&&lastRun!==data.id;
  lastRun=data.id;
  if(['running','rollback'].includes(data.phase)){
    beginUpdate(data);
    watchUpdate(undefined);
  }else if(changed&&['done','failed'].includes(data.phase)){
    finishUpdate(data);
  }else if(!initialized){
    let result;
    try{
      result=JSON.parse(sessionStorage.getItem('kostkiUpdate'));
      sessionStorage.removeItem('kostkiUpdate');
    }catch{}
    if(result&&result.id===data.id){
      for(const tab of document.querySelectorAll('[data-tab]'))if(tab.dataset.tab===result.tab)tab.click();
      paintProgress(data);
      if(result.tab==='updates')$('updateProgress').scrollIntoView({block:'nearest'});
      setTimeout(()=>{if(!updateRunning)$('updateProgress').hidden=true},12000);
    }
  }
}
async function startUpdate(){
  if(updateRunning||reloading)return;
  if(!confirm('Zainstalować najnowszą podpisaną wersję? Panel uruchomi się ponownie.'+($('worldWarning').hidden?'':' Gracze zostaną rozłączeni.')))return;
  beginUpdate({message:'Uruchamiam aktualizator…'});
  $('updateProgress').scrollIntoView({block:'nearest'});
  try{
    const result=await post('/control/update/start');
    if(result)watchUpdate(result.previous);
  }catch(err){
    // If the connection dropped after the request, check the job instead of resubmitting it.
    if(err instanceof TypeError||err.status>=502){watchUpdate(lastRun);return}
    updateRunning=false;
    $('checkRelease').disabled=releasePending;
    installState();
    paintProgress({phase:'failed',message:err.message});
    refresh();
    checkRelease();
  }
}
function installState(){
  const button=$('installRelease');
  button.disabled=releasePending||updateRunning||reloading||!releaseAvailable;
  button.hidden=!releaseAvailable&&!updateRunning;
  button.textContent=updateRunning?'Instalowanie…':'Zainstaluj '+$('latestVersion').textContent;
}
function showRelease(data){
  const next=data.latest?'v'+data.latest:'—';
  const labels={available:'Dostępna aktualizacja',current:'Serwer aktualny',
    offline:'Brak połączenia',invalid:'Błąd weryfikacji',unsigned:'Brak klucza wydawcy',checking:'Sprawdzanie…'};
  const messages={
    offline:'Nie udało się połączyć z GitHubem. Sprawdź połączenie serwera i spróbuj ponownie.',
    invalid:'Nie udało się potwierdzić podpisu lub zawartości wydania. Instalacja jest zablokowana.',
    unsigned:'Dodaj klucz publiczny wydawcy w konsoli kontenera, aby sprawdzać aktualizacje.'
  };
  releaseAvailable=data.state==='available';
  $('releaseState').textContent=labels[data.state];
  $('releaseState').className='badge '+(releaseAvailable?'available':data.state==='current'?'good':'');
  $('version').textContent='v'+data.installed;
  $('latestVersion').textContent=next;
  $('latestVersion').classList.toggle('highlight',releaseAvailable);
  $('releaseShortcut').textContent=releaseAvailable?'Dostępna '+next+' →':labels[data.state];
  $('releaseShortcut').classList.toggle('available',releaseAvailable);
  $('updateDot').hidden=!releaseAvailable;
  $('releaseNotice').hidden=!messages[data.state];
  $('releaseNotice').textContent=messages[data.state]||'';
  $('checkedAt').textContent=data.checked?'Ostatnie sprawdzenie · '+new Date(data.checked*1000).toLocaleString('pl-PL',{dateStyle:'short',timeStyle:'short'}):'';
  $('releaseNotes').hidden=!data.latest;
  $('changesTitle').textContent='Zmiany w '+next;
  $('releaseLink').href='https://github.com/Kozik248/Kostki-Server/releases/tag/'+next;
  $('changesList').replaceChildren();
  for(const entry of data.changes.length?data.changes:['Wydawca nie dodał opisu zmian.']){
    const item=document.createElement('li');
    item.textContent=entry;
    $('changesList').append(item);
  }
  if(data.state==='checking')setTimeout(()=>checkRelease(),2200);
}
async function checkRelease(force=false){
  if(releasePending||disconnected||updateRunning||reloading)return;
  releasePending=true;
  const button=$('checkRelease');
  button.disabled=true;
  button.textContent='Sprawdzanie…';
  installState();
  try{
    const data=await (force?post('/release'):call('/release'));
    if(data&&!updateRunning)showRelease(data);
  }catch(e){
    if(updateRunning)return;
    showRelease({installed:$('version').textContent.slice(1),changes:[],state:'offline'});
    tell(e.message,true);
  }finally{
    releasePending=false;
    button.disabled=updateRunning;
    button.textContent='↻ Sprawdź teraz';
    installState();
  }
}
async function refresh(){
  if(polling||disconnected||updateRunning||reloading)return;
  polling=true;
  try{
    const s=await call('/status');
    $('host').textContent=location.host.toUpperCase();
    $('sync').textContent='Odczyt '+new Date().toLocaleTimeString('pl-PL');
    $('count').textContent=s.games.length;
    $('players').textContent=s.games.reduce((a,g)=>a+g.players,0);
    $('disk').textContent=size(s.disk[1]-s.disk[0]);
    $('ram').textContent=size(Object.values(s.services).reduce((a,v)=>a+(Number(v.MemoryCurrent)||0),0));
    $('addr-world').textContent=s.config.name+'  ·  UDP '+s.config.port+'  ·  '+(s.config.public?'HTTPS':'LAN');
    for(const unit of ['master','world']){
      const v=s.services[unit], state=v.ActiveState, tag=$('state-'+unit);
      tag.textContent=states[state]||'Brak danych';
      tag.className='badge '+(state==='active'?'good':state==='failed'?'bad':'');
      $('since-'+unit).textContent=unit==='world'&&!s.world_ready?'Brak plików gry':state==='active'?'Start  '+v.ActiveEnterTimestamp:'Ostatni wynik  '+(v.Result||'—');
    }
    observeUpdate(s.progress);
    $('worldWarning').hidden=s.services.world.ActiveState!=='active';
    installState();
    for(const b of document.querySelectorAll('button[data-unit]')){
      if(b.dataset.action==='logs')continue;
      const u=b.dataset.unit,state=s.services[u].ActiveState;
      if(u==='update')continue;
      b.disabled=updateRunning||(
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
      networkStatus(s,true);
      initialized=true;
    }else networkStatus(s,false);
  }catch(e){if(!updateRunning){$('sync').textContent='Brak połączenia';tell(e.message,true)}}
  finally{polling=false}
}
for(const form of document.forms){
  form.onsubmit=async e=>{
    e.preventDefault();
    try{
      if(form===networkForm){
        const body=new FormData(form);
        body.set('enabled',$('enableDomain').checked?'on':'off');
        if(location.protocol==='https:'&&!confirm('Zmiana dostępu może zakończyć tę sesję. Upewnij się, że masz dostęp lokalny. Zapisać?'))return;
        $('saveNetwork').disabled=true;
        $('networkResult').textContent='';
        try{
          const result=await call('/network',body);
          disconnected=result.reconnect;
          const note=result.restart?' Uruchom świat ponownie, aby zmienić katalog.':'';
          if(disconnected){
            $('networkResult').textContent='Zapisano. Zaloguj się ponownie w sieci lokalnej pod adresem '+result.local_url+'.'+note;
            $('sync').textContent='Sesja zakończona';
            $('enableDomain').disabled=true;
            return;
          }
          networkStatus({...result,ip:new URL(result.local_url).hostname},true);
          $('networkResult').textContent=(result.domain?'Zapisano domenę https://'+result.domain+'. Sprawdź przekierowanie w Nginxie.':'Zapisano. Panel jest dostępny w sieci lokalnej.')+note;
          await refresh();
        }finally{$('saveNetwork').disabled=disconnected}
        return;
      }
      await post({login:'/login',worldForm:'/settings',autoForm:'/automatic'}[form.id],form);
      if(form.id==='login'){location.reload();return}
      tell(form.id==='worldForm'?'Zapisano. Uruchom świat ponownie, aby zastosować zmiany.':'Zapisano ustawienia aktualizacji.');
      await refresh();
    }catch(err){tell(err.message,true)}
  }
}
if($('logout')){
  $('enableDomain').onchange=networkFields;
  $('logout').onclick=async()=>{await post('/logout');location.reload()};
  $('refresh').onclick=()=>{refresh();checkRelease(true)};
  $('checkRelease').onclick=()=>checkRelease(true);
  $('releaseShortcut').onclick=()=>{
    const tab=document.querySelector('[data-tab="updates"]');
    tab.click();
    tab.scrollIntoView({block:'nearest',inline:'nearest'});
    $('updates').scrollIntoView({block:'nearest'});
  };
  for(const tab of document.querySelectorAll('[data-tab]')){
    tab.onclick=()=>{for(const t of document.querySelectorAll('[data-tab]')){
      t.classList.toggle('selected',t===tab);$(t.dataset.tab).hidden=t!==tab;
    }};
  }
  for(const btn of document.querySelectorAll('[data-action]')){
    btn.onclick=async()=>{
      const {unit,action}=btn.dataset;
      if(['stop','restart'].includes(action)&&!confirm(unit==='world'?'Gracze zostaną rozłączeni. Postęp od ostatniego autozapisu może zniknąć. Kontynuować?':'Lista będzie chwilowo niedostępna. Kontynuować?'))return;
      if(unit==='update'&&action==='start')return startUpdate();
      btn.disabled=true;
      try{
        const result=await post('/control/'+unit+'/'+action);
        if(action==='logs')$('output').textContent=result.output||'Brak wpisów.';
        else {
          tell('Przekazano polecenie do usługi.');
          setTimeout(refresh,1000);
        }
      }catch(err){tell(err.message,true)}
      finally{
        btn.disabled=false;
      }
    };
  }
  checkRelease();
  setInterval(()=>{if(!document.hidden)checkRelease()},900000);
  document.addEventListener('visibilitychange',()=>{if(!document.hidden){refresh();checkRelease()}});
  refresh();setInterval(()=>{if(!document.hidden)refresh()},8000);
}
