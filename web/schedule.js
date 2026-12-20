/* 逐镜调度，只在用户选择镜号时切换静态分镜。 */
(()=>{
 const panel=$('shotSchedule');
 let revision=0,teardown=()=>{};
 let jumped=false;
 function stamp(f,fps){
  const t=Math.max(0,Math.floor(f/fps)),z=n=>String(n).padStart(2,'0');
  return z(Math.floor(t/60))+':'+z(t%60)+'.'+z(f%fps);
 }
 function elem(tag,cls,txt){
  const el=document.createElement(tag);if(cls)el.className=cls;
  if(txt!=null)el.textContent=txt;return el;
 }
 function button(txt,fn){
  const el=elem('button','',txt);
  el.type='button';el.onclick=fn;return el;
 }
 window.attachSchedule=function(j){
  teardown();
  const rev=++revision;
  panel.replaceChildren();panel.hidden=true;
  if(!j?.draft_only||j.state!=='planned'||j.book?.summary?.blocking||!j.book?.shots?.length)return;
  const book=j.book,rows=book.shots,fps=book.fps,n=rows.length;
  const estimate=book.summary?.voice;
  panel.hidden=false;
  const open=button('逐镜查看　→',start);
  const top=elem('div','guideTop'),desc=elem('span','',n+' 镜　·　'+book.duration+' 秒　·　静态分镜');
  const link=elem('a','','完整图册 ↗');
  link.href=filename(j.id,'storyboard.html');link.target='_blank';link.rel='noopener';
  const expand=button('对照看图',async()=>{
   if(view.hidden)await start();
   if(view.hidden||rev!==revision||desk.open)return;
   desk.showModal();desk.classList.add('paired');dock.append(view);show(at);
   document.body.classList.add('deskOpened');
  });
  top.append(open,expand,desc,link);panel.append(top);
  if(estimate)panel.append(elem('div','cueBoundary','预计旁白 '+estimate.voice_seconds.toFixed(1)+' 秒　·　约 '+estimate.rate.toFixed(2)+' 字/秒　·　最长留白 '+estimate.max_gap.toFixed(2)+' 秒　·　待录音复核'));
  const view=elem('div','frameDesk');view.hidden=true;panel.append(view);
  const ruler=elem('div','cutRuler');
  const stage=elem('div','beatCard'),directions=elem('div','guideTop');
  const marker=elem('span','stamp');
  const desk=elem('dialog','reviewDesk'),deskTop=elem('header','deskHeader'),canvas=elem('div','deskCanvas');
  const large=elem('img'),dock=elem('section','deskDock'),count=elem('span','deskTime');
  desk.setAttribute('aria-label','静态分镜与剧本对照');
  const close=button('关闭　×',()=>desk.close());
  deskTop.append(elem('strong','',book.title),count,close);
  const hint=elem('small','deskHint','静态分镜　·　← → 切换镜头　·　Esc 退出');
  canvas.append(large,hint);desk.append(deskTop,canvas,dock);document.body.append(desk);
  desk.addEventListener('close',()=>{
   if(rev!==revision)return;
   panel.append(view);document.body.classList.remove('deskOpened');center();expand.focus();
  });
  desk.addEventListener('keydown',e=>{
   if(e.defaultPrevented||e.ctrlKey||e.metaKey||e.altKey)return;
   if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();show(at+(e.key==='ArrowRight'?1:-1))}
  });
  let at=-1,pictures=[],generators=[];
  function center(){
   if(at>=0&&ruler.clientWidth&&ruler.scrollWidth>ruler.clientWidth)
     ruler.scrollLeft+=generators[at].getBoundingClientRect().left-ruler.getBoundingClientRect().left-(ruler.clientWidth-generators[at].offsetWidth)/2;
  }
  const observer=new ResizeObserver(center);observer.observe(ruler);
  teardown=()=>{
   observer.disconnect();if(desk.open)desk.close();desk.remove();
   document.body.classList.remove('deskOpened');
  };
  const back=button('← 上一镜',()=>show(at-1)),next=button('下一镜 →',()=>show(at+1));
  directions.append(back,marker,next);
  rows.forEach((s,i)=>{
   const el=button(String(i+1),()=>show(i));el.style.flexGrow=s.frames;
   el.title=stamp(s.start,fps)+'　'+s.label;
   el.setAttribute('aria-label','第 '+(i+1)+' 镜 '+s.label);
   el.dataset.type=s.actor?'actor':s.plate?'plate':s.role;
   ruler.append(el);generators.push(el);
  });
  ruler.setAttribute('aria-label','按时长排列的镜号');
  ruler.onkeydown=e=>{
   if(!['ArrowLeft','ArrowRight'].includes(e.key))return;
   e.preventDefault();show(at+(e.key==='ArrowRight'?1:-1));generators[at].focus();
  };
  const answers=elem('div','dramaLinks');
  for(const a of book.answers||[]){
   const line=elem('div');
   line.append(elem('span','',a.ask));
   for(const k of a.shots)line.append(button('镜 '+k,()=>show(k-1)));
   answers.append(line);
  }
  view.append(ruler,directions,stage,answers);
  async function start(){
   if(!view.hidden){
    view.hidden=true;open.textContent='逐镜查看　→';
    if(rev===revision){
     const cover=elem('a','bookLink');cover.href=link.href;cover.rel='noopener';cover.target='_blank';
     const image=elem('img');image.src=filename(j.id,'storyboard.jpg');image.alt='分镜图预览';
     cover.append(image,elem('span','','打开全部 '+n+' 镜 ↗'));$('screen').replaceChildren(cover);
    }return;
   }
   if(!pictures.length){
    expand.disabled=open.disabled=true;open.textContent='载入静态图…';
    try{
     const res=await fetch(link.href,{credentials:'same-origin'});
     if(!res.ok)throw Error('无法读取图册');
     // 仅提取本机生成的 JPEG 数据。绝不插入图册的 HTML、URL 或脚本。
     const body=await res.text();if(rev!==revision)return;
     const urls=Array.from(body.matchAll(/<img\b[^>]*?\bsrc="(data:image\/jpeg;base64,[a-zA-Z0-9+/=]+)"/g),m=>m[1]);
     if(urls.length!==rows.length)throw Error('图册镜数与剧本不一致');
     pictures=urls;
    }catch(e){desc.textContent=e.message+'，可查看右侧原图册';open.textContent='重试';return}
    finally{expand.disabled=open.disabled=false}
   }
   view.hidden=false;open.textContent='返回总览　↑';show(at<0?0:at);
  }
  function show(i){
   if(rev!==revision||view.hidden||i<0||i>=n)return;
   at=i;
   const s=rows[at],container=elem('div','focusBoard'),picture=elem('img');
   picture.src=pictures[at];picture.alt='第 '+s.index+' 镜 '+s.label;container.append(picture);$('screen').replaceChildren(container);
   generators.forEach((x,k)=>x.setAttribute('aria-pressed',String(k===at)));
   center();
   if(desk.open){
    large.src=picture.src;large.alt=picture.alt;
    count.textContent=(i+1)+' / '+n+'　'+s.preview_kind;
    hint.textContent=s.preview_kind+'　·　← → 切换镜头　·　Esc 退出';
    dock.scrollTop=0;
   }
   marker.textContent=stamp(s.start,fps)+' – '+stamp(s.end,fps)+'　/　'+(s.frames/fps).toFixed(1)+' 秒';
   back.disabled=i===0;next.disabled=i+1===n;
   const track=elem('div','voiceTrack');
   for(const l of s.lines){
    const bar=elem('span');bar.style.left=(l.start-s.start)*100/s.frames+'%';bar.style.width=(l.end-l.start)*100/s.frames+'%';track.append(bar);
   }
   if(Number.isFinite(s.focus_frame)){
    const tick=elem('i');tick.style.left=100*(s.focus_frame-s.start)/s.frames+'%';tick.title=s.focus+' '+stamp(s.focus_frame,fps);track.append(tick);
   }
   stage.replaceChildren(elem('h3','',s.index+'　'+s.label+'　·　'+s.size),track);
   for(const l of s.lines){
    const phrase=elem('p','phrase');
    phrase.append(elem('b','',l.speaker+'　'),document.createTextNode(l.text));
    stage.append(phrase,elem('small','',stamp(l.start,fps)+' – '+stamp(l.end,fps)+(l.estimated?'　预估　':'　时码　')+(l.rate?l.rate.toFixed(2)+' 字/秒　':'')+l.tone));
   }
   if(!s.lines.length)stage.append(elem('small','','本镜无人声'));
   const beats=elem('div','motionBars');
   for(const step of s.beats){
    const row=elem('div');
    row.append(elem('time','',stamp(step.start,fps)),elem('span','',step.text));
    beats.append(row);
   }
   stage.append(beats);
   if(s.actor){
    const last=rows.slice(0,at).reverse().find(row=>row.actor===s.actor);
    const upcoming=rows.slice(at+1).find(row=>row.actor===s.actor);
    if(last||upcoming){
     const links=elem('div','dramaLinks actorCuts');
     links.append(elem('b','',s.actor+' · 接戏　'));
     if(last)links.append(button('← 上次出镜 '+last.index,()=>show(last.index-1)));
     if(upcoming)links.append(button('下次出镜 '+upcoming.index+' →',()=>show(upcoming.index-1)));
     if(last?.beats?.length)links.append(elem('p','cueLine','第'+last.index+'镜落幅　'+last.beats.at(-1).text));
     if(s.bridge_note)links.append(elem('p','cueBoundary','接戏建议　'+s.bridge_note));
     stage.append(links);
    }
   }
   for(const [label,value] of [['机位',s.camera],['视向',s.axis],['情绪',s.emotion],['转场',s.transition],['声音',s.sound]]){
    if(value)stage.append(elem('p','cueLine',label+'　'+value));
   }
   if(s.boundary)stage.append(elem('p','cueBoundary',s.boundary));
   const facts=(j.dossier?.approved||[]).filter(x=>s.evidence.includes(x.id));
   if(facts.length){
    const sources=elem('details','cueFacts');sources.append(elem('summary','','核对本镜依据　'+s.evidence.join(' · ')));
    for(const x of facts)sources.append(elem('p','',x.id+'　'+x.claim));stage.append(sources);
    for(const q of (book.answers||[]).flatMap(a=>a.supporting_quotes||[])){
     if(q.shot===s.index)sources.append(elem('p','','终审补核　「'+q.quote+'」　'+q.why));
    }
   }
   desc.textContent='第 '+(at+1)+' / '+n+' 镜 · '+s.preview_kind;
   panel.dataset.shot=String(at+1);
   if(selected===j.id&&pane==='shots'){
    openingQuery.set('job',j.id);openingQuery.set('shot',String(at+1));rememberSelection();
   }
  }
  const first=Number(openingQuery.get('shot'));
  if(!jumped&&openingQuery.get('job')===j.id&&openingQuery.get('tab')==='shots'&&Number.isInteger(first)&&first>=1&&first<=n){
   jumped=true;at=first-1;
   start().then(()=>{if(rev===revision&&!view.hidden)panel.scrollIntoView({block:'center'})});
  }
 };
 if(typeof current!=='undefined'&&current)window.attachSchedule(current);
})();
