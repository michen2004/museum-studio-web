'use strict';
const $=id=>document.getElementById(id), all=sel=>Array.from(document.querySelectorAll(sel));
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const mins=n=>String(Math.floor(n/60)).padStart(2,'0')+':'+String(Math.floor(n%60)).padStart(2,'0');
const filename=(k,n)=>'/files/'+k+'/'+n;
const openingQuery=new URLSearchParams(location.search);
let auditScope='all';
const badge=(v,hold=false)=>'<span class="badge'+(hold?' hold':'')+'">'+esc(v)+'</span>';
const stateNames={researched:'史料已核验',queued:'排队中',running:'制作中',done:'已完成',failed:'任务中断',planned:'剧本已完成',blocked:'未通过审核'};
let current,historyList=[],selected='',poll=null,pane='analysis',entryCase='auto',exampleName='',exampleQuestion='',stars=new Set(JSON.parse(localStorage.getItem('stars')||'[]'));
async function api(url,body){
 const opt=body?{method:'POST',headers:{'Content-Type':'application/json','X-Studio':'1'},body:JSON.stringify(body)}:{};
 const r=await fetch(url,opt);let d=await r.json();if(!r.ok)throw Error(d.detail||r.status);return d;
}
function alertUser(e){$('notice').textContent=e.message||String(e);$('notice').scrollIntoView({block:'center'});}
function updateTime(){$('time').value=mins(+$('duration').value)}
function updateSource(){$('sourceCount').textContent=($('cinema').checked&&$('artifact').value.includes('阳陵虎符')?'已绑定国博原图 · 验合动作锁定　':'')+($('sources').children.length?$('sources').children.length+' 条待核':'本机史料库')}
function source(x={}){
 const item=document.createElement('div');item.className='entry';
 item.innerHTML='<button type="button" class="minor">移除</button><label>来源链接<input name="url" type="url" required placeholder="https://…"></label><label>原文摘录<textarea name="quote" minlength="8" maxlength="500" placeholder="逐字复制至少 8 个字符"></textarea></label><label>待核实的陈述<textarea name="claim" minlength="3" maxlength="150"></textarea></label><label>与本题的关系<select name="kind"><option>本体</option><option>情境</option><option>对照</option></select></label><p>只填链接时，由 Agent 从页面提取候选事实。</p>';
 for(const elt of item.querySelectorAll('[name]'))if(x[elt.name])elt.value=x[elt.name];
 item.querySelector('button').onclick=()=>{item.remove();updateSource()};
 $('sources').append(item);updateSource()
}
function uploadName(){let f=$('image').files[0];$('fileName').textContent=f?f.name:'选填，最大 8 MB';$('remove').hidden=!f;
 $('photoTools').hidden=!f;$('recognize').checked=!!f;$('cloud_identify').checked=false;
 $('usePhoto').hidden=true;$('photoHint').textContent='比对已登记参考图，结果只作检索线索。';syncVision()}
