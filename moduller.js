/* ==== Bölümler: özet, toplantı/eğitim, bilgi bankası, rehber, genel arama (arayuz.html içine gömülür) ==== */
const MOD={}, vurgu=r=>r.durum==='Yapıldı'?'s0':r.durum==='İptal'?'s2':'s1';
const bosluk=(b,m)=>`<div class="empty">${b}${m?`<br>${m}`:''}</div>`;
const kayit=(tablo,id)=>V[tablo].find(x=>x.id===id);
const disAc=u=>api('baglanti-ac',{adres:u}).catch(()=>{});
const uygun=(q,alan)=>{const h=norm(alan.join(' '));return q.every(w=>h.includes(w))};
const kelime=s=>norm(s).split(/\s+/).filter(Boolean);
async function silGeri(tablo,r,ad){
  await api('kayit-sil',{tablo,id:r.id});await yukle();
  toast(ad+' silindi.',async()=>{await api('kayit-geri',{tablo,veri:r});await yukle()});
}
// Kaydedilmemiş değişiklik varken Esc ile kapanmasın
function korumali(d,oku){
  let ilk='';d.ac=()=>{d.showModal();d.scrollTop=0;ilk=JSON.stringify(oku())};
  d.kapat=()=>{if(JSON.stringify(oku())===ilk||confirm('Kaydetmediğin değişiklikler var. Yine de kapatılsın mı?'))d.close()};
  d.addEventListener('cancel',e=>{e.preventDefault();d.kapat()});
}

/* ---- ek kutusu: toplantı ve bilgi kayıtlarında ---- */
function ekKutu(kutu,d,tur,kim){
  const ciz=()=>{const r=kim();kutu.innerHTML=r.id?`<b>Dosyalar ve ekran görüntüleri</b><div class="ekl">${V.ekler.filter(x=>x.tur===tur&&x.is_id===r.id).map(ekHtml).join('')}</div><button type="button" class="btn" data-eksec>Dosya ekle</button> <span class="ack">veya Ctrl+V ile yapıştır</span><input type="file" multiple hidden>`:'<span class="ack">Dosya eklemek için önce kaydet, sonra yeniden aç.</span>'};
  kutu.onclick=e=>{if(e.target.closest('[data-eksec]'))kutu.querySelector('input').click();else ekTik(e,ciz)};
  kutu.onchange=async e=>{const l=[...e.target.files];if(l.length)await ekYukle(l,tur,kim().id,ciz)};
  d.addEventListener('paste',e=>{const l=[...e.clipboardData.files];if(!l.length)return;e.preventDefault();if(!kim().id)return toast('Dosya eklemek için önce kaydet.');l.forEach(f=>{if(f.name==='image.png')f.yapistir=true});ekYukle(l,tur,kim().id,ciz)});
  d.addEventListener('drop',e=>{const l=[...e.dataTransfer.files];if(!l.length)return;e.preventDefault();if(!kim().id)return toast('Dosya eklemek için önce kaydet.');ekYukle(l,tur,kim().id,ciz)});
  return ciz;
}

