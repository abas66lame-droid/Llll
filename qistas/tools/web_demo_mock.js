// نسخة تجربة «قسطاس» على الإنترنت: نفس صفحة الهاتف بالضبط، بس بدل حاسبة المحل أكو ميزان وكاميرا وهميات هنا بالمتصفح.
(()=>{
const T=()=>Date.now()/1000,UNIT=1;
const M={chk:null,prods:[{code:'8806094',name:'شاحن سامسونگ 25 واط',g:118},{code:'6941001',name:'كيبل تايب سي 1 متر',g:46},{code:'6941002',name:'سماعة بلوتوث',g:182},{code:'6941003',name:'باور بانك 10000',g:265}],packs:20,hand:0,ev:[],logged:false,imgs:{},n:0,wait:60,
 sc:{id:'ms-DEMO',name:'شاحن سامسونگ 25 واط',cam:'c1',code:'8806094'},
 cams:[{id:'c1',name:'عارضة الشواحن',host:'192.168.1.64',user:'admin',channel:2,has_password:true}],
 cfg:{site:'فرع التجربة',open:'09:00',close:'23:00',sale_wait_min:1,tg:false,tg_chat:'',scales:[],api_keys:[],webhooks:[],ntfy_topic:'',daily_report:true,sales_dir:'',inbox:{}},live:[]};
function scene(n,hand,t){   // صورة كاميرا مرسومة: لوح ثقوب، علّاگة، علب، وإيد إذا موجودة
 const box=(i)=>{const x=150+i*14,y=118-i*7;return `<g transform="translate(${x},${y})"><rect width="120" height="92" rx="5" fill="#f4f6fb" stroke="#9aa6bd"/><rect width="120" height="26" rx="5" fill="#1f5fd1"/><text x="60" y="18" font-size="13" fill="#fff" text-anchor="middle" font-family="sans-serif">25W</text><rect x="38" y="40" width="44" height="34" rx="4" fill="#d9dfeb"/></g>`};
 let b='';for(let i=Math.min(n,8)-1;i>=0;i--)b+=box(i);
 const dots=[];for(let y=20;y<270;y+=24)for(let x=14;x<480;x+=24)dots.push(`<circle cx="${x}" cy="${y}" r="2.4" fill="#1b2130"/>`);
 const h=hand?`<path d="M480 150 C430 140 380 150 300 160 C285 162 280 175 292 180 L340 182 C330 195 336 205 350 204 L480 200 Z" fill="#c98b62"/><path d="M300 160 C292 150 282 152 284 162" fill="none" stroke="#a86d48" stroke-width="3"/>`:'';
 const s=`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 480 270"><defs><linearGradient id="w" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#5b6478"/><stop offset="1" stop-color="#3a4152"/></linearGradient></defs><rect width="480" height="270" fill="url(#w)"/>${dots.join('')}<rect x="120" y="96" width="210" height="8" rx="4" fill="#c4cad6"/><rect x="112" y="88" width="14" height="24" rx="3" fill="#8a93a5"/>${b}${h}<rect x="0" y="246" width="480" height="24" fill="#0008"/><text x="10" y="263" font-size="13" fill="#fff" font-family="monospace">CAM 2  ${new Date(t*1000).toLocaleTimeString('en-GB')}</text><text x="470" y="263" font-size="13" fill="#ffd27a" text-anchor="end" font-family="sans-serif">${n} علبة</text></svg>`;
 return 'data:image/svg+xml;charset=utf-8,'+encodeURIComponent(s)}
function img(n,hand,t){const k='i'+(++M.n)+'.jpg';M.imgs[k]=scene(n,hand,t);return k}
function acc(e,w,m){if(m<=0)return 0;e.why=Object.assign({},e.why);e.why[w]=(e.why[w]||0)+m;e.sold=(e.sold||0)+m;if(e.sold>=e.n)e.sale='sold';return m}
function add(n,t,extra){const before=M.packs+n;const e=Object.assign({id:'e'+Math.round(t*1000),sid:M.sc.id,t,d:-n,n,x:n,kind:n>0?'taken':'returned',fixed:false,img:img(before,true,t-1),img_a:img(before-n,false,t+2),clip_done:true},extra||{});
 if(n>0&&!e.sale){if(M.staff&&T()<M.staff[1]&&M.staff[0]!='restock'){e.staff=M.staff[0];e.sold=0;acc(e,M.staff[0],n)}else Object.assign(e,{sale:'wait',due:t+M.wait,sold:0})}
 if(n<0&&!extra&&M.staff&&T()<M.staff[1]&&M.staff[0]=='restock')e.kind='restock';else if(n<0&&!extra&&-n>=3&&-n>M.ev.filter(p=>p.kind=='taken'&&p.sale=='wait').reduce((a,p)=>a+p.n-(p.sold||0),0)){e.kind='restock';e.viol='restock'}else if(n<0&&!extra){let k=-n;for(const p of M.ev.slice().reverse()){if(k<=0)break;if(p.kind=='taken'&&['wait','alert'].includes(p.sale))k-=acc(p,'back',Math.min(k,p.n-(p.sold||0)))}}
 M.ev.push(e);return e}
// أمثلة قبل ما يدخل: وحدة انباعت بالكاشير، ووحدة ما انباعت (تنبيه)
add(1,T()-2600,{sale:'sold',sold:1,by:'الكاشير',why:{sold:1}});add(2,T()-1500,{sale:'alert',tg:'sent',alert_t:T()-1440});add(-4,T()-700,{kind:'restock',viol:'restock'});M.packs=20;
setInterval(()=>{const t=T(),hand=t<M.hand;M.live.push([t,M.packs+(hand?(Math.random()-.5)*1.2:(Math.random()-.5)*0.02)]);M.live=M.live.slice(-150)},200);
function tick(){const t=T();for(const e of M.ev)if(e.sale=='wait'&&t>=e.due){e.sale='alert';e.alert_t=t}}
const day=t=>new Date(t*1000).toDateString();
function state(){tick();const t=T(),E=M.ev.filter(e=>day(e.t)==day(t)),taken=E.filter(e=>e.kind=='taken').reduce((a,e)=>a+e.n,0),back=-E.filter(e=>e.kind=='returned').reduce((a,e)=>a+e.n,0);
 return{day:'',sale_wait:M.wait,demo:true,shop_open:true,ip:'192.168.1.20',port:8780,cfg:Object.assign({},M.cfg,{cameras:M.cams}),
  scales:[Object.assign({},M.sc,{online:true,sensor:true,sat:false,calibrated:true,calibrating:false,gpr:true,stand:M.stand||'',sect:M.sect||'',min_g:M.min_g||null,min_on:!!M.min_g,gcal:'',chk:M.chk,prod:(M.prods.find(p=>p.code==M.sc.code)||{}).name||'',box_g:(M.prods.find(p=>p.code==M.sc.code)||{}).g||null,load_g:M.packs*((M.prods.find(p=>p.code==M.sc.code)||{}).g||0),moving:t<M.hand,board:M.sc.id,staff:M.staff&&t<M.staff[1]?M.staff:null,hook:1,taken,back,out:taken-back,fill:0,ask:0,now:M.packs,
   wait:E.filter(e=>e.sale=='wait').length,alerts:E.filter(e=>e.sale=='alert').length,live:M.live.filter((_,i)=>i%2==0)})],
  it:!!M.it,products:M.prods,feed:M.ev.slice().sort((a,b)=>b.t-a.t).slice(0,80).map(e=>Object.assign({},e,{name:M.sc.name}))}}
const R=(b,st)=>new Response(JSON.stringify(b),{status:st||200,headers:{'Content-Type':'application/json'}});
const err=m=>R({error:m},400);
const find=id=>M.ev.find(e=>e.id==id);
const API={
 '/api/login':j=>{const p=String(j.pin).trim();if(p!='123456'&&p!='654321')return R({error:'الرمز غلط. بالتجربة الرمز 123456 (ورمز IT: 654321)'},403);M.logged=true;M.it=p=='654321';return R({ok:true,it:M.it})},
 '/api/logout':()=>(M.logged=false,M.it=false,R({ok:true})),
 '/api/it':j=>{if(!M.it)return R({error:'هذا لحساب IT بس. بالتجربة: اطلع وادخل بالرمز 654321'},403);if('section' in j&&!('min_g' in j)){if(j.stand?j.stand!=M.stand:j.board!=M.sc.id)return err('العارضة مو موجودة');M.sect=String(j.section||'').trim().replace(/\s+/g,' ').slice(0,40);return R({ok:true,r:{boards:1,section:M.sect}})}
  if('stand' in j&&!('min_g' in j)){if(j.board!=M.sc.id)return err('اللوحة مو موجودة');M.stand=String(j.stand||'').trim().replace(/\s+/g,' ').slice(0,40);return R({ok:true,r:{board:j.board,stand:M.stand,min_g:M.min_g||null}})}
  const v=String(j.min_g==null?'':j.min_g).trim(),g=v?+v:0;if(!(g>=0&&g<=2000))return err('أقل وزن من 1 لـ 2000 غرام (0 = تلقائي)');
  if(j.section){if(j.section!=M.sect)return err('القسم مو موجود')}else if(j.stand?j.stand!=M.stand:(j.board!='all'&&j.board!=M.sc.id))return err('العارضة مو موجودة');M.min_g=g?Math.round(g*10)/10:null;return R({ok:true,r:{boards:1,min_g:M.min_g}})},
 '/api/demo':j=>err(j.on?'شغّال من قبل':'هاي نسخة تجربة: البرنامج الحقيقي يشتغل على حاسبة المحل'),
 '/api/demo_take':j=>{const n=+j.n;if(!n||Math.abs(n)>5)return err('من 1 لـ 5');if(n>0&&M.packs<n)return err('العلّاگة بيها '+M.packs+' بس');const t=T();M.hand=t+2;
  setTimeout(()=>{M.packs-=n},1000);const bg=(M.prods.find(p=>p.code==M.sc.code)||{}).g||0;if(!(M.min_g&&bg&&Math.abs(n)*bg<M.min_g))setTimeout(()=>add(n,t+1),2600);return R({ok:true,r:M.packs-n})},
 '/api/products':j=>{const L=String(j.csv||'').split(/\r?\n/).map(l=>l.split(/[,;\t]/).map(x=>x.trim()));for(const r of L){if(!r[0]||!/\d/.test(r[0]))continue;const g=parseFloat(r[2]);const p=M.prods.find(p=>p.code==r[0]);if(p){if(r[1])p.name=r[1];if(g)p.g=g}else M.prods.push({code:r[0],name:r[1]||'',g:g||null})}return R({ok:true,r:M.prods.length})},
 '/api/scale':j=>{if(j.gcal)return err('بالتجربة الچنگال معاير بالغرام من قبل. بالحقيقي: الفني يعلّگ وزن معروف مرة وحدة');if(j.same)M.chk=null;if(j.name_p&&j.code&&!M.prods.some(p=>p.code==j.code))M.prods.push({code:String(j.code),name:String(j.name_p),g:null});if('code'in j)M.chk=null;if(j.name)M.sc.name=String(j.name).slice(0,40);if('cam'in j)M.sc.cam=j.cam;if('code'in j)M.sc.code=String(j.code);if('now'in j){const n=parseInt(j.now);if(isNaN(n)||n<0)return err('اكتب رقم');M.packs=n}
  if(j.calib)return err('بالتجربة الميزان معاير من قبل. بالحقيقي: تدوس هنا وتشيل علبة وحدة');return R({ok:true})},
 '/api/sold':j=>{const e=find(j.eid);if(!e||!['wait','alert','sold'].includes(e.sale))return err('الحدث ما ينتظر بيع');if(j.no){if(e.sale=='wait')e.due=T()}else if(e.sale!='sold'){const w=j.why||'sold',L=e.n-(e.sold||0),q=j.qty==null?L:parseInt(j.qty);
  if(!['sold','move','service','back'].includes(w))return err('السبب غير صالح');if(!(q>=1&&q<=L))return err('العدد لازم من 1 لـ '+L);acc(e,w,q);if(w=='sold')e.by='يدوي';if((w=='move'||w=='service')&&!e.staff&&!e.viol)e.viol=w}return R({ok:true})},
 '/api/seen':j=>{const e=find(j.eid);if(!e||!e.viol)return err('الحدث مو مخالفة');if(j.undo)delete e.seen;else e.seen=T();return R({ok:true})},
 '/api/staff':j=>{if(j.why=='off'){M.staff=null;return R({ok:true})}if(!['move','service','restock'].includes(j.why))return err('السبب غير صالح');M.staff=[j.why,T()+(+j.min||3)*60];return R({ok:true,r:3})},
 '/api/fix':j=>{const e=find(j.eid);if(!e)return err('الحدث مو موجود');if(j.restock){Object.assign(e,{kind:'restock',fixed:true,sale:null});return R({ok:true})}
  const n=parseInt(j.n);if(isNaN(n)||Math.abs(n)>200)return err('العدد غير صالح');Object.assign(e,{n,fixed:true,kind:n>0?'taken':n<0?'returned':'touch'});
  if(n>0&&!e.sale)Object.assign(e,{sale:'wait',due:T()+M.wait});if(n<=0&&['wait','alert'].includes(e.sale))e.sale=null;return R({ok:true})},
 '/api/sales':j=>{let c=0;for(const it of j.items||[]){if(String(it.code).trim()!=M.sc.code)continue;let q=it.qty||1;for(const e of M.ev){if(q<=0)break;if(['wait','alert'].includes(e.sale)){const k=acc(e,'sold',Math.min(q,e.n-(e.sold||0)));if(k)e.by='الكاشير';q-=k;c+=k}}}return R({ok:true,r:c})},
 '/api/camera':j=>{if(j.delete){M.cams=M.cams.filter(c=>c.id!=j.id);return R({ok:true})}if(!j.host&&!j.rtsp)return err('اكتب عنوان جهاز التسجيل (IP) أو رابط RTSP');
  const n=+j.count||1;if(n>64)return err('أكثر شي 64 قناة للمسجّل الواحد');if(n>1){let a=0;for(let ch=1;ch<=n;ch++){if(M.cams.some(c=>c.host==j.host&&(c.channel||1)==ch))continue;a++;M.cams.push({id:'c'+(M.cams.length+1),name:(j.name||'مسجّل '+j.host)+' • قناة '+ch,host:j.host,user:j.user,channel:ch,has_password:!!j.password})}return R({ok:true,r:{added:a}})}
  M.cams.push({id:'c'+(M.cams.length+1),name:j.name||'كاميرا',host:j.host,user:j.user,channel:j.channel||1,has_password:!!j.password});return R({ok:true})},
 '/api/settings':j=>{for(const k of['site','open','close','tg_chat'])if(k in j)M.cfg[k]=j[k];if(j.sale_wait_min){const v=+j.sale_wait_min;if(!(v>=1&&v<=720))return err('من 1 لـ 720 دقيقة');M.cfg.sale_wait_min=v;M.wait=v*60}
  if(j.tg_token)M.cfg.tg=true;if(Array.isArray(j.scales))M.cfg.scales=j.scales;if('ntfy_topic'in j)M.cfg.ntfy_topic=j.ntfy_topic;if('daily_report'in j)M.cfg.daily_report=!!j.daily_report;
  if('sales_dir'in j){if(j.sales_dir)return err('بالتجربة ماكو حاسبة محل. بالبرنامج الحقيقي قسطاس يراقب هالمجلد');M.cfg.sales_dir=''}return R({ok:true})},
 '/api/keys':j=>{const K=M.cfg.api_keys;if(j.delete){M.cfg.api_keys=K.filter(k=>k.id!=j.delete);return R({ok:true,r:{}})}
  const id='k'+(K.length+1),key='qk_'+Array.from(crypto.getRandomValues(new Uint8Array(24)),b=>b.toString(16).padStart(2,'0')).join('');K.push({id,name:j.name||'مفتاح',t:T(),last:null});return R({ok:true,r:{id,key}})},
 '/api/webhooks':j=>{const W=M.cfg.webhooks;if(j.delete){M.cfg.webhooks=W.filter(w=>w.id!=j.delete);return R({ok:true,r:{}})}
  if(j.test)return err('بالتجربة ما نبعث لعناوين. بالبرنامج الحقيقي يوصل هسه');if(!/^https?:\/\/\S+$/.test(j.url||''))return err('اكتب عنوان يبدي بـ http:// أو https://');
  const id='w'+(W.length+1);W.push({id,url:j.url,err:'بالتجربة ما نبعث'});return R({ok:true,r:{id,secret:'qs_تجربة_'+id,reached:false,err:'بالتجربة ما نبعث'}})},
 '/api/test_tg':()=>err('بالتجربة ما نرسل تلگرام. بالبرنامج الحقيقي توصلك رسالة هسة'),
 '/api/test_ntfy':()=>err('بالتجربة ما نبعث إشعار. بالبرنامج الحقيقي يوصل لتطبيق ntfy هسة'),
 '/api/ntfy_new':()=>{M.cfg.ntfy_topic='qistas-'+Array.from(crypto.getRandomValues(new Uint8Array(8)),b=>b.toString(16).padStart(2,'0')).join('');return R({ok:true,r:M.cfg.ntfy_topic})},
 '/api/report_send':()=>err('بالتجربة ما نبعث. بالبرنامج الحقيقي يوصلك الملخص هسة'),
 '/api/inbox_scan':()=>R({ok:true,r:{}}),
 '/api/report':(j,u)=>{tick();const d=(String(u).match(/day=(\d{4}-\d\d-\d\d)/)||[])[1],K=['taken','sold','back','move','service','missing','waiting','refill','unsure','viol','night'],tot={};K.forEach(k=>tot[k]=0);
  const ymd=t=>{const x=new Date(t*1000);return x.getFullYear()+'-'+String(x.getMonth()+1).padStart(2,'0')+'-'+String(x.getDate()).padStart(2,'0')};
  for(const e of M.ev){if(d&&ymd(e.t)!=d)continue;if(e.kind=='taken'&&e.n>0){const w=e.why||{},left=Math.max(0,e.n-(e.sold||0));tot.taken+=e.n;tot.sold+=w.sold||0;tot.back+=w.back||0;tot.move+=w.move||0;tot.service+=w.service||0;if(e.sale=='alert')tot.missing+=left;if(e.sale=='wait')tot.waiting+=left}
   else if(e.kind=='restock')tot.refill+=-(e.n||0);if(e.viol)tot.viol++}
  const any=K.some(k=>tot[k]);return R({day:d,site:M.cfg.site,total:tot,hooks:any?[Object.assign({id:M.sc.id,name:M.sc.name,code:M.sc.code,stand:M.stand||'',sect:M.sect||''},tot)]:[],sections:any&&M.sect?[Object.assign({name:M.sect,hooks:1},tot)]:[]})},
};
const realFetch=window.fetch.bind(window);
window.fetch=async(u,o)=>{const p=String(u).split('?')[0];if(!p.startsWith('/api/'))return realFetch(u,o);await new Promise(r=>setTimeout(r,120));
 if(p=='/api/state')return M.logged?R(state()):R({error:'سجّل دخول'},401);
 if(!M.logged&&p!='/api/login')return R({error:'سجّل دخول'},401);
 const f=API[p];if(!f)return R({error:'مو موجود'},404);let j={};try{j=JSON.parse(o&&o.body||'{}')}catch(e){}return f(j,u)};
window.MZ_URLS={img:f=>M.imgs[f]||'',clip:()=>'',snap:()=>scene(M.packs,T()<M.hand,T())};
})();