function updateWorkflow(){
 syncVision();syncResearch();
 $('cinemaInfo').textContent=$('cinema').checked?'本地定妆、配音和渲染。DeepSeek 逐镜审片，网络异常自动补审。':'按导演设置生成影片，本地完成配音和合成。';
 $('cloudNotice').textContent='按 API 用量计费。提交画像类别、问题、资料和剧本'+($('cinema').checked?'，微电影还会提交参考图和视频抽帧。':'。');
}
function setMode(){
 const on=$('cinema').checked;
 if(on){$('style').value='电影叙事';$('reuse').checked=false}
 $('reuse').disabled=on;
 $('produce').textContent=on?'一键拍微电影　↗':'生成影片　↗';
 $('cinemaInfo').textContent=on?'全新编剧、定妆、试听、审片与重拍。长任务在本机排队，关掉网页后仍会继续。':'按下方导演设置生成影片。';
 updateWorkflow();
}
async function fill(name,initial=false){
 let b=await api('/api/examples/'+name);entryCase=b.case;exampleName=b.artifact;exampleQuestion=b.question||'';
 for(const k of ['artifact','question','duration','style','angle'])$(k).value=b[k]??'自动';
 if(initial){for(const k of ['age','occupation','interests','level'])$(k).value=b.profile?.[k]??(k==='level'?'自动':'');}
 $('reuse').checked=b.reuse??true;$('image').value='';uploadName();
 $('strict_gallery').checked=!!b.strict_gallery;
 $('cinema').checked=!!b.cinema||($('cinema').checked&&b.style==='电影叙事');setMode();
 $('sources').replaceChildren();(b.sources||[]).forEach(source);
 $('sourceDetails').open=name==='lamp';updateSource();updateTime();$('notice').textContent='';
 all('[data-case]').forEach(btn=>btn.classList.toggle('chosen',btn.dataset.case===name));
}
function readPhoto(f){if(!f)return Promise.resolve(null);if(f.size>8*1024*1024)throw Error('图片过大，请选择 8 MB 以内的图片');return new Promise((ok,bad)=>{let r=new FileReader();r.onload=()=>ok(r.result.split(',')[1]);r.onerror=bad;r.readAsDataURL(f)})}
async function submit(mode){
 let go=all('.actions button,#onlyResearch');go.forEach(x=>x.disabled=true);
 try{
 $('notice').textContent='';
 if(!$('form').reportValidity())return;
 let b={case:$('artifact').value.trim()===exampleName?entryCase:'auto',provider:'deepseek',profile:{},sources:[],pages:[],personalize:true};
 for(const k of ['artifact','question','style','angle'])b[k]=$(k).value.trim();
 for(const k of ['auto_research','strict_gallery','suggest','recognize','cloud_identify','reuse','cinema'])b[k]=$(k).checked;
 for(const k of ['interests','level','occupation'])b.profile[k]=$(k).value.trim();
 b.profile.age=+$('age').value||null;b.duration=+$('duration').value;
 for(const e of all('.entry')){
  let x=Object.fromEntries(Array.from(e.querySelectorAll('[name]'),i=>[i.name,i.value.trim()]));
  if(!x.quote&&!x.claim)b.pages.push(x.url);
  else if(x.quote&&x.claim)b.sources.push(x);
  else throw Error('请同时填写摘录和陈述，或仅填链接自动提取。');
 }
 if(mode==='research'&&!b.artifact&&!b.recognize)throw Error('请先填写要查证的文物名称');
 if(!b.artifact&&!b.question&&!b.recognize)throw Error('请填写名称或问题。');
 const {id}=await api('/api/jobs',{brief:b,mode,image:await readPhoto($('image').files[0])});
 pane='logs';await select(id);$('screen').scrollIntoView({behavior:'smooth',block:'center'})
 }catch(e){alertUser(e)}finally{go.forEach(x=>x.disabled=false)}
}
function shelf(on){$('pitchPanel').hidden=on;$('desk').hidden=on;$('shelf').hidden=!on;$('navShelf').classList.toggle('active',on);$('navCreate').classList.toggle('active',!on);if(on)refresh()}
function cards(){
 let s=$('search').value.trim().toLowerCase();
 $('cards').innerHTML=historyList.filter(j=>(!$('stars').checked||stars.has(j.id))&&[j.title,j.question,j.style].join(' ').toLowerCase().includes(s)).map(j=>tile(j,true)).join('')||'<p>没有匹配的影片或任务。</p>';
}
function tile(j,long=false){
 return '<button class="tile'+(j.id===selected?' now':'')+'" data-id="'+j.id+'">'+(j.state==='done'?'<img src="'+filename(j.id,'poster.jpg')+'" alt="">':'')+'<span>'+(stars.has(j.id)?'★ ':'')+esc(j.title)+'</span>'+(long?'<small>'+esc(j.style)+' · '+mins(j.duration)+' · '+stateNames[j.state]+'</small>':'')+'</button>';
}
async function refresh(){
 historyList=await api('/api/jobs');
 $('showcase').innerHTML=historyList.filter(j=>j.id.startsWith('sample-')).sort((a,b)=>a.id.localeCompare(b.id)).map(j=>tile(j)).join('');
 cards();
}
function favorite(){$('fav').textContent=stars.has(selected)?'★ 已收藏':'☆ 收藏'}
function stage(j){
 if(j.audits){
  const a=j.audits, n=a.accepted.filter(k=>k.startsWith('video-')).length;
  const voiced=a.accepted.filter(k=>k.startsWith('voice-')).length;
  return j.stage==='qc'?99:j.stage==='cut'?96:Math.min(94,18+Math.round(16*voiced/a.total+60*n/a.total));
 }
 if(j.cinema)return ({queue:2,start:3,identify:4,source:6,write:12,review:16})[j.stage]||9;
 let parts=['queue','start','identify','source','agent','comfy','write','review','voice','still','video','cut','qc'];
 return Math.min(98,(parts.indexOf(j.stage)+1)*7.5);
}
async function select(id,tick=false){
 clearTimeout(poll);selected=id;
 let j=await api('/api/jobs/'+id);
 if(!j||selected!==id)return;current=j;
 if(!tick){shelf(false);$('content').scrollTop=0;clearTake();auditScope='all'}
 if(j.state==='done'&&tick&&pane!=='audits')pane='analysis';
 if(j.state==='planned'&&tick)pane='shots';
 if((j.state==='researched'||(j.state==='blocked'&&j.research))&&['logs','analysis'].includes(pane))pane='sources';
 await refresh();if(selected!==id)return;
 $('title').textContent=j.title;$('kicker').textContent=id.startsWith('sample-')?'02 / SAMPLE   '+id.slice(-1):'02 / STUDIO    '+id.slice(0,8);
 favorite();
 let active=['running','queued'].includes(j.state);
 const progress=active&&j.stage==='comfy'?j.events.findLast(x=>!['comfy','warning','reject'].includes(x.stage))?.message||j.message:j.message;
 $('screen').innerHTML=j.state==='done'?'<video playsinline controls preload="metadata" poster="'+filename(id,'poster.jpg')+'" src="'+filename(id,'film.mp4')+'"></video>':
  '<div class="waiting"><h3>'+esc(stateNames[j.state])+'</h3><p>'+esc(progress)+'</p>'+(active?'<div class="bar"><div style="width:'+stage(j)+'%"></div></div><p>可切换片库查看其他任务</p>':!id.startsWith('sample-')?'<button id="resume">'+(j.plan?'按此脚本生成影片':'重新核验')+'</button>':'')+'</div>';
 if(!active&&j.book){
  const src=filename(id,'storyboard.html');
  if(j.draft_only&&j.state==='planned'&&!j.book.summary.blocking){
   $('screen').innerHTML='<a class="bookLink" target="_blank" rel="noopener" href="'+src+'"><img src="'+filename(id,'storyboard.jpg')+'" alt="分镜图预览"><span>打开全部 '+j.book.summary.shots+' 镜 ↗</span></a>';
  }
 }
 if($('resume')&&j.draft_only&&j.plan)$('resume').remove();
 if($('resume')){
  const failedAPI=j.state==='failed'&&j.can_switch===true;
  const resume=$('resume');
  resume.textContent=failedAPI?'重试 DeepSeek':j.state==='researched'?'按此简报制作影片':j.mode==='research'?'仅重新查证':j.state==='planned'?'按此脚本生成影片':j.plan?'从上次进度继续':j.mode==='plan'?'重新写剧本':'重新核验与制作';
  async function retry(action){
   const controls=all('#screen button');controls.forEach(b=>b.disabled=true);
   try{await api('/api/jobs/'+id+'/'+action,{});pane='logs';await select(id)}
   catch(e){alertUser(e);controls.forEach(b=>b.disabled=false)}
  }
  resume.onclick=()=>retry(j.plan?'render':'retry');
  if(failedAPI){
   const switcher=document.createElement('button');
   switcher.id='retryQwen';switcher.textContent='改用本地 Qwen';
   switcher.onclick=()=>retry('qwen');
   const note=document.createElement('p');
   note.textContent='仅本次文字任务改用本地模型。微电影仍需云端审片，新任务继续使用 DeepSeek。';
   resume.after(switcher,note);
  }
 }
 if(active&&j.audits){
  const a=j.audits, n=a.accepted.filter(k=>k.startsWith('video-')).length;
  const info=document.createElement('p');
  info.textContent='已验收 '+n+' / '+a.total+' 镜　·　已退回 '+a.entries.filter(e=>!e.accepted).length+' 次';
  $('screen').querySelector('.waiting h3').after(info)
 }
 $('strip').innerHTML='<span>'+esc(j.style)+'　·　'+mins(j.duration)+(j.plan?'　·　'+j.plan.shots.length+' 镜':'')+(j.qc?'　·　720p / 24 fps':'')+'</span>'+(j.state==='done'?'<a download="'+esc(j.title)+'.mp4" href="'+filename(id,'film.mp4')+'">下载影片 ↓</a>':'');
 window.attachSchedule?.(j);
 rememberSelection();renderPane();
 let names={'research.json':'联网查证记录','identification.json':'图片线索','script.md':'完整剧本','shots.md':'分镜表','sources.md':'证据账本','subtitles.srt':'中文字幕','plan.json':'制作计划 JSON','dossier.json':'核验记录','voices.json':'配音表','qc.json':'质检报告','review-0.json':'初审意见','review-2.json':'末轮意见'};
 names={'script.pdf':'配图剧本 PDF','audition.wav':'对白试听','contact.jpg':'全片抽帧','reviews.json':'逐次验收记录','sound.json':'声音设计',...names};
 for(let n=0;n<5;n++)names['review-'+n+'.json']='第 '+(n+1)+' 轮审校';
 Object.assign(names,{'storyboard.html':'离线分镜图册','storyboard.jpg':'分镜总览','shotbook.md':'调度手册','shotbook.json':'镜头时间轴','recommendation.json':'推荐依据','answer-audit.json':'回答核验'});
 names['model-usage.json']='文字接口用量';
 names['camera-plan.json']='摄影调度记录';
 names['dialogue-review.json']='跨幕对白复核';
 names['performance.json']='终稿表演提示';
 $('files').innerHTML=Object.keys(names).filter(n=>j.files.includes(n)&&(!n.startsWith('review-')||j.state==='blocked')).map(n=>'<a href="'+filename(id,n)+'" download>'+names[n]+' ↓</a>').join('');
 if(active)poll=setTimeout(()=>select(id,true).catch(alertUser),2600);
}
function rememberSelection(){
 const shot=pane==='shots'&&selected===openingQuery.get('job')&&/^[1-9]\d{0,2}$/.test(openingQuery.get('shot')||'')?'&shot='+openingQuery.get('shot'):'';
 if(selected)history.replaceState(null,'','/?job='+selected+'&tab='+pane+shot);
}
function renderPane(){
 if(!current)return;
 all('[data-pane]').forEach(x=>x.classList.toggle('active',x.dataset.pane===pane));
 const j=current,d=j.direction,p=j.dossier;
 let o='';
 if(pane==='analysis'&&d){
 o='<div class="question">'+esc(d.intent)+'</div>'+[d.angle,d.secondary,d.style,d.depth,d.lens].map(t=>badge(t)).join('')+'<p>'+esc(d.reason)+'</p><p>'+esc(d.method)+'</p>';
 if(d.topics?.length)o+='<h3>'+(j.recommendation?.hand_question?'相关问题 · 保留你的原问':'有依据的选题')+'</h3>'+d.topics.map(x=>'<p>'+badge(x.evidence.join(' · '))+esc(x.question)+(x.score!=null?'<br><small>'+esc(x.reason)+' '+scoreLabel(x)+'</small>':'')+'</p>').join('');
 if(d.recommendation)o+='<p class="hint">'+esc(d.recommendation.status)+' · 分数用于排序，不表示史实可信度</p>';
 if(j.answer_audit){
  const v=j.answer_audit;
  o+='<h3>问题有没有答到</h3>'+badge(v.passed?'逐项通过':'退回修改',!v.passed);
  for(const x of v.answers)o+='<article class="piece"><strong>'+esc(x.ask)+'</strong><p>'+esc(x.reason)+'</p><small>'+esc(x.shots.length?'第 '+x.shots.join('、')+' 镜':'未找到回答')+'　'+esc(x.evidence.join(' · '))+'</small></article>';
  for(const warning of v.issues)o+='<p class="hint">'+esc(warning)+'</p>';
 }
 if(d.creative_brief)o+='<h3>创作约定</h3>'+Object.values(d.creative_brief).map(x=>'<p>'+esc(x)+'</p>').join('');
 if(j.plan)o+='<div class="hint">'+esc(j.plan.mode)+'　·　'+esc(j.plan.review.method)+'</div>';
 if(j.plan?.review?.pace){
  const {pace:v,writing:w}=j.plan.review;
  o+='<h3>旁白与留白</h3><p>'+badge('旁白 '+v.voice_seconds.toFixed(1)+' 秒')+badge('占比 '+(v.coverage*100).toFixed(1)+'%')+badge('最长停顿 '+v.max_gap.toFixed(2)+' 秒')+'</p><p class="hint">'+esc(v.method)+'</p>';
  if(w)o+='<p>口播 '+w.spoken_units+' 字　重复引文 '+w.repeated_quotes+' 处</p>';
  if(w?.allocation){
   o+='<h3>故事设计与片尾依据</h3>'+Object.entries(w.arc).map(([k,v])=>'<p>'+badge(k)+esc(v)+'</p>').join('');
   o+='<p>'+badge(w.allocation.方式)+Object.entries(w.allocation.分镜).map(([n,ids])=>badge('第'+n+'镜 · '+ids.join(' / '))).join('')+'</p>';
   if(w.allocation.实际引用)o+='<p>终稿实际引用 '+Object.entries(w.allocation.实际引用).map(([n,ids])=>badge('第'+n+'镜 · '+ids.join(' / '))).join('')+'</p>';
   o+='<p>终稿逐对通过 '+w.adjacent+' 组相邻镜头复核</p>';
   if(w.views)o+='<h3>画面编排</h3><p>'+[...new Set(w.views)].map(v=>badge(v)).join('')+'</p>';
  }
 }
 if(p?.gallery?.length){
  const cross=p.knowledge?.admission?.cross||{};
  const full=p.approved.filter(x=>cross[x.id]?.some(r=>r.status==='完整支持'));
  o+='<h3>实物视角与史料</h3><p>'+badge('异机构完整支持 '+full.length+' 条')+badge('实物摄影 '+p.gallery.filter(g=>g.kind==='实物摄影').length+' 张')+'</p>';
  for(const gap of p.knowledge?.admission?.disputes||[])o+='<p>'+badge(gap.field+' 有分歧',true)+esc(Object.keys(gap.primary).join('、')+' / '+Object.keys(gap.other).join('、'))+' · 暂不采用</p>';
  for(const g of p.gallery)o+='<p>'+badge(g.id+' · '+g.kind+' · '+g.view)+'<a target="_blank" rel="noreferrer" href="'+esc(g.url)+'">'+esc(g.publisher)+' ↗</a>　'+esc(g.width+' × '+g.height)+'</p>';
 }
 if(j.plan?.review.alignment){
  const rows=j.plan.review.alignment;
  o+='<h3>逐镜对照</h3><p>'+badge(rows.length+' 镜审图通过')+badge('自动重选 '+rows.reduce((n,r)=>n+r.tries-1,0)+' 次')+(j.qc?.alignment?badge('成片核对 '+3*j.qc.alignment.length+' 帧'):'')+'</p>';
  for(const r of rows)o+='<details><summary>'+badge(r.index+' · '+r.match.layout)+' '+esc(r.match.target)+'　'+esc([r.match.image,r.match.other,r.match.document].filter(Boolean).join(' + '))+'</summary><p>'+esc(r.line)+'</p><p class="hint">'+esc(r.why)+'</p>'+(r.match.claim?'<p>'+badge(r.match.fact)+esc(r.match.claim)+'</p>':'')+'</details>';
 }
 if(p)o+='<div class="limits">'+p.limits.map(z=>'<p>'+esc(z)+'</p>').join('')+'</div>';
 if(d.followup)o+='<p>延伸提问　'+esc(d.followup)+'</p>';
 }else if(pane==='sources'&&!p&&j.research){
 o=researchInfo(j.research);
 }else if(pane==='sources'&&p){
 o=badge('通过 '+p.approved.length)+badge('暂缓 '+p.held.length,true)+'<p class="hint">核验方式　'+esc(p.verifier)+'　·　模型结果仍需结合原文判断。</p>';
 if(j.research)o+=researchInfo(j.research);
   const cross=p.knowledge?.admission?.cross;
   if(cross){
    const items=Object.entries(cross);
    const count=s=>items.filter(([,rs])=>rs.some(r=>r.status===s)&&!rs.some(r=>r.status==='冲突'||(s==='部分支持'&&r.status==='完整支持'))).length;
    const legacy=items.some(([,rs])=>rs.some(r=>r.status==='支持'));
    o+='<details class="piece"><summary>跨机构对照 · '+items.length+' 条　完整支持 '+count('完整支持')+'　部分支持 '+count('部分支持')+(legacy?'　含旧版未分级记录':'')+'</summary><p class="hint">按命题计数，完整支持优先。部分支持的缺项只依据主馆原文，同文不重复计数。</p>';
    for(const [id,rs] of items){
     o+='<p>'+badge(id)+' '+esc(p.approved.find(x=>x.id===id)?.claim||'')+'</p>';
     if(!rs.length)o+='<p>仅一处来源</p>';
     for(const r of rs)o+='<p>'+badge(r.status==='支持'?'旧版未分级':r.status,r.status!=='完整支持')+' <a rel="noreferrer" target="_blank" href="'+esc(r.source.url)+'">'+esc(r.source.publisher)+'</a>　'+esc(r.reason)+'</p>'+(r.covered?'<p>共同信息　'+esc(r.covered)+'</p>':'')+(r.missing?'<p>未获旁证　'+esc(r.missing)+'</p>':'')+'<p class="hint">'+esc(r.quote)+'</p>';
    }
    o+='</details>';
   }
   for(const [n,rows] of (j.plan?.review?.continuity||[]).entries()){
    o+='<details class="piece"><summary>全片叙事复核 · 第 '+(n+1)+' 轮　'+rows.length+' 项 / 退回 '+rows.filter(x=>x.status==='退回').length+' 项</summary>';
    for(const x of rows)o+='<article class="piece">'+badge(x.item+' · '+x.status,x.status==='退回')+' '+esc(x.question||'')+'<p>第 '+x.index+' 镜　'+esc(x.quote)+'</p><p class="hint">'+esc(x.reason)+'</p></article>';
    o+='</details>';
   }
   for(const [n,rows] of (j.plan?.review?.relations||[]).entries()){
    o+='<details class="piece"><summary>事实关系复核 · 第 '+(n+1)+' 轮　'+rows.length+' 镜 / 退回 '+rows.filter(x=>x.status==='退回').length+' 镜</summary>';
    for(const x of rows)o+='<article class="piece">'+badge('镜 '+x.index+' · '+x.status,x.status==='退回')+' '+esc(x.line)+'<p>'+esc(x.reason)+'</p>'+(x.anchor?'<p class="hint">'+esc(x.evidence)+'　'+esc(x.anchor)+'</p>':'')+(x.replacement?'<p>建议修订　'+esc(x.replacement)+'</p>':'')+'</article>';
    o+='</details>';
   }
 if(p.scope)o+='<p>'+badge(p.scope.supported?'问题有依据':'问题待补证',!p.scope.supported)+esc(p.scope.reason)+'</p>';
 if(p.knowledge?.admission&&!j.research)o+='<p>复用已入库的馆藏资料 · '+esc(p.knowledge.admission.time.slice(0,10))+'</p>';
 if(p.knowledge)o+='<p class="hint">本机史料库 '+esc(p.knowledge.version)+'　·　命中 '+p.knowledge.ids.length+' 条资料</p>';
 if(p.identification)o+='<p>'+esc(p.identification.message)+'</p>';
 for(const list of [p.approved,p.held])for(const x of list){
 let ref=p.sources[x.source]||{},url=ref.url||x.source_url||'';
 o+='<article class="piece">'+badge(x.id+' '+(x.kind||'来源')+(list===p.held?' · 暂缓':''),list===p.held)+esc(x.claim)+'<p class="hint">'+esc(x.reason)+'</p>'+citation(x)+(url.startsWith('https://')?'<a target="_blank" rel="noreferrer" href="'+esc(url)+'">'+esc(ref.publisher||'查看来源')+' ↗</a>':esc(ref.name))+'</article>';
 }
 }else if(pane==='shots'&&j.plan){
 o=j.plan.shots.map(s=>'<article class="piece"><time data-jump="'+s.start/24+'">'+mins(s.start/24)+' ▷</time><strong>'+esc(s.label)+'</strong>　'+badge(s.kind)+' '+esc(s.evidence.join(' '))+'<p>'+s.lines.map(l=>esc(l.speaker)+'（'+esc(l.tone)+'）　'+esc(l.text)).join('<br>')+'</p>'+(s.emotion?'<p>'+esc(s.emotion)+'</p>':'')+'<span class="hint">'+esc(s.frame)+'　·　'+esc(s.camera)+'　·　'+esc(s.action)+'　·　'+esc(s.sound)+'</span></article>').join('');
  if(j.book){
    const s=j.book.summary;
    o='<div class="bookNote"><a target="_blank" rel="noopener" href="'+filename(j.id,'storyboard.html')+'">逐镜看图与动作节拍 ↗</a>　'+badge(s.shots+' 镜')+badge(s.blocking+' 项阻断',s.blocking>0)+badge(s.warnings+' 项提醒',s.warnings>0)+'<p>'+esc(j.message)+'</p>'+j.book.issues.map(v=>'<p>'+esc(v.index?'第 '+v.index+' 镜　':'')+esc(v.message)+'</p>').join('')+'</div>'+o;
  }
 }else if(pane==='audits'){
 o=auditsPane(j);
 }else if(pane==='logs'){
 o=[...j.events].reverse().map(x=>'<div class="event"><time>'+esc(x.at.slice(11,19))+'</time>'+esc(x.message)+'</div>').join('');
 if(j.usage){
   const u=j.usage;
   o='<details class="piece"><summary>文字 API　'+esc(u.responses)+' 次响应　/　'+esc(u.tokens.toLocaleString())+' tokens</summary><p class="hint">其中 '+esc(u.metered)+' 次返回用量，累计响应时间 '+esc((u.elapsed_ms/1000).toFixed(1))+' 秒。仅计算已记录的文字响应，费用以服务商账单为准。</p>'+Object.entries(u.roles).map(([r,n])=>badge(r+' × '+n)).join('')+'</details>'+o;
 }
 }
 if(['logs','analysis','sources'].includes(pane)){
  const calls=j.events.filter(e=>e.stage==='agent').map(e=>e.message.split(' · '));
  const models=[...new Set(calls.map(parts=>parts.includes('deepseek')?'DeepSeek API':parts.includes('local')?'本地 Qwen':parts.at(-1)))];
  if(calls.length)o='<div class="agentTrace">'+models.map(m=>badge(m)).join('')+'<small>'+esc([...new Set(calls.map(x=>x[0]))].join(' · '))+'</small></div>'+o;
 }
 $('content').innerHTML=o||'<p class="hint">该环节尚未完成。'+esc(j.message)+'</p>';
}
document.addEventListener('click',e=>{
 let b=e.target.closest('button,time');if(!b)return;let d=b.dataset;
 if(d.id){pane='analysis';select(d.id).catch(alertUser);scrollTo({top:0,behavior:'smooth'})}
 if(d.case)fill(d.case).catch(alertUser);
 if(d.pane){if(pane!==d.pane)clearTake();pane=d.pane;rememberSelection();renderPane();$('content').scrollTop=0}
 if(d.scope){auditScope=d.scope;renderPane();$('content').scrollTop=0}
 if(d.take!==undefined)playTake(d.take);
 if(d.close!==undefined)clearTake();
 if(d.jump){let v=document.querySelector('video');if(v){v.currentTime=+d.jump;v.play();v.scrollIntoView({block:'center',behavior:'smooth'})}}
});
$('planOnly').onclick=()=>submit('plan');$('form').onsubmit=e=>{e.preventDefault();submit('produce')};
$('duration').oninput=updateTime;$('addSource').onclick=()=>source();
$('image').onchange=uploadName;$('up').onclick=()=>$('image').click();$('remove').onclick=()=>{$('image').value='';uploadName()};
$('artifact').oninput=()=>{
 if($('artifact').value!==exampleName){
  if(exampleName&&$('question').value===exampleQuestion)$('question').value='';
  all('[data-case]').forEach(b=>b.classList.remove('chosen'));
 }
 updateSource();
};
$('navShelf').onclick=()=>shelf(true);$('navCreate').onclick=()=>shelf(false);$('search').oninput=cards;$('stars').onchange=cards;
$('fav').onclick=()=>{if(!selected)return;stars.has(selected)?stars.delete(selected):stars.add(selected);localStorage.setItem('stars',JSON.stringify([...stars]));favorite();refresh()};
(async()=>{
 await fill('letters',true);await refresh();
 const view=new URLSearchParams(location.search);
 if(view.get('view')==='knowledge'){
  $('kbSearch').value=(view.get('q')||'').slice(0,160);$('navKnowledge').click()
 }
 const requested=historyList.find(x=>x.id===view.get('job'));
 if(requested&&all('[data-pane]').some(t=>t.dataset.pane===view.get('tab')))pane=view.get('tab');
 if(historyList.length)await select(requested?.id||historyList.find(x=>['running','queued'].includes(x.state))?.id||historyList.find(x=>x.id==='sample-5')?.id||historyList[0].id);
 else $('screen').innerHTML='<div class="waiting"><h3>从一个好问题开始</h3><p>填好简报，先看分镜或直接生成影片。</p></div>';
 const s=await api('/api/health');const equipped=s.cinema&&Object.values(s.cinema).every(Boolean);
 $('encoderStatus').textContent=s.encoder?.available?'BGE-M3　/　本机推荐':'按可用特征推荐';
 $('modelLabel').textContent=s.keys.deepseek?(s.model||'已配置'):'未配置密钥';
 $('modelLabel').classList.toggle('missing',!s.keys.deepseek);
 $('health').textContent=(s.comfy?'ComfyUI 在线':'ComfyUI 未连接')+'　·　'+(equipped?'情感配音与回听就绪':s.voice?'基础配音就绪':'未找到配音模型');
 $('health').classList.toggle('warn',!equipped);
 $('health').title='凭据配置　DeepSeek '+(s.keys.deepseek?'有':'无')+' / 本机史料库 '+s.knowledge.subjects+' 个主题 · '+s.knowledge.count+' 条资料';
})().catch(alertUser);
$('cinema').onchange=()=>{updateSource();if(!$('cinema').checked)$('style').value='自动';setMode()};
$('style').onchange=()=>{$('cinema').checked=$('style').value==='电影叙事';setMode()};
function takeLabel(id){
 if(id==='scene-nmc')return '阳陵虎符 · 国博实物参考';
 const [kind,n]=id.split('-');
 return ({voice:'配音',video:'镜头',cast:'定妆',scene:'场景'})[kind]+' '+n;
}
function clearTake(){
 const box=$('takePreview');box.replaceChildren();box.hidden=true;
}
function playTake(k){
 const box=$('takePreview'),allVoice=k==='mix';
 const r=allVoice?null:current.audits.entries[+k];
 const type=allVoice||r.key.startsWith('voice-')?'audio':r.key.startsWith('video-')?'video':'img';
 const name=allVoice?'全片对白 · 未加配乐':takeLabel(r.key)+'　/　第 '+r.trial+' 次';
 clearTake();
 document.querySelector('#screen video')?.pause();
 box.innerHTML='<button type="button" data-close>关闭</button><b>'+esc(name)+'</b>';
 const el=document.createElement(type);el.controls=true;el.playsInline=true;el.alt=name;
 el.onerror=()=>{el.replaceWith(document.createTextNode('这次尝试没有可播放的文件。'))};
 el.src=allVoice?filename(current.id,'audition.wav'):'/takes/'+current.id+'/'+k;
 box.append(el);box.hidden=false;
 if(type==='video'&&r.metrics.with_audio){
  const p=document.createElement('p');p.className='hint';p.textContent='本镜已带对白，可直接核对口型和节奏。';box.append(p);
 }else if(type==='video'&&r.accepted){
  const voiceKey='voice-'+r.key.split('-')[1];
  const ix=current.audits.entries.findLastIndex(e=>e.key===voiceKey&&e.accepted);
  if(ix>=0){const p=document.createElement('p');p.className='hint';p.textContent='口型校正后的无声画面。下方可单独试听该镜录音。';box.append(p);
  const a=document.createElement('audio');a.controls=true;a.src='/takes/'+current.id+'/'+ix;box.append(a)}
 }
 if(type!=='img')el.play().catch(()=>{});
 box.scrollIntoView({behavior:'smooth',block:'nearest'})
}
function auditsPane(j){
 const a=j.audits;
 if(!a)return j.qc?'<p>该片有成片质检记录，未保存逐次试音与拍摄过程。</p>'+badge(j.qc.frames+' 帧')+badge(j.qc.subtitles+' 条字幕'):'<p>剧本审校后开始试音与定妆。通过的素材会自动进入拍摄，不用手动确认。</p>';
 const n=a.entries.filter(r=>!r.accepted).length;
 let out=badge('视频 '+a.accepted.filter(k=>k.startsWith('video-')).length+' / '+a.total)+badge('已退回 '+n+' 次',n>0);
 if(j.files.includes('audition.wav'))out+=' <button class="minor" data-take="mix">试听全片对白</button>';
 out+='<p class="hint">回听会比对中文读音、停顿和语调。画面检查跟踪主体、曝光与运动。数值反映检测结果，表演感染力仍有主观差异。</p>';
 out+='<div class="audit-filter">'+Object.entries({all:'全部',voice:'试音',cast:'定妆与场景',video:'分镜',reject:'退回记录'}).map(([k,t])=>'<button class="minor" aria-pressed="'+(auditScope===k)+'" data-scope="'+k+'">'+t+'</button>').join('')+'</div>';
 const list=a.entries.map((r,i)=>{
  if(auditScope!=='all' &&!(auditScope==='reject'?!r.accepted:auditScope==='cast'?/^(cast|scene)-/.test(r.key):r.key.startsWith(auditScope+'-')))return '';
  const m=r.metrics;
  let details=[m.speaker,m.text,m.asr?'听写「'+(m.final_asr||m.asr)+'」':'',m.match!=null?'同音匹配 '+Math.round((m.final_match??m.match)*100)+'%':'',m.method,m.visible,m.warning,m.speaking_coverage?'说话画面跟踪 '+Math.round(m.speaking_coverage*100)+'%':'',...r.issues].filter(Boolean);
  if(m.travel_px)details.unshift("实测铭文位移 "+m.travel_px+" 像素");
  if(m.verified_frames)details.unshift('实物轨迹校验 '+m.verified_frames+' 帧');
  if(m.review_attempts>1)details.unshift('云端复核 '+m.review_attempts+' 次');
  else if(m.recheck)details.unshift('已尝试补审');
  return '<article class="piece audit"><div><strong>'+esc(takeLabel(r.key))+'</strong>　'+badge(r.accepted?(r.selected===false?'已替换':m.cloud_pass===false?'待补审':'采用'):'退回',!r.accepted)+' 第 '+r.trial+' 次</div><p class="hint">'+esc(details.join(' · ')||'已检查首帧与面部构图')+'</p><button class="minor" data-take="'+i+'">'+(r.key.startsWith('voice-')?'试听':'查看')+'</button></article>'
 }).reverse().join('')
 return out+(list||'<p class="hint">目前没有这类记录。</p>');
}