/* ---- toplantı ve eğitim ---- */
let tp={};
const TUR={toplanti:{ad:'Toplantı',yeni:'Toplantı ekle',bos:'Henüz toplantı yok.',ip:'Notlarını, kararları ve kimin ne yapacağını yaz. Yapılacaklar kendiliğinden iş listene eklenir.'},egitim:{ad:'Eğitim',yeni:'Eğitim ekle',bos:'Henüz eğitim yok.',ip:'Verdiğin veya izlediğin eğitimleri katılımcıları ve bağlantılarıyla sakla. Mevcut eğitim listeni Excel\'den aktarabilirsin.'}};
function topSatir(t,tarihli=1){
  const n=t.katilimcilar.length,a=t.aksiyonlar.filter(x=>{const r=V.isler.find(i=>i.id===x.is_id);return r&&r.durum!==DUR[0]}).length;
  return `<div class="row">${tarihli?`<div class="dt">${kisa(t.tarih)}<br>${t.saat||GUN[dt(t.tarih).getDay()]}</div>`:`<div class="dt">${t.saat||'Gün içinde'}</div>`}<button class="tx" data-top="${t.id}" title="Aç">${esc(t.baslik)}<div class="mt">${[!tarihli&&TUR[t.tur].ad,t.firma,t.modul,t.yer,t.sure&&sure(t.sure),n&&n+' kişi',a&&a+' açık iş'].filter(Boolean).map(esc).join(' · ')}</div></button>${/^https?:\/\//.test(t.link)?`<button class="btn" data-dis="${esc(t.link)}" style="padding:2px 10px">Bağlantıyı aç</button>`:''}<span class="st ${vurgu(t)}">${t.durum}</span></div>`;
}
for(const [sf,tur] of [['top','toplanti'],['egt','egitim']]){
  const u=TUR[tur];
  $('#p-'+sf).innerHTML=`<div class="top"><h1>${tur==='egitim'?'Eğitimler':'Toplantılar'}</h1><span class="ack" data-say></span>${tur==='egitim'?'<button class="btn" data-aktar>Excel\'den aktar</button><input type="file" accept=".xlsx,.xlsm" hidden>':''}<button class="btn pri" data-yeni>${u.yeni}</button></div>
  <div class="filters"><input type="search" placeholder="Konu, firma, kişi, not veya karar ara" aria-label="Ara"><select aria-label="Durum"><option value="">Tüm durumlar</option><option>Planlandı</option><option>Yapıldı</option><option>İptal</option></select></div><div class="card" data-liste></div>`;
  const s=$('#p-'+sf),ara=s.querySelector('[type=search]'),dr=s.querySelector('select');
  const ciz=MOD[sf]=()=>{
    const q=kelime(ara.value),b=iso(new Date()),l=V.toplanti.filter(t=>t.tur===tur&&(!dr.value||t.durum===dr.value)&&uygun(q,[t.baslik,t.firma,t.modul,t.yer,t.gundem,t.notlar,t.kararlar,kisa(t.tarih),...t.katilimcilar.map(k=>k.ad),...t.aksiyonlar.map(a=>a.metin)]));
    const g=l.filter(t=>t.durum==='Planlandı').sort((x,y)=>(x.tarih+x.saat).localeCompare(y.tarih+y.saat)),e=l.filter(t=>t.durum!=='Planlandı');
    s.querySelector('[data-say]').textContent=l.length+' kayıt';
    s.querySelector('[data-liste]').innerHTML=g.map(t=>topSatir(t)).join('')+e.map(t=>topSatir(t)).join('')||bosluk(q.length||dr.value?'Aramaya uyan kayıt yok.':u.bos,q.length||dr.value?'':u.ip);
  };
  ara.oninput=dr.onchange=ciz;s.querySelector('[data-yeni]').onclick=()=>topAc({tur,tarih:iso(new Date()),durum:'Planlandı',katilimcilar:[],aksiyonlar:[]});
  if(tur==='egitim')aktarBagla(s,'toplanti','eğitim');
}
function aktarBagla(s,tablo,ad){
  const i=s.querySelector('input[type=file]');s.querySelector('[data-aktar]').onclick=()=>i.click();
  i.onchange=async()=>{const f=i.files[0];i.value='';if(!f)return;try{const j=await api('kayit-aktar?tablo='+tablo,f,true);await yukle();toast(`${j.yeni} ${ad} eklendi${j.atlanan?', '+j.atlanan+' tekrar atlandı':''}.`)}catch(_){}};
}
const dT=$('#dTop');
dT.innerHTML=`<h2></h2><form><label><span data-k></span><input name="baslik" required autocomplete="off"></label>
 <div class="grid"><label>Tarih<input type="date" name="tarih" required style="width:100%"></label><label>Saat<input type="time" name="saat"></label><label>Süre (dakika)<input type="number" name="sure" min="0" step="5"></label><label>Durum<select name="durum"><option>Planlandı</option><option>Yapıldı</option><option>İptal</option></select></label>
 <label>Firma<input name="firma" list="dlFirma" autocomplete="off"></label><label>Modül / ürün<input name="modul" list="dlEkran" autocomplete="off"></label><label>Yer<input name="yer" placeholder="Toplantı odası, Teams" autocomplete="off"></label><label><span data-y></span><input name="yoneten" list="dlKisi" autocomplete="off"></label>
 <label style="grid-column:1/-1">Bağlantı<input name="link" placeholder="https://" autocomplete="off"></label></div>
 <div class="tk"><b>Katılımcılar</b> <span class="ack">İşaretli olanlar katıldı</span><div class="kat" id="tKat"></div><div class="ekle2"><input id="tKisi" list="dlKisi" placeholder="Ad yaz, Enter'a bas. Birden çok kişiyi virgülle ayır" aria-label="Katılımcı ekle" autocomplete="off"><button type="button" class="btn" id="tKisiE">Ekle</button></div></div>
 <div class="grid" style="grid-template-columns:1fr 1fr"><label><span data-g></span><textarea name="gundem" rows="4"></textarea></label><label>Notlar<textarea name="notlar" rows="4"></textarea></label></div>
 <label style="margin-top:12px">Alınan kararlar (her satıra bir karar)<textarea name="kararlar" rows="3"></textarea></label>
 <div class="tk"><b>Yapılacaklar</b> <span class="ack">Kaydedince her biri iş listene eklenir</span><div id="tAks"></div><button type="button" class="btn" id="tAksE" style="margin-top:8px">Yapılacak ekle</button></div>
 <div class="tk" id="tEk"></div>
 <div class="foot"><button class="btn pri">Kaydet</button><button type="button" class="btn" data-x="kapat">Kapat</button><span style="margin-left:auto"></span><button type="button" class="btn" data-x="word">Word tutanağı</button><button type="button" class="btn" data-x="kopya">Özeti kopyala</button><button type="button" class="btn dan" data-x="sil">Sil</button></div></form>`;
const tF=dT.querySelector('form'),katHtml=k=>`<span class="chip2"><label><input type="checkbox" ${k.katildi?'checked':''}> <span>${esc(k.ad)}</span></label><button type="button" aria-label="${esc(k.ad)} kişisini çıkar">×</button></span>`;
const aksHtml=a=>{const r=V.isler.find(i=>i.id===a.is_id);return `<div class="aks" data-is="${a.is_id||0}"><input data-a="metin" value="${esc(a.metin)}" placeholder="Ne yapılacak?" aria-label="Yapılacak"><input data-a="kisi" list="dlKisi" value="${esc(a.kisi)}" placeholder="Sorumlu" aria-label="Sorumlu" autocomplete="off"><input type="date" data-a="termin" value="${esc(a.termin)}" aria-label="Termin"><span class="ack">${r?r.durum:a.is_id?'İş silinmiş':'Yeni'}</span><button type="button" class="btn dan" aria-label="Satırı çıkar">×</button></div>`};
const topOku=()=>({...Object.fromEntries(new FormData(tF)),tur:tp.tur,id:tp.id,katilimcilar:[...$('#tKat').children].map(x=>({ad:x.querySelector('label span').textContent,katildi:x.querySelector('input').checked?1:0})),
  aksiyonlar:[...$('#tAks').children].map(x=>({is_id:+x.dataset.is,...Object.fromEntries([...x.querySelectorAll('[data-a]')].map(i=>[i.dataset.a,i.value]))}))});
