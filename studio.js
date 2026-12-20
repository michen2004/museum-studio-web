'use strict';

const byId = id => document.getElementById(id);
const el = (tag, content, cls) => {
  const node = document.createElement(tag);
  if (content !== undefined) node.textContent = content;
  if (cls) node.className = cls;
  return node;
};
const button = (label, action, cls) => {
  const btn = el('button', label, cls);
  btn.type = 'button';
  btn.addEventListener('click', action);
  return btn;
};
const pad = n => String(n).padStart(2,'0');
const clock = f => pad(Math.floor(f/1440)) + ':' + pad(Math.floor(f/24)%60) + ':' + pad(f%24);
const {subjects, names, levels, shots, sources} = catalog;
const relatedShots = {
  '3728110974d4f72b':[6,8,13,19], '6909b7720e504398':[2,18], 'e4c50df7095fb23c':[5,16],
  '5c386e7010812cac':[5,13,16], '253833831098b007':[2,5], '2ff5a6b7630277d2':[10,12,13],
  '600b5cf76f8d8016':[2,18]
};
const bridge = subjects.find(s => s.name === '赵州桥');
let subject = 0, likes = [0,1], depth = 1, votes = [];
let noticeTimer;
function notice(text) {
  const box = byId('status');
  box.textContent = text;
  box.classList.add('visible');
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => box.classList.remove('visible'), 2500);
}

function evidence(sub, refs) {
  const group = el('div',undefined,'evidence');
  for (const key of refs) {
    const fact = sub.facts[key], src = sources[fact.src];
    const row = el('div'), label = el('code',key), body = el('p',fact.text);
    const link = el('a',src.publisher + ' ↗');
    link.href = src.url;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    body.append(' ',link);
    row.append(label,body);
    group.append(row);
  }
  return group;
}

function vote(item, value) {
  const previous = votes.find(([id]) => item.id === id);
  votes = votes.filter(([id]) => item.id !== id);
  const undo = previous?.[1] === value;
  if (!undo) votes.unshift([item.id,value]);
  votes = votes.slice(0,40);
  update();
  notice(undo ? '已撤销这条反馈' : '已记录「' + (value > 0 ? '更想看' : '少推荐') + '」，已重新排序');
  const target = document.querySelector('[data-topic="' + item.id + '"] .votes button:nth-child(' + (value > 0 ? 1 : 2) + ')');
  (target || byId('clear')).focus({preventScroll:true});
}

function scorePanel(item, weights) {
  const details = el('details',undefined,'reason');
  const table = el('table');
  const header = el('tr');
  ['信号','本题得分','当前权重'].forEach(v => header.append(el('th',v)));
  table.append(header);
  for (const [k,w] of Object.entries(weights)) {
    const row = el('tr');
    row.append(el('td',({S:'兴趣语义',A:'视角匹配',D:'讲解深度',H:'历史反馈'})[k]),
      el('td',item.features[k].toFixed(3)),el('td',(100*w).toFixed(1)+'%'));
    table.append(row);
  }
  details.append(el('summary','为什么推荐这道题？'),table,
    el('p','加权初排分 ' + item.score.toFixed(4) + '。备选还会考虑题意和依据重合度。'));
  return details;
}