function citation(row){
 const quote=row.excerpt||row.quote;
 const line=quote?'原文片段　'+quote:row.note?'依据　'+row.note:'';
 return line?'<p class="hint citation">'+esc(line)+'</p>':'';
}
function syncVision(){
 const enabled=$('recognize').checked;
 $('visionOption').hidden=!enabled;
 if(!enabled)$('cloud_identify').checked=false;
}
$('recognize').onchange=syncVision;
function chooseSubject(title){
 if($('artifact').value!==title){
  if($('artifact').value===exampleName&&$('question').value===exampleQuestion)$('question').value='';
  $('artifact').value=title;entryCase='auto';exampleName='';
  all('[data-case]').forEach(b=>b.classList.remove('chosen'));
 }
 shelf(false);updateSource();$('question').focus();
}
$('previewPhoto').onclick=async()=>{
 const file=$('image').files[0];if(!file)return;
 $('previewPhoto').disabled=true;$('usePhoto').hidden=true;
 $('photoHint').textContent='正在比对照片…';
 try{
  const result=await api('/api/identify',{image:await readPhoto(file)});
  if(file!==$('image').files[0])return;
  $('photoHint').textContent=result.message;
  if(result.subject){
   $('usePhoto').textContent='使用候选主题 · '+result.title;
   $('usePhoto').hidden=false;
   $('usePhoto').onclick=()=>chooseSubject(result.title);
  }
 }catch(e){$('photoHint').textContent=e.message}finally{$('previewPhoto').disabled=false}
};
let queryVersion=0,queryTimer;
async function showKnowledge(){
 const rev=++queryVersion;
 const term=$('kbSearch').value.trim(),host=$('kbGroups');
 try{
  const k=await api('/api/knowledge?q='+encodeURIComponent(term));
  if(rev!==queryVersion)return;
  $('kbMeta').textContent='共 '+k.subjects+' 个主题 · '+k.count+' 条资料　/　当前 '+k.groups.length+' 组　/　版本 '+k.version;
  host.replaceChildren();
  if(!k.groups.length)host.textContent='没有匹配的资料。请尝试展签原名，或在创作台补充机构来源。';
  for(const item of k.groups){
   const el=document.createElement('details');
   el.open=k.groups.length===1;
   const n=item.facts.filter(f=>f.held).length;
   el.innerHTML='<summary>'+esc(item.title)+'<small>'+(item.admission?'联网收录 · ':'')+item.facts.length+' 条'+(n?' · '+n+' 条暂缓':'')+'</small></summary>'+
    '<div class="kbLimits">'+(item.admission?'<p>'+esc(item.admission.scope)+'　'+esc(item.admission.time.slice(0,10))+'</p>':'')+item.limits.map(v=>'<p>'+esc(v)+'</p>').join('')+'</div>'+
    '<button class="minor">用此主题创作</button>'+
    item.facts.map(f=>'<article class="piece">'+badge(f.id+' '+f.kind,f.held)+badge(f.angle)+
     (f.held?badge('来源冲突 · 暂缓',true):'')+'<p>'+esc(f.claim)+'</p>'+citation(f)+
     (f.ref.url.startsWith('https://')?'<a href="'+esc(f.ref.url)+'" target="_blank" rel="noreferrer">'+esc(f.ref.publisher+' · '+f.ref.name)+' ↗</a>':esc(f.ref.name))+'</article>').join('');
   el.querySelector('button').onclick=()=>{$('knowledge').close();chooseSubject(item.title)};
   host.append(el);
  }
 }catch(e){if(rev===queryVersion)host.textContent=e.message}
}
$('navKnowledge').onclick=()=>{$('knowledge').showModal();$('kbSearch').focus();showKnowledge()};
$('kbClose').onclick=()=>$('knowledge').close();
$('kbSearch').oninput=()=>{clearTimeout(queryTimer);queryTimer=setTimeout(showKnowledge,160)};