korumali(dT,topOku);const cizTEk=ekKutu($('#tEk'),dT,'toplanti',()=>tp);
function topAc(t){
  tp=t;const eg=t.tur==='egitim';dT.querySelector('h2').textContent=t.id?TUR[t.tur].ad:TUR[t.tur].yeni;dT.querySelector('[data-k]').textContent=eg?'Eğitimin adı':'Toplantı konusu';dT.querySelector('[data-y]').textContent=eg?'Eğitmen':'Yöneten';dT.querySelector('[data-g]').textContent=eg?'Konular':'Gündem';
  for(const k of ['baslik','tarih','saat','durum','firma','modul','yer','yoneten','link','gundem','notlar','kararlar'])tF.elements[k].value=t[k]||'';tF.elements.sure.value=t.sure||'';
  $('#tKat').innerHTML=t.katilimcilar.map(katHtml).join('');$('#tAks').innerHTML=t.aksiyonlar.map(aksHtml).join('');$('#tKisi').value='';cizTEk();
  dT.querySelectorAll('[data-x=word],[data-x=kopya],[data-x=sil]').forEach(b=>b.hidden=!t.id);dT.ac();
}
function kisiEkle(){const i=$('#tKisi'),var_=new Set(topOku().katilimcilar.map(k=>norm(k.ad)));i.value.split(/[,;\n]/).map(x=>x.trim()).filter(Boolean).forEach(ad=>{const a=bul('kisi',ad)||ad;if(!var_.has(norm(a))){var_.add(norm(a));$('#tKat').insertAdjacentHTML('beforeend',katHtml({ad:a,katildi:1}))}});i.value='';i.focus()}
$('#tKisiE').onclick=kisiEkle;$('#tKisi').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();kisiEkle()}};
$('#tKat').onclick=e=>{if(e.target.tagName==='BUTTON')e.target.parentNode.remove()};
$('#tAksE').onclick=()=>{$('#tAks').insertAdjacentHTML('beforeend',aksHtml({metin:'',kisi:'',termin:''}));$('#tAks').lastElementChild.querySelector('input').focus()};
$('#tAks').onclick=e=>{if(e.target.tagName==='BUTTON'){const r=e.target.parentNode;if(+r.dataset.is)toast('Satır tutanaktan çıkarıldı. İş, listende duruyor.');r.remove()}};
$('#tAks').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();$('#tAksE').click()}};
tF.onsubmit=async e=>{e.preventDefault();if($('#tKisi').value.trim())kisiEkle();const v=topOku(),y=v.aksiyonlar.filter(a=>!a.is_id&&a.metin.trim()).length;try{await api('kayit',{tablo:'toplanti',veri:v});dT.close();await yukle();toast(y?`Kaydedildi. ${y} yapılacak iş listene eklendi.`:'Kaydedildi.')}catch(_){}};
dT.onclick=async e=>{
  const x=e.target.dataset.x;if(!x)return;if(x==='kapat')return dT.kapat();
  if(x==='sil'){const r=tp;dT.close();return silGeri('toplanti',r,TUR[r.tur].ad)}
  if(x==='word'){try{const j=await api('belge',{ne:'toplanti',id:tp.id});toast(j.dosya+' kaydedildi, açılıyor.')}catch(_){}}
  if(x==='kopya'){const t=kayit('toplanti',tp.id),b=(a,m)=>m?`\n${a}:\n${m}\n`:'';
    const m=`${t.baslik}\n${tr(t.tarih,1)}${t.saat?', '+t.saat:''}${t.firma?'\n'+t.firma:''}\n`+b('Katılanlar',t.katilimcilar.filter(k=>k.katildi).map(k=>k.ad).join(', '))+b(t.tur==='egitim'?'Konular':'Gündem',t.gundem)+b('Notlar',t.notlar)+b('Alınan kararlar',t.kararlar.split('\n').filter(x=>x.trim()).map(x=>'- '+x.trim()).join('\n'))+b('Yapılacaklar',t.aksiyonlar.map(a=>`- ${a.metin}${a.kisi?' ('+a.kisi+')':''}${a.termin?', termin '+kisa(a.termin):''}`).join('\n'));
    try{await navigator.clipboard.writeText(m);toast('Özet kopyalandı. E-postana yapıştırabilirsin.')}catch(_){toast('Kopyalanamadı. Yeniden dene.')}}
};

/* ---- bilgi bankası ---- */
const BT={cozum:'Çözüm',sql:'SQL sorgusu',not:'Not'};let bSec=0,bl={};
const adimlar=s=>s.split('\n').map(x=>x.replace(/^\s*(\d{1,2}[.)]\s+|[-•*]\s+)/,'').trim()).filter(Boolean);
$('#p-bilgi').innerHTML=`<div class="top"><h1>Bilgi bankası</h1><button class="btn pri" id="bYeni">Bilgi ekle</button></div>
 <div class="filters"><input type="search" id="bAra" placeholder="Sorun, çözüm, ekran veya etiket ara" aria-label="Ara"><select id="bTur" aria-label="Tür"><option value="">Tüm türler</option><option value="cozum">Çözümler</option><option value="sql">SQL sorguları</option><option value="not">Notlar</option></select></div>
 <div class="iki"><div class="card" id="bList"></div><div class="card doc" id="bDet"></div></div>`;