function topic(sub, item, rank, weights, open) {
  const card = el('details',undefined,'topic');
  card.dataset.topic = item.id;
  const head = el('summary');
  head.append(el('span',['首选','备选 1','备选 2'][rank],'rank'),el('strong',item.q));
  const body = el('div',undefined,'info');
  const meta = el('div',undefined,'meta');
  meta.append(el('span',item.tags.join(' · ') + '　/　' + levels[item.depth]),
    el('span','初排分 ' + item.score.toFixed(4)));
  body.append(meta);
  if (item.parts.length > 1) body.append(el('p','分问　'+item.parts.join('　·　'),'parts'));
  body.append(evidence(sub,item.refs));
  if (sub === bridge) {
    const match = el('div',undefined,'related');
    match.append(el('span','对应分镜'));
    for (const number of relatedShots[item.id] || []) {
      const link = el('a',pad(number) + ' ' + shots[number-1].label);
      link.href = '#shot-' + number;
      link.addEventListener('click', e => {
        e.preventDefault();
        openShot(number);
      });
      match.append(link);
    }
    body.append(match);
  }
  const connection = {'赵州桥':['bridge','桥上的四处留白'],'阳陵虎符':['tally','两半虎符'],'黑夫木牍家书':['letter','再念一遍']}[sub.name];
  if(connection){
    const link=el('a','▶ 同题材成片《'+connection[1]+'》与剧本 →','film-shortcut');
    link.href='films.html#'+connection[0];
    body.append(link);
  }
  const row = el('div',undefined,'tools'), group = el('div',undefined,'votes');
  const mark = votes.find(([id]) => id === item.id)?.[1];
  for (const v of [1,-1]) {
    const btn = button(v>0 ? '＋ 更想看' : '− 少推荐', () => vote(item,v));
    btn.setAttribute('aria-pressed',String(mark===v));
    btn.title = mark===v ? '再次点击撤销' : item.q;
    group.append(btn);
  }
  row.append(scorePanel(item,weights),group);
  body.append(row);
  card.append(head,body);
  card.open = open;
  return card;
}

function update() {
  const sub = subjects[subject];
  byId('subject').value = String(subject);
  Array.from(byId('interests').children).forEach((b,i) => {
    const ix = likes.indexOf(i);
    b.setAttribute('aria-pressed',String(ix>=0));
    b.firstChild.textContent = ix < 0 ? '＋' : String(ix+1);
    b.setAttribute('aria-label',names[i]+(ix>=0 ? '，第'+(ix+1)+'兴趣' : ''));
  });
  Array.from(byId('level').children).forEach((b,i) => b.setAttribute('aria-pressed',String(depth===i)));
  const {top,weights,tags} = rankTopics(subject,likes,depth,votes);
  byId('swap').disabled = likes.length < 2;
  byId('glance').textContent = '首选  ·  '+top[0].q;
  byId('hint').textContent = likes.length===2
    ? '以'+tags[0]+'为主，兼顾'+tags[1]+'。再选一项会替换第二兴趣。'
    : '当前偏好'+tags[0]+'，可再选一项补充兴趣。';
  byId('selectedName').textContent = sub.name;
  byId('count').textContent = '从 ' + sub.items.length + ' 道候选题中选出 3 道';
  const list = byId('topics');
  list.replaceChildren(...top.map((t,i) => topic(sub,t,i,weights,!i)));
  byId('feedback').textContent = votes.length ? '已记住本页的 ' + votes.length + ' 条反馈' : '点开备选题，查看对应史料和得分';
  byId('clear').hidden = !votes.length;
}

subjects.forEach((sub,i) => byId('subject').append(new Option(sub.name,i)));
byId('subject').onchange = e => {subject = Number(e.target.value); update();};
names.forEach((name,i) => {
  const b = button('',() => {
    if (likes.includes(i)) {
      if (likes.length===1) return notice('先选另一个兴趣，再取消这一项');
      likes = likes.filter(x => x!==i);
    } else likes = [likes[0], i];
    update();
  });
  b.append(el('span'),name);
  byId('interests').append(b);
});
levels.forEach((name,i) => byId('level').append(button(name,() => {depth=i;update();})));
byId('swap').onclick = () => { likes.reverse(); update(); };
byId('reset').onclick = () => {
  likes=[0,1]; depth=1; votes=[]; subject=0; update(); notice('已恢复初始推荐');
};
byId('clear').onclick = () => {
  votes=[]; update(); byId('reset').focus({preventScroll:true}); notice('反馈已清空');
};
update();

let index=0, playing=false, frame=0, startTime, startFrame, timer;
const screenImage = byId('screen');
const rail = byId('rail');
const frameSrc = n => 'frames/'+pad(n)+'.jpg';
const focusShot = number => {
  const active = rail.children[number-1];
  Array.from(rail.children).forEach(b => b.removeAttribute('aria-current'));
  active.setAttribute('aria-current','step');
  rail.scrollLeft = active.offsetLeft - (rail.clientWidth - active.offsetWidth)/2;
};