function syncResearch(){
 $('researchNote').textContent=$('auto_research').checked?
 '没有手填出处时，按文物名查国博、故宫和文物局专题。DeepSeek 核验并复核后，保存通过的资料。':'本次仅使用本机资料和手填出处，仍由 DeepSeek 核验。';
}
$('auto_research').onchange=()=>{if(!$('auto_research').checked)$('strict_gallery').checked=false;syncResearch()};
$('strict_gallery').onchange=()=>{
 if(!$('strict_gallery').checked)return;
 $('auto_research').checked=true;$('style').value='档案纪实';$('cinema').checked=false;$('reuse').checked=false;syncResearch();setMode();
};
for(const id of ['cinema','style'])$(id).addEventListener('change',()=>{if($('cinema').checked||$('style').value!=='档案纪实')$('strict_gallery').checked=false});
$('onlyResearch').onclick=()=>submit('research');
function researchInfo(r){
 const choices=(r.catalogs||[]).map(c=>{
  const links=Object.entries(c.matches||{}).filter(([url])=>url.startsWith('https://')).map(([url,title])=>'<a rel="noreferrer" target="_blank" href="'+esc(url)+'">'+esc(title)+' ↗</a>').join('　');
  return '<p>'+esc(c.site)+' · '+esc(c.status)+'　'+(links||'没有匹配条目')+'</p>';
 }).join('');
 return '<div class="kbLimits">'+badge(r.status,r.status!=='已入库')+esc(r.source?.name||r.query||'')+choices+'<p>'+esc(r.reason||r.review||'')+'</p>'+(r.source?'<small>读取时间　'+esc(r.source.fetched)+'</small>':'')+'</div>';
}