MOD.bilgi=()=>{
  const q=kelime($('#bAra').value),l=V.bilgi.filter(b=>(!$('#bTur').value||b.tur===$('#bTur').value)&&uygun(q,[b.baslik,b.modul,b.etiket,b.sorun,b.icerik])).sort((a,b)=>b.yildiz-a.yildiz||b.kullanim-a.kullanim||a.baslik.localeCompare(b.baslik,'tr'));
  if(!l.some(b=>b.id===bSec))bSec=l[0]?l[0].id:0;
  $('#bList').innerHTML=l.map(b=>`<div class="row${b.id===bSec?' sec':''}"><button class="tx" data-bil="${b.id}">${b.yildiz?'★ ':''}${esc(b.baslik)}<div class="mt">${[BT[b.tur],b.modul,b.etiket].filter(Boolean).map(esc).join(' · ')}</div></button></div>`).join('')||bosluk(q.length?'Aramaya uyan bilgi yok.':'Henüz bilgi yok.');
  const b=kayit('bilgi',bSec);
  $('#bDet').innerHTML=b?`<div class="top" style="margin-bottom:6px"><h3 style="margin-right:auto">${esc(b.baslik)}</h3></div><div class="sub">${[BT[b.tur],b.modul,b.etiket,b.kullanim&&b.kullanim+' kez kullanıldı'].filter(Boolean).map(esc).join(' · ')}</div>
   <div class="foot"><button class="btn pri" data-b="kopya">Kopyala</button><button class="btn" data-b="duzen">Düzenle</button><button class="btn" data-b="yildiz">${b.yildiz?'Yıldızı kaldır':'Yıldızla'}</button><button class="btn" data-b="word">Word rehberi</button></div>
   ${b.sorun?`<h4>Sorun</h4><p class="pre">${esc(b.sorun)}</p>`:''}<h4>${b.tur==='cozum'?'Çözüm adımları':b.tur==='sql'?'Sorgu':'Açıklama'}</h4>${b.tur==='cozum'?`<ol>${adimlar(b.icerik).map(x=>`<li>${esc(x)}</li>`).join('')}</ol>`:b.tur==='sql'?`<pre class="sql">${esc(b.icerik)}</pre>`:`<p class="pre">${esc(b.icerik)}</p>`}
   <div class="ekl buyuk">${V.ekler.filter(x=>x.tur==='bilgi'&&x.is_id===b.id).map(ekHtml).join('')}</div>`:bosluk('Çözdüğün sorunları, ERP notlarını ve SQL sorgularını burada topla.','Günlük sayfasında yeni iş yazarken ilgili çözümler kendiliğinden önerilir. Kayıtlar şifrelenmez, bu yüzden parola yazma.');
};
$('#bAra').oninput=$('#bTur').onchange=()=>MOD.bilgi();
$('#bList').onclick=e=>{const b=e.target.closest('[data-bil]');if(b){bSec=+b.dataset.bil;MOD.bilgi()}};
$('#bDet').onclick=async e=>{
  const x=e.target.dataset.b,b=kayit('bilgi',bSec);if(e.target.closest('.ekl'))return ekTik(e,()=>MOD.bilgi());if(!x)return;
  if(x==='duzen')bilAc(b);
  if(x==='yildiz'){await api('kayit',{tablo:'bilgi',veri:{...b,yildiz:b.yildiz?0:1}});yukle()}
  if(x==='word'){try{const j=await api('belge',{ne:'bilgi',id:b.id});toast(j.dosya+' kaydedildi, açılıyor.')}catch(_){}}
  if(x==='kopya'){const p=b.tur==='sql'?[...new Set([...b.icerik.matchAll(/\{([^{}\n]{1,40})\}/g)].map(m=>m[1]))]:[];p.length?parAc(b,p):bilKopya(b,b.tur==='cozum'?adimlar(b.icerik).map((s,i)=>`${i+1}. ${s}`).join('\n'):b.icerik)}
};
async function bilKopya(b,m){try{await navigator.clipboard.writeText(m);toast('Kopyalandı.')}catch(_){return toast('Kopyalanamadı. Yeniden dene.')}await api('bilgi-kullan',{id:b.id});yukle()}
const dP=$('#dPar');let parB;
function parAc(b,p){parB=b;dP.innerHTML=`<h2>Sorgu alanlarını doldur</h2><form>${p.map(x=>`<label style="margin-bottom:10px">${esc(x)}<input name="${esc(x)}" autocomplete="off"></label>`).join('')}<div class="foot"><button class="btn pri">Doldur ve kopyala</button><button type="button" class="btn" data-kapat>Vazgeç</button></div></form>`;dP.showModal()}
dP.addEventListener('submit',e=>{e.preventDefault();const v=Object.fromEntries(new FormData(e.target));dP.close();bilKopya(parB,parB.icerik.replace(/\{([^{}\n]{1,40})\}/g,(t,k)=>k in v?v[k]:t))});
dP.onclick=e=>{if('kapat' in e.target.dataset)dP.close()};
const dB=$('#dBil');
dB.innerHTML=`<h2></h2><form><div class="seg" id="bilTur">${Object.entries(BT).map(([k,v])=>`<button type="button" data-v="${k}">${v}</button>`).join('')}</div>
 <label style="margin-top:12px">Başlık<input name="baslik" required autocomplete="off"></label><div class="grid" style="grid-template-columns:1fr 1fr"><label>Modül / ekran<input name="modul" list="dlEkran" autocomplete="off"></label><label>Etiketler<input name="etiket" placeholder="kdv, e-fatura" autocomplete="off"></label></div>
 <label style="margin-top:12px" data-s>Sorun<textarea name="sorun" rows="3"></textarea></label><label style="margin-top:12px"><span data-i></span><textarea name="icerik" rows="9" required></textarea></label><div class="tk" id="bEk"></div>
 <div class="foot"><button class="btn pri">Kaydet</button><button type="button" class="btn" data-x="kapat">Kapat</button><button type="button" class="btn dan" data-x="sil" style="margin-left:auto">Sil</button></div></form>`;
const bF=dB.querySelector('form'),bilOku=()=>({...bl,...Object.fromEntries(new FormData(bF)),tur:bl.tur});korumali(dB,bilOku);const cizBEk=ekKutu($('#bEk'),dB,'bilgi',()=>bl);
function bilTur(t){bl.tur=t;document.querySelectorAll('#bilTur button').forEach(b=>b.classList.toggle('on',b.dataset.v===t));dB.querySelector('[data-s]').hidden=t!=='cozum';dB.querySelector('[data-i]').textContent=t==='cozum'?'Çözüm adımları (her satıra bir adım)':t==='sql'?'Sorgu. Her seferinde değişen yerleri {Tarih} veya {Şirket kodu} gibi yaz, kopyalarken sorulur':'Açıklama';bF.elements.icerik.classList.toggle('sql',t==='sql')}
$('#bilTur').onclick=e=>{if(e.target.dataset.v)bilTur(e.target.dataset.v)};$('#bYeni').onclick=()=>bilAc({tur:$('#bTur').value||'cozum'});
function bilAc(b){bl={...b};dB.querySelector('h2').textContent=b.id?'Bilgiyi düzenle':'Bilgi ekle';for(const k of ['baslik','modul','etiket','sorun','icerik'])bF.elements[k].value=b[k]||'';bilTur(b.tur);dB.querySelector('[data-x=sil]').hidden=!b.id;cizBEk();dB.ac()}
bF.onsubmit=async e=>{e.preventDefault();try{const j=await api('kayit',{tablo:'bilgi',veri:bilOku()});bSec=j.id;dB.close();await yukle();toast('Bilgi kaydedildi.')}catch(_){}};
dB.onclick=e=>{const x=e.target.dataset.x;if(x==='kapat')dB.kapat();if(x==='sil'){const r=kayit('bilgi',bl.id);dB.close();silGeri('bilgi',r,'Bilgi')}};
// İşten bilgi oluşturma: takip notları çözüm adımlarının taslağı olur
function istenBilgi(r){$('#dlg').close();git('bilgi');bilAc({tur:'cozum',baslik:r.yapilan.split('\n')[0].slice(0,120),modul:r.ekran,sorun:r.yapilan,icerik:[r.aciklama,...V.takip.filter(t=>t.is_id===r.id).map(t=>t.metin)].filter(Boolean).join('\n')})}
function ilgiliBilgi(kel){return V.bilgi.map(b=>{const h=norm([b.baslik,b.modul,b.etiket,b.sorun].join(' '));return [kel.filter(w=>h.includes(w)).length,b]}).filter(x=>x[0]>=Math.min(2,kel.length)).sort((a,b)=>b[0]-a[0]).slice(0,2).map(x=>x[1])}
document.addEventListener('click',e=>{const b=e.target.closest('[data-bilgit]');if(b){bSec=+b.dataset.bilgit;$('#bAra').value='';$('#bTur').value='';git('bilgi')}});