function show(i) {
  index = i;
  const shot = shots[i];
  screenImage.src = frameSrc(shot.index);
  screenImage.alt = '第' + shot.index + '镜 · ' + shot.label + ' · ' + shot.camera;
  byId('prev').disabled = i===0;
  byId('next').disabled = i===shots.length-1;
  const article = byId('script');
  const stats = el('div',undefined,'stats');
  stats.append(el('span',pad(shot.index)+' / 19　'+shot.kind),el('time',clock(shot.start)+' – '+clock(shot.end)));
  const beats=el('ol');
  for (const beat of shot.beats) {
    const li=el('li');
    li.append(el('time',clock(beat.start)),el('span',beat.text));
    beats.append(li);
  }
  const fields=el('dl');
  for(const [label,value] of [['机位',shot.camera],['转场',shot.transition],['音效',shot.sound]]) {
    fields.append(el('dt',label),el('dd',value));
  }
  article.replaceChildren(stats,el('h3',shot.label),el('small','旁白　·　'+shot.emotion),
    el('blockquote',shot.lines.map(l=>l.text).join(' ')),el('small','动作节拍'),beats,fields,
    el('small','本镜依据'),evidence(bridge,shot.evidence));
  const more=el('a','查看本镜完整调度 ↗','all');
  more.href='atlas.html#s'+(i+1);
  article.append(more);
  focusShot(i+1);
}
function currentTime() {
  byId('counter').textContent = clock(frame).slice(0,5)+' / 02:30';
  const beats=shots[index].beats;
  Array.from(byId('script').querySelectorAll('li')).forEach((li,i) =>
    li.classList.toggle('on',frame>=beats[i].start && frame<beats[i].end));
}
function pause() {
  clearInterval(timer);
  playing=false;
  byId('play').textContent=frame>=3600?'↻ 重新翻页':'▶ 按时长翻页';
}
function jump(i, hash=true) {
  if(i<0 || i>=shots.length) return;
  frame=shots[i].start;
  pause(); show(i); currentTime();
  if(hash) history.replaceState(null,'','#shot-'+(i+1));
}
function openShot(number) {
  jump(number-1);
  byId('board').scrollIntoView();
}
function tick() {
  frame=Math.min(3600,startFrame+Math.floor((performance.now()-startTime)*24/1000));
  if (index < shots.length-1 && frame >= shots[index].end) {
    let next=index+1;
    while (next<shots.length-1 && frame>=shots[next].end) next++;
    show(next);
    history.replaceState(null,'','#shot-'+(index+1));
  }
  currentTime();
  if(frame===3600) pause();
}
byId('play').onclick=()=>{
  if(playing) return pause();
  if(frame===3600) jump(0);
  startTime=performance.now(); startFrame=frame; playing=true;
  timer=setInterval(tick, 60);
  byId('play').textContent='Ⅱ 暂停翻页';
};
byId('prev').onclick=()=>jump(index-1);
byId('next').onclick=()=>jump(index+1);
shots.forEach((s,i) => {
  const thumb=button('',()=>jump(i));
  const image=el('img');
  image.loading='lazy'; image.src=frameSrc(i+1); image.alt='';
  thumb.title=s.label;
  thumb.setAttribute('aria-label','第 '+(i+1)+' 镜　'+s.label);
  thumb.append(image,el('span',pad(i+1)));
  rail.append(thumb);
});
document.addEventListener('keydown',e=>{
  if (e.altKey || e.ctrlKey || e.metaKey || !['ArrowLeft','ArrowRight'].includes(e.key) ||
      e.target.matches('select, input, textarea') || e.target.closest('#choose')) return;
  const rect=byId('screen').getBoundingClientRect();
  if(rect.bottom<0 || rect.top>innerHeight*0.66) return;
  e.preventDefault();
  jump(index+(e.key==='ArrowRight'?1:-1));
});
document.addEventListener('visibilitychange',()=>{if(document.hidden)pause();});
document.addEventListener('scroll',()=>{
  if(playing && byId('board').getBoundingClientRect().top >= innerHeight) pause();
},{passive:true});
window.addEventListener('resize',()=>focusShot(index+1));
function syncHash() {
  const match=/^#shot-(\d{1,2})$/.exec(location.hash);
  if(match && +match[1]>0 && +match[1]<=shots.length) openShot(+match[1]);
  else if(location.hash==='#choose') pause();
}
jump(0,false);
syncHash();
window.addEventListener('hashchange',syncHash);
