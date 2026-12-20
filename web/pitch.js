function scoreLabel(t){
 const m={S:'兴趣',Q:'提问',D:'深度',A:'视角',H:'反馈'};
 return Object.entries(t.features||{}).map(([k,v])=>(m[k]||k)+' '+Number(v).toFixed(2)).join(' · ');
}
(()=>{
 const box=$('pitchChoices'), note=$('pitchStatus'), field=$('pitch');
 const memo=document.createElement('aside');memo.id='pitchDirection';note.after(memo);
 let proposed=null;
 let version=0, choice='', submitting=false;
 const storeKey='studio.votes.1', angles=['历史沿革','工艺技术','艺术表现','民俗文化','当代价值'];
 let votes=[],previous=null,kept=true;
 try{
  const list=JSON.parse(localStorage.getItem(storeKey)||'[]');
  if(Array.isArray(list))votes=list.filter(v=>v&&typeof v.topic_id==='string'&&/^[a-f0-9]{16}$/.test(v.topic_id)&&['more','less'].includes(v.vote)&&Array.isArray(v.angles)&&v.angles.length&&v.angles.length<=5&&v.angles.every(k=>angles.includes(k))).slice(0,40).map(({topic_id,vote,angles})=>({topic_id,vote,angles}));
 }catch{kept=false}
 function showFeedback(){
  $('tasteSummary').hidden=!votes.length&&!previous;
  $('clearVotes').hidden=!votes.length;
  $('undoVotes').hidden=!previous;
  const on=$('myTaste').checked&&proposed?.feedback_enabled!==false;
  $('tasteCount').textContent=(kept?'本机':'本页临时')+'反馈 '+votes.length+' 条'+(on?'':'　·　本次不使用');
 }
 function updateVotes(next,undo=false){
  previous=undo?null:votes;
  votes=next.slice(0,40);
  try{if(votes.length)localStorage.setItem(storeKey,JSON.stringify(votes));else localStorage.removeItem(storeKey);kept=true}catch{kept=false}
  showFeedback();
  // 只重算本机预览。保留已经明确点选的题目，不替用户提交。
  if(proposed)preview(choice);
 }
 function vote(t,value){
  const old=votes.find(v=>v.topic_id===t.topic_id),list=votes.filter(v=>v.topic_id!==t.topic_id);
  if(old?.vote!==value)list.unshift({topic_id:t.topic_id,vote:value,angles:Object.keys(t.angles)});
  updateVotes(list);
 }
 $('clearVotes').onclick=()=>updateVotes([]);
 $('undoVotes').onclick=()=>{if(previous)updateVotes(previous,true)};
 showFeedback();
 const invalidate=()=>{
  version++;choice='';proposed=null;note.textContent='';box.replaceChildren();memo.replaceChildren();showFeedback();busy(false);
 };
 const mode=()=>{
  const prod=$('pitchProduce').checked;
  $('draftPitch').textContent=prod?'一键制作影片　↗':'生成剧本与分镜　↗';
  $('pitchHint').textContent=prod?'已选择出片，含模型生成与配音。再次提交前将确认。':'推荐仅在本机运行。剧本调用 DeepSeek，默认停在分镜，不生成视频。';
 };
 $('pitchProduce').checked=false;mode();
 $('pitchProduce').onchange=mode;
 for(const id of ['pitch','pitchAge','pitchLevel','pitchOccupation','pitchInterests','myTaste'])$(id).addEventListener('input',invalidate);
 function payload(){
  const text=field.value.trim();
  if(!text)throw Error('先写一件文物的名字，想问的问题可以留空。');
  return {text,topic_id:choice,history_context:$('myTaste').checked,votes:$('myTaste').checked?votes:[],profile:{age:+$('pitchAge').value||null,occupation:$('pitchOccupation').value.trim(),interests:$('pitchInterests').value.trim(),level:$('pitchLevel').value}};
 }
 function choose(id){
  choice=id;
  box.querySelectorAll('button.choice').forEach(el=>el.setAttribute('aria-pressed',String(el.dataset.topic===id)));
  showApproach();
 }
 function showApproach(){
  const res=proposed,t=res?.treatment;if(!t)return;
  const approach=t.directions?.[choice]||t;
  const style=approach.style;
  const picked=res.topics.find(s=>s.topic_id===choice)||res.topics[0];
  const angle=approach.angle;
  const focus=res.hand_question?res.matches?.[0]:picked;
  memo.replaceChildren();
  const heading=document.createElement('div');
  heading.innerHTML='<strong>预计采用　'+esc(style)+'</strong>　'+esc(angle)+'　·　'+esc(t.depth)+'<br><small>'+esc(t.hints.join('，'))+'</small>';
  memo.append(heading);
  const original=document.createElement('p');
  original.textContent=res.hand_question?'原问　'+res.question:choice?'已固定　'+picked.question:picked?'自动选题　'+picked.question:'';
  heading.append(original);
  if(approach.analogy){
   const method=document.createElement('div');method.className='method';
   const lens=document.createElement('b');lens.textContent=approach.lens;
   method.append(lens,document.createTextNode(approach.analogy));heading.append(method);
  }
  const weights=Object.entries(res.weights||{}).filter(([,v])=>v>0);
  if(weights.length&&res.topics.length){
   const names={S:'兴趣相似度',A:'视角匹配',D:'讲解深度',Q:'提问相似度',H:'最近反馈'};
   const why=document.createElement('details'), title=document.createElement('summary');
   why.className='whyOrder';title.textContent=res.hand_question?'延伸题如何排序':'为什么这样推荐';why.append(title);
   const body=document.createElement('div');body.className='rankWeights';
   for(const [key,w] of weights.sort((a,b)=>b[1]-a[1])){
    const tip=document.createElement('div'),bar=document.createElement('meter'),v=document.createElement('span');
    bar.min=0;bar.max=1;bar.value=w;bar.setAttribute('aria-label',names[key]||key);
    v.textContent=(100*w).toFixed(1)+'%';
    tip.append(document.createTextNode(names[key]||key),bar,v);body.append(tip);
   }
   const info=document.createElement('small');
   info.textContent=(res.hand_question?'原问单独查证。这里只对延伸题排序。':'')+
    '权重表示各项在初排中的占比，不代表你喜欢某题的概率。'+
    (res.topics.length>1?'后续建议还会减少题意和依据重叠。':'')+(choice?'你固定的题目优先。':'');
   why.append(body,info);memo.append(why);
  }
  if(!focus)return;
  const ref=document.createElement('details'),label=document.createElement('summary');
  label.textContent=(res.hand_question?'按原问找到的相似材料':'查看分问和选题依据')+'　'+focus.evidence.join(' · ');
  ref.append(label);
  if(!res.hand_question)for(const part of focus.required||[]){
   const row=document.createElement('p');row.textContent='要回答　'+part.ask+'　'+part.ids.join(' · ');ref.append(row);
  }
  for(const e of focus.evidence){
   const row=document.createElement('p');row.textContent=e+'　'+t.references[e];ref.append(row);
  }
  if(res.hand_question){const explain=document.createElement('small');explain.textContent='相似度只用于查找线索，提交后才会逐项核验。';ref.append(explain)}
  memo.append(ref);
 }
 function busy(on){
  $('previewTopics').disabled=$('draftPitch').disabled=on||submitting;
 }
 async function preview(pinned=choice){
  invalidate();choice=pinned;const rev=version;
  busy(true);
  try{
   const p=payload();
   note.textContent='正在比对本机史料和兴趣，首次加载模型需要几秒…';
   const res=await api('/api/recommend',p);if(rev!==version)return;
   const topics=res.topics||[];
   if(pinned&&!topics.some(t=>t.topic_id===pinned))throw Error('当前未找到已固定题目。');
   proposed=res;showApproach();showFeedback();
   note.textContent=res.subject+'　·　'+mins(res.duration)+'　·　'+res.status+'　·　'+
    (res.hand_question?'保留原问。'+(topics.length?'下列仅为延伸题。':'暂无其他延伸题。'):!topics.length?'暂时没有适合的馆藏题。':'从 '+res.count+' 题中选出。点选可固定题目，再次点击恢复自动。正式提交会重新核验。');
   topics.forEach((t,i)=>{
    const el=document.createElement(res.hand_question?'article':'button');el.className='choice';
    if(!res.hand_question){
     el.type='button';el.dataset.topic=t.topic_id;el.setAttribute('aria-pressed','false');
     el.onclick=()=>choose(choice===t.topic_id?'':t.topic_id);
    }
    const tag=res.hand_question?'关联 '+(i+1):res.retained===t.topic_id?'保留选项':i?'备选 '+i:'首选';
    el.innerHTML='<span>'+tag+'　/　'+esc(t.depth_label)+'　·　'+esc(Object.keys(t.angles).join(' × '))+'</span><strong>'+esc(t.question)+'</strong><small>'+esc(t.evidence.join(' · '))+'　'+esc(scoreLabel(t))+'</small>';
    el.title=t.reason||'';
    if(!res.feedback_enabled){box.append(el);return}
    const card=document.createElement('div'),bar=document.createElement('div');
    card.className='choiceCard';bar.className='choiceVotes';
    const mark=votes.find(v=>v.topic_id===t.topic_id)?.vote;
    for(const [value,label] of [['more','更想看'],['less','少推荐']]){
     const action=document.createElement('button');
     action.type='button';action.textContent=label;action.dataset.vote=value;
     action.setAttribute('aria-label',label+' · '+t.question);
     action.setAttribute('aria-pressed',String(mark===value));
     action.onclick=()=>vote(t,value);bar.append(action);
    }
    card.append(el,bar);box.append(card);
   });
   if(pinned)choose(pinned);
  }catch(e){
   if(rev===version){
    note.textContent=e.message;
    if(pinned){
     proposed=null;box.replaceChildren();memo.replaceChildren();
     const retry=document.createElement('button');
     retry.type='button';retry.textContent='取消固定并重新推荐';retry.onclick=()=>preview('');
     memo.append(retry);note.textContent+='　已保留手选题，未切换至自动选题。';
    }
   }
  }
  finally{if(rev===version){busy(false);if(pinned&&!proposed)$('draftPitch').disabled=true}}
 }
 $('previewTopics').onclick=()=>preview();
 api('/api/storyboards').then(samples=>{
  const host=$('pitchExamples');
  if(!Array.isArray(samples)||!samples.length||!host)return;
  host.hidden=false;
  host.querySelector('summary').textContent=samples.length===4?'看四种讲法的关键镜头':'看已有的分镜示例';
  let saved=null;
  const undo=document.createElement('button');
  undo.type='button';undo.hidden=true;undo.textContent='恢复原输入';
  undo.onclick=()=>{if(saved!==null){field.value=saved;saved=null;undo.hidden=true;invalidate();field.focus()}};
  for(const s of samples){
   const item=document.createElement('article'), link=document.createElement('a'),use=document.createElement('button');
   link.href='/?job='+encodeURIComponent(s.id)+'&tab=shots&shot='+s.shot;
   link.target='_blank';link.rel='noopener';
   const tag=document.createElement('small'),title=document.createElement('strong'),detail=document.createElement('span');
   tag.textContent=s.genre+'　/　'+s.count+' 镜';title.textContent=s.object+' ↗';
   detail.textContent='第 '+s.shot+' 镜 · '+s.feature;
   link.append(tag,title,detail);
   use.type='button';use.textContent='填入示例问题';use.setAttribute('aria-label',use.textContent+' · '+s.object);
   use.onclick=()=>{
    if(submitting)return;
    if(saved===null)saved=field.value;
    undo.hidden=false;field.value=s.prompt;
    $('pitchProduce').checked=false;mode();invalidate();
    field.focus();note.textContent='已填入示例。可改成自己的问题，当前只做剧本与分镜。';
   };
   item.append(link,use);$('exampleCards').append(item);
  }
  host.append(undo);
 }).catch(()=>{});
 $('draftPitch').onclick=async()=>{
  if(submitting)return;
  submitting=true;
  busy(true);
  try{
   const p=payload();
   p.mode=$('pitchProduce').checked?'produce':'plan';
   if(p.mode==='produce'&&!confirm('此操作将进入正式视频制作，可能调用付费接口。确认生成影片？'))return;
   $('pitchProduce').checked=false;mode();
   note.textContent='正在创建独立任务…';
   const result=await api('/api/pitch',p);
   note.textContent=result.mode==='plan'?'已提交剧本与分镜，不启动视频生成。':'已确认正式制作。';
   pane='logs';await select(result.id);$('screen').scrollIntoView({behavior:'smooth',block:'center'});
  }catch(e){note.textContent=e.message}
  finally{submitting=false;busy(false)}
 };
 field.addEventListener('keydown',e=>{if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)&&!e.isComposing){e.preventDefault();$('previewTopics').click()}});
})();