/* ---- rehber ---- */
let rh={};
$('#p-rehber').innerHTML=`<div class="top"><h1>Rehber</h1><span class="ack" id="hSay"></span><button class="btn" id="hDol">İşlerdeki kişileri ekle</button><button class="btn" data-aktar>Excel'den aktar</button><input type="file" accept=".xlsx,.xlsm" hidden><button class="btn pri" id="hYeni">Kişi ekle</button></div>
 <div class="filters"><input type="search" id="hAra" placeholder="Ad, firma, birim veya telefon ara" aria-label="Ara"><select id="hFir" aria-label="Firma"></select></div><div class="card" id="hList"></div>`;
aktarBagla($('#p-rehber'),'rehber','kişi');
const firmalar=()=>{const m=new Map();[...V.rehber,...V.toplanti].forEach(r=>{if(r.firma&&!m.has(norm(r.firma)))m.set(norm(r.firma),r.firma)});return [...m].sort((a,b)=>a[1].localeCompare(b[1],'tr'))};
MOD.rehber=()=>{
  const f=$('#hFir'),v=f.value;f.innerHTML='<option value="">Tüm firmalar</option>'+firmalar().map(x=>`<option value="${esc(x[0])}">${esc(x[1])}</option>`).join('');f.value=firmalar().some(x=>x[0]===v)?v:'';
  const q=kelime($('#hAra').value),l=V.rehber.filter(r=>(!f.value||norm(r.firma)===f.value)&&uygun(q,[r.ad,r.firma,r.birim,r.unvan,r.telefon,r.eposta,r.notlar])).sort((a,b)=>a.ad.localeCompare(b.ad,'tr'));
  $('#hSay').textContent=l.length+' kişi';
  $('#hList').innerHTML=l.map(r=>{const i=V.isler.filter(x=>norm(x.kisi)===norm(r.ad)),a=i.filter(x=>x.durum!==DUR[0]).length;return `<div class="row"><button class="tx" data-reh="${r.id}" title="Düzenle">${esc(r.ad)}<div class="mt">${[r.unvan,r.birim,r.firma].filter(Boolean).map(esc).join(' · ')}</div></button>${r.telefon?`<button class="btn" data-kop="${esc(r.telefon)}" title="Telefonu kopyala" style="padding:2px 10px">${esc(r.telefon)}</button>`:''}${r.eposta?`<button class="btn" data-dis="mailto:${esc(r.eposta)}" title="E-posta yaz" style="padding:2px 10px">E-posta</button>`:''}${i.length?`<button class="btn" data-kisiler="${esc(norm(r.ad))}" style="padding:2px 10px">${i.length} iş${a?', '+a+' açık':''}</button>`:''}</div>`}).join('')||bosluk(q.length?'Aramaya uyan kişi yok.':'Rehber boş.',q.length?'':'"İşlerdeki kişileri ekle" ile kayıtlarındaki kişileri tek tıkla getirebilirsin.');
};
$('#hAra').oninput=$('#hFir').onchange=()=>MOD.rehber();
$('#hDol').onclick=async()=>{const j=await api('rehber-doldur',{});await yukle();toast(j.yeni?j.yeni+' kişi rehbere eklendi.':'Eklenecek yeni kişi yok.')};
$('#hList').onclick=async e=>{const r=e.target.closest('[data-reh]'),k=e.target.closest('[data-kop]'),i=e.target.closest('[data-kisiler]');
  if(r)rehAc(kayit('rehber',+r.dataset.reh));if(k)try{await navigator.clipboard.writeText(k.dataset.kop);toast('Telefon kopyalandı.')}catch(_){}
  if(i){filtreSil();$('#fKisi').value=i.dataset.kisiler;git('liste')}};
const dR=$('#dReh');
dR.innerHTML=`<h2></h2><form><div class="grid" style="grid-template-columns:1fr 1fr;margin-top:0"><label>Ad soyad<input name="ad" required autocomplete="off"></label><label>Unvan<input name="unvan" autocomplete="off"></label><label>Firma<input name="firma" list="dlFirma" autocomplete="off"></label><label>Birim<input name="birim" list="dlBirim" autocomplete="off"></label><label>Telefon<input name="telefon" type="tel" autocomplete="off"></label><label>E-posta<input name="eposta" type="email" autocomplete="off"></label></div>
 <label style="margin-top:12px">Notlar<textarea name="notlar" rows="3"></textarea></label><div class="foot"><button class="btn pri">Kaydet</button><button type="button" class="btn" data-x="kapat">Kapat</button><button type="button" class="btn dan" data-x="sil" style="margin-left:auto">Sil</button></div></form>`;
const hF=dR.querySelector('form'),rehOku=()=>({...Object.fromEntries(new FormData(hF)),id:rh.id});korumali(dR,rehOku);
function rehAc(r){rh=r;dR.querySelector('h2').textContent=r.id?'Kişiyi düzenle':'Kişi ekle';for(const k of ['ad','unvan','firma','birim','telefon','eposta','notlar'])hF.elements[k].value=r[k]||'';dR.querySelector('[data-x=sil]').hidden=!r.id;dR.ac()}
$('#hYeni').onclick=()=>rehAc({});
hF.onsubmit=async e=>{e.preventDefault();try{await api('kayit',{tablo:'rehber',veri:rehOku()});dR.close();await yukle();toast('Kişi kaydedildi.')}catch(_){}};
dR.onclick=e=>{const x=e.target.dataset.x;if(x==='kapat')dR.kapat();if(x==='sil'){const r=kayit('rehber',rh.id);dR.close();silGeri('rehber',r,'Kişi')}};

/* ---- özet ---- */
MOD.ozet=()=>{
  const b=iso(new Date()),s=ekle(b,7),ac=V.isler.filter(r=>r.durum!==DUR[0]),h=ekle(b,-hg(b)),bh=V.isler.filter(r=>r.tarih>=h&&r.tarih<=b).length;
  const top=V.toplanti.filter(t=>t.durum==='Planlandı'&&t.tarih>=b&&t.tarih<=s).sort((x,y)=>(x.tarih+x.saat).localeCompare(y.tarih+y.saat)),gec=V.toplanti.filter(t=>t.durum==='Planlandı'&&t.tarih<b);
  const ter=ac.filter(r=>r.termin&&r.termin<=s).sort(acikSira),yuk=ac.filter(r=>r.oncelik===1&&!ter.includes(r)).sort(acikSira),m={};ac.forEach(r=>{if(r.kisi){const k=norm(r.kisi);(m[k]=m[k]||{ad:r.kisi,k,adet:0}).adet++}});
  const kisi=Object.values(m).sort((x,y)=>y.adet-x.adet).slice(0,6),e=Math.max(1,...kisi.map(k=>k.adet)),bl=(a,l,c,g)=>`<div><h2>${a} ${g?`<button class="baglanti" data-git="${g}">Tümü</button>`:''}</h2><div class="card">${l.join('')||bosluk(c)}</div></div>`;
  $('#p-ozet').innerHTML=`<div class="top"><h1>${tr(b,1)}</h1><button class="btn" id="ozAra">Her yerde ara</button></div><div class="stats" style="margin-top:0"><div><b>${ac.length}</b><span>Açık iş</span></div><div><b>${ac.filter(gecik).length}</b><span>Termini geçen</span></div><div><b>${bh}</b><span>Bu hafta yazılan iş</span></div><div><b>${top.length}</b><span>7 gün içinde toplantı ve eğitim</span></div></div>
  ${gec.length?`<div class="note">${gec.length} toplantı veya eğitimin tarihi geçti ama hâlâ "Planlandı" görünüyor: ${gec.slice(0,4).map(t=>`<button data-top="${t.id}">${esc(t.baslik)}</button>`).join(', ')}</div>`:''}
  <div class="two">${bl('Yaklaşan toplantı ve eğitimler',top.slice(0,6).map(t=>topSatir(t)),'Önümüzdeki 7 günde planlı toplantı yok.','top')}${bl('Termini gelen işler',ter.slice(0,6).map(r=>satir(r,1)),'7 gün içinde termini dolan iş yok.','pano')}${yuk.length?bl('Yüksek öncelikli işler',yuk.slice(0,6).map(r=>satir(r,1)),'','pano'):''}<div><h2>Açık işler kimde?</h2><div class="card" style="padding:12px 16px">${kisi.map(k=>`<button class="bar" data-kisigit="${esc(k.k)}"><span>${esc(k.ad)}</span><i style="width:${k.adet/e*100}%"></i><em>${k.adet} iş</em></button>`).join('')||bosluk('Açık iş yok.')}</div></div></div>`;
};
$('#p-ozet').onclick=e=>{const g=e.target.closest('[data-git]'),k=e.target.closest('[data-kisigit]');if(g)git(g.dataset.git);if(e.target.id==='ozAra')araAc();if(k){filtreSil();$('#fKisi').value=k.dataset.kisigit;git('liste')}};

/* ---- her yerde ara ---- */
const dA=$('#dAra');dA.innerHTML='<form method="dialog"><input type="search" placeholder="İş, toplantı, çözüm veya kişi ara" aria-label="Her yerde ara" autocomplete="off"></form><div id="aSon"></div>';
const aI=dA.querySelector('input');function araAc(){if(document.querySelector('dialog[open]'))return;aI.value='';araCiz();dA.showModal();aI.focus()}
function araCiz(){
  const q=kelime(aI.value);if(!q.length){$('#aSon').innerHTML='<p class="ack">Bütün bölümlerde aynı anda arar. Yazmaya başla.</p>';return}
  const g=[['İşler',V.isler.filter(r=>uygun(q,[r.yapilan,r.birim,r.kisi,r.ekran,r.aciklama,...V.takip.filter(t=>t.is_id===r.id).map(t=>t.metin)])),r=>[r.yapilan,[kisa(r.tarih),r.birim,r.kisi,r.durum],'is',[r.aciklama,...V.takip.filter(t=>t.is_id===r.id).map(t=>t.metin)]]],
   ['Toplantı ve eğitimler',V.toplanti.filter(t=>uygun(q,[t.baslik,t.firma,t.modul,t.gundem,t.notlar,t.kararlar,...t.katilimcilar.map(k=>k.ad)])),t=>[t.baslik,[kisa(t.tarih),TUR[t.tur].ad,t.firma],'top',[t.notlar,t.kararlar,t.gundem]]],
   ['Bilgi bankası',V.bilgi.filter(b=>uygun(q,[b.baslik,b.modul,b.etiket,b.sorun,b.icerik])),b=>[b.baslik,[BT[b.tur],b.modul],'bil',[b.sorun,b.icerik]]],
   ['Rehber',V.rehber.filter(r=>uygun(q,[r.ad,r.firma,r.birim,r.telefon,r.eposta,r.notlar])),r=>[r.ad,[r.firma,r.birim,r.telefon],'reh']]];
  $('#aSon').innerHTML=g.filter(x=>x[1].length).map(([a,l,f])=>`<h2>${a} <span>${l.length}</span></h2>${l.slice(0,6).map(r=>{const [b,m,t,nt]=f(r),yn=(nt||[]).find(x=>yerler(x,aI.value).length),by=b.length>140?b.slice(0,140)+'…':b;return `<button class="benz" data-ara="${t}" data-i="${r.id}">${isaretle(by,yerler(by,aI.value))} <span>${m.filter(Boolean).map(esc).join(' · ')}</span>${yn?`<div class="alin">${alinti(yn,yerler(yn,aI.value))}</div>`:''}</button>`}).join('')}`).join('')||'<p class="ack">Sonuç yok.</p>';
}
aI.oninput=araCiz;dA.querySelector('form').onsubmit=e=>{e.preventDefault();const b=$('#aSon [data-ara]');if(b)b.click()};
$('#aSon').onclick=e=>{const b=e.target.closest('[data-ara]');if(!b)return;const i=+b.dataset.i,q=aI.value;dA.close();if(b.dataset.ara==='bil'){bSec=i;$('#bAra').value='';$('#bTur').value='';git('bilgi')}else kayitAc(b.dataset.ara,i,q)};
dA.onclick=e=>{if(e.target===dA)dA.close()};$('#araB').onclick=araAc;

document.addEventListener('click',e=>{const t=e.target.closest('[data-top]'),d=e.target.closest('[data-dis]');if(t)topAc(kayit('toplanti',+t.dataset.top));if(d)disAc(d.dataset.dis)});
// Öneri listeleri rehberi ve toplantı firmalarını da içersin
function modSecenek(){
  const ek=(dl,l)=>{const e=$(dl),v=new Set([...e.options].map(o=>norm(o.value)));l.forEach(x=>{if(x&&!v.has(norm(x))){v.add(norm(x));const o=document.createElement('option');o.value=x;e.append(o)}})};
  ek('#dlKisi',V.rehber.map(r=>r.ad));ek('#dlBirim',V.rehber.map(r=>r.birim));ek('#dlEkran',[...V.toplanti,...V.bilgi].map(r=>r.modul));$('#dlFirma').innerHTML=firmalar().map(x=>`<option value="${esc(x[1])}">`).join('');
  const p=t=>V.toplanti.filter(x=>x.tur===t).length||'';$('#nTop').textContent=p('toplanti');$('#nEgt').textContent=p('egitim');$('#nBil').textContent=V.bilgi.length||'';$('#nNot').textContent=tumNotlar().length||'';$('#nReh').textContent=V.rehber.length||'';
}
function cizGunTop(){const l=V.toplanti.filter(t=>t.tarih===gun&&t.durum!=='İptal').sort((a,b)=>a.saat.localeCompare(b.saat));$('#gunTop').hidden=!l.length;$('#gunTop').innerHTML=l.length?`<h2>Toplantı ve eğitimler</h2><div class="card">${l.map(t=>topSatir(t,0)).join('')}</div>`:''}

/* ==== Notların içinde arama ==== */
// Harf sayısını korur: bulunan konum, asıl metindeki konumla aynıdır
const duz=s=>String(s||'').split('').map(c=>{const k=c.toLocaleLowerCase('tr')[0]||c,i='ıçğöşüâîû'.indexOf(k);return /\s/.test(c)?' ':i<0?k:'icgosuaiu'[i]}).join('');
// Önce yazılan ifadenin tamamını, yoksa kelimelerini tek tek arar
function yerler(m,q){
  const h=duz(m),f=duz(q).trim().replace(/ +/g,' '),b=(l)=>{const o=[];for(const w of l)for(let p=h.indexOf(w);p>=0;p=h.indexOf(w,p+w.length))o.push([p,p+w.length]);return o.sort((x,y)=>x[0]-y[0])};
  if(!f)return [];const t=b([f]);if(t.length||!f.includes(' '))return t;
  const o=[];for(const x of b([...new Set(f.split(' '))])){const s=o[o.length-1];if(s&&x[0]<s[1])s[1]=Math.max(s[1],x[1]);else o.push(x)}return o;
}
function isaretle(m,y){let o='',s=0;for(const [a,b] of y){o+=esc(m.slice(s,a))+'<mark>'+esc(m.slice(a,b))+'</mark>';s=b}return o+esc(m.slice(s))}
function alinti(m,y,a=45,u=150){
  const b=Math.max(0,(y[0]?y[0][0]:0)-a),s=Math.min(m.length,b+u);
  return (b?'…':'')+isaretle(m.slice(b,s),y.filter(x=>x[0]>=b&&x[1]<=s).map(x=>[x[0]-b,x[1]-b]))+(s<m.length?'…':'');
}

/* ---- Notlar sayfası: bütün bölümlerdeki yazılar ---- */
const NT={is:'İş notları',takip:'Takip notları',toplanti:'Toplantı ve eğitim notları',bilgi:'Bilgi bankası'};
function tumNotlar(){
  const l=[],e=(t,id,ac,tarih,baslik,alan,metin)=>{if(String(metin||'').trim())l.push({t,id,ac,tarih,baslik,alan,metin:String(metin).trim()})};
  const is=new Map(V.isler.map(r=>[r.id,r]));
  V.isler.forEach(r=>e('is',r.id,'is',r.tarih,r.yapilan,'Not',r.aciklama));
  V.takip.forEach(t=>{const r=is.get(t.is_id);if(r)e('takip',r.id,'is',t.tarih,r.yapilan,'Takip notu',t.metin)});
  V.toplanti.forEach(t=>{const eg=t.tur==='egitim';e('toplanti',t.id,'top',t.tarih,t.baslik,eg?'Konular':'Gündem',t.gundem);e('toplanti',t.id,'top',t.tarih,t.baslik,'Notlar',t.notlar);e('toplanti',t.id,'top',t.tarih,t.baslik,'Alınan kararlar',t.kararlar)});
  V.bilgi.forEach(b=>{const g=(b.guncelleme||'').slice(0,10);e('bilgi',b.id,'bil',g,b.baslik,'Sorun',b.sorun);e('bilgi',b.id,'bil',g,b.baslik,b.tur==='cozum'?'Çözüm adımları':b.tur==='sql'?'Sorgu':'Açıklama',b.icerik)});
  return l.sort((a,b)=>b.tarih.localeCompare(a.tarih));
}
$('#p-not').innerHTML=`<div class="top"><h1>Notlar</h1><span class="ack" id="noSay" role="status"></span></div>
 <div class="filters"><input type="search" id="noAra" class="buyukAra" placeholder="Notların içinde ara" aria-label="Notların içinde ara" autocomplete="off"><select id="noTur" aria-label="Not türü"><option value="">Tüm notlar</option>${Object.entries(NT).map(([k,v])=>`<option value="${k}">${v}</option>`).join('')}</select></div><div class="card" id="noList"></div><p style="text-align:center"><button class="btn" id="noDaha" hidden>Daha fazla göster</button></p>`;
let noLim=60;
MOD.not=()=>{
  const ham=$('#noAra').value,q=duz(ham).split(' ').filter(Boolean),tum=tumNotlar(),l=tum.filter(n=>{if($('#noTur').value&&n.t!==$('#noTur').value)return false;const h=duz(n.baslik+' '+n.metin);return q.every(w=>h.includes(w))});
  $('#noSay').textContent=q.length?l.length+' sonuç':l.length+' not';
  $('#noList').innerHTML=l.slice(0,noLim).map(n=>`<div class="row"><div class="dt">${n.tarih?kisa(n.tarih):''}<br>${esc(n.alan)}</div><button class="tx" data-nota="${n.ac}" data-i="${n.id}" title="Aç"><b>${isaretle(n.baslik.slice(0,160),yerler(n.baslik.slice(0,160),ham))}</b><div class="alin">${alinti(n.metin,yerler(n.metin,ham),60,260)}</div></button></div>`).join('')
    ||(tum.length?bosluk('Aramaya uyan not yok.'):bosluk('Henüz not yok.','Bir işe not veya takip notu ekleyince, toplantı ya da bilgi bankasına yazınca hepsi burada toplanır.'));
  $('#noDaha').hidden=l.length<=noLim;
};
$('#noAra').oninput=$('#noTur').onchange=()=>{noLim=60;MOD.not()};$('#noDaha').onclick=()=>{noLim+=100;MOD.not()};
$('#noList').onclick=e=>{const b=e.target.closest('[data-nota]');if(!b)return;const q=$('#noAra').value,i=+b.dataset.i;kayitAc(b.dataset.nota,i,q)};
// Kaydı açar; arama yazılmışsa aynı kelimeyi pencerenin içinde de gösterir
function kayitAc(t,i,q){
  if(t==='is'){duzenle(i);bulYaz($('#dlg'),q)}
  else if(t==='top'){topAc(kayit('toplanti',i));bulYaz(dT,q)}
  else if(t==='bil'){bilAc(kayit('bilgi',i));bulYaz(dB,q)}
  else rehAc(kayit('rehber',i));
}

/* ---- pencere içi arama ---- */
function bulKur(d){
  d.querySelector('h2').insertAdjacentHTML('afterend','<div class="bul"><div class="bulS"><input type="search" data-bul placeholder="Bu kaydın içinde ara (Ctrl+F)" aria-label="Bu kaydın içinde ara" autocomplete="off"><span class="ack" data-bsay role="status"></span></div><div data-bson></div></div>');
  const i=d.querySelector('[data-bul]'),son=d.querySelector('[data-bson]'),say_=d.querySelector('[data-bsay]');let l=[],n=-1;
  const etiket=el=>{const t=el.getAttribute('aria-label')||[...el.closest('label').childNodes].map(x=>x===el?'':x.textContent).join('').trim();return t.split(/[(.]/)[0].trim()};
  const topla=()=>{const o=[];for(const el of d.querySelectorAll('textarea,input:not([type]),input[type=tel],input[type=email],#tkL .tx,#tKat label span')){
    if(el===i||el.id==='tKisi'||el.closest('#tkF')||el.closest('[hidden]'))continue;const al='value' in el&&el.tagName!=='SPAN',m=al?el.value:el.textContent,y=yerler(m,i.value);
    y.forEach(x=>o.push({el,al,m,y:x,ad:al?etiket(el):el.closest('#tkL')?'Takip notu':'Katılımcı'}))}return o};
  const ciz=()=>{l=i.value.trim()?topla():[];n=-1;say_.textContent=!i.value.trim()?'':l.length?l.length+' yerde':'Bulunamadı';son.innerHTML=l.slice(0,40).map((x,k)=>`<button type="button" class="benz" data-k="${k}"><span>${esc(x.ad)}</span> ${alinti(x.m,[x.y],30,110)}</button>`).join('')+(l.length>40?`<span class="ack">İlk 40 sonuç gösteriliyor.</span>`:'')};
  const git_=(k,odak)=>{
    const g=l[k];if(!g)return;n=k;son.querySelectorAll('.benz').forEach((b,j)=>b.classList.toggle('on',j===k));say_.textContent=`${k+1} / ${l.length}`;
    const b=son.children[k];if(b)b.scrollIntoView({block:'nearest'});
    d.querySelectorAll('.parla').forEach(x=>x.classList.remove('parla'));g.el.classList.add('parla');
    if(g.al){g.el.focus();g.el.setSelectionRange(...g.y);g.el.blur();g.el.focus()}  // blur/focus, uzun metni seçili yere kaydırır
    g.el.scrollIntoView({block:'center'});if(odak)i.focus({preventScroll:true});
  };
  i.oninput=ciz;son.onclick=e=>{const b=e.target.closest('[data-k]');if(b)git_(+b.dataset.k)};
  i.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();if(l.length)git_((n+(e.shiftKey?-1:1)+l.length+(n<0&&e.shiftKey?1:0))%l.length)}if(e.key==='Escape'&&i.value){e.preventDefault();e.stopPropagation();i.value='';ciz()}};
  // F3: imleç alanın içindeyken de sıradaki sonuca geç
  d.addEventListener('keydown',e=>{if(e.key==='F3'&&i.value.trim()){e.preventDefault();const m=n;ciz();n=Math.min(m,l.length-1);if(l.length)git_((n+(e.shiftKey?-1:1)+l.length)%l.length)}});
  d.addEventListener('close',()=>{i.value='';ciz();d.querySelectorAll('.parla').forEach(x=>x.classList.remove('parla'))});
  d.bul=q=>{i.value=q||'';ciz()};d.bulOdak=()=>{i.focus();i.select();d.scrollTop=0};
}
[$('#dlg'),dT,dB].forEach(bulKur);
function bulYaz(d,q){d.bul(q);if(q&&q.trim())d.scrollTop=0}
document.addEventListener('keydown',e=>{
  if(!(e.ctrlKey||e.metaKey)||e.altKey||e.shiftKey||e.key.toLowerCase()!=='f')return;
  const d=document.querySelector('dialog[open]');e.preventDefault();
  if(d)return d.bulOdak&&d.bulOdak();
  const a=$('#p-'+sayfa+' input[type=search]');if(a){a.focus();a.select()}else{git('not');$('#noAra').focus()}
});
