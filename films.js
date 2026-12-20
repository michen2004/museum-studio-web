'use strict';

const $ = id => document.getElementById(id);
const add = (tag, text, className) => {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  return node;
};
const pad = n => String(n).padStart(2, '0');
const mmss = s => pad(Math.floor(s/60))+':'+pad(Math.floor(s%60));
const time = f => mmss(f/24)+'.'+pad(f%24);
const file = (film, name) => 'films/'+film.slug+'/'+name;
const video = $('player');
const buttons = ['onair','dialogue','story'];
let film, index = -1, pending = null;
const link = (label, href, cls) => {
  const a=add('a',label,cls);
  a.href=href;
  return a;
};

function collection() {
  for (const [i, movie] of films.entries()) {
    const href = '#'+movie.slug;
    const card = add('article',null,'work');
    const photo = link(null,href,'still');
    const cover = add('img');
    cover.alt = movie.title+' · 成片画面';
    cover.width=1280; cover.height=720;
    cover.src = file(movie,'cover.webp');
    photo.setAttribute('aria-label','观看《'+movie.title+'》');
    photo.append(cover,add('span',pad(i+1)+'　/　'+movie.mode,'category'),add('span','▶','watch'),add('time',mmss(movie.seconds)));
    const title = add('div',null,'name');
    const h2 = add('h2');
    h2.append(link(movie.title,href));
    title.append(h2,add('small',movie.object));
    const links = add('div',null,'choices');
    links.append(link('观看成片　→',href),link('剧本',href+'/script'),link(movie.shots.length+' 镜分镜',href+'/board'));
    // Only an explicit click on the still or watch link starts playback.
    for (const launch of [photo,links.firstElementChild]) {
      launch.addEventListener('click',e=>{
        if(e.ctrlKey || e.shiftKey || e.metaKey || e.altKey || e.button!==0) return;
        e.preventDefault();
        history.pushState(null,'',href);
        navigate();
        video.play().catch(()=>{ /* Native controls remain available. */ });
      });
    }
    card.append(photo,title,add('p',movie.summary),links);
    $('grid').append(card);
    $('switches').append(link(movie.title,href));
  }
}

function still(shot) {
  const offset=shot.index-1;
  const tile=add('span',null,'strip col'+(offset%4)+' row'+Math.floor(offset/4));
  const image=add('img');
  image.alt='第 '+shot.index+' 镜取帧 · '+shot.label;
  image.src=file(film,'shots.webp');
  tile.append(image);
  return tile;
}

function lines(shot) {
  const box=add('span',null,'lines');
  if(!shot.lines.length) box.append(add('small',shot.caption ? '字卡　'+shot.caption : '本镜无台词'));
  for (const line of shot.lines) {
    const who=add('span',line.speaker,'who');
    if(line.tone) who.append(add('small','　'+line.tone));
    box.append(who,add('span',line.text,'sentence'));
  }
  return box;
}

function shotTitle(shot) {
  const row=add('span',null,'cue');
  row.append(add('b',pad(shot.index)+'　'+shot.label),add('time',time(shot.start)+' – '+time(shot.end)));
  return row;
}

function lists() {
  const script=$('scriptlist'), board=$('storylist');
  script.replaceChildren(add('p','点台词跳至对应镜头。时间码末两位为帧，每秒 24 帧。','guide'));
  board.replaceChildren(add('p','每镜取自该镜中间帧。点画面定位成片并查看动作和机位。','guide'));
  const tiles=add('div',null,'tiles');
  board.append(tiles);
  for (const shot of film.shots) {
    const text=add('button',null,'entry');
    const tile=add('button',null,'entry');
    text.append(shotTitle(shot),lines(shot));
    tile.append(still(shot),add('span',pad(shot.index)+'　'+shot.label),add('time',time(shot.start)));
    text.onclick=tile.onclick=()=>seek(shot.index-1,true);
    script.append(text);
    tiles.append(tile);
  }
}

function showShot(i) {
  if(i===index || !film || !film.shots[i]) return;
  index=i;
  const shot=film.shots[i];
  const view=$('now');
  $('pos').textContent='第 '+pad(i+1)+' 镜　/　'+film.shots.length;
  $('before').disabled=!i;
  $('after').disabled=i===film.shots.length-1;
  const top=add('div',null,'overview');
  const detail=add('div');
  detail.append(add('b',shot.kind),add('p',shot.camera));
  top.append(still(shot),detail);
  const fields=add('dl');
  const labels={frame:'画面', action:'动作',emotion:'情绪',performance:'表演',sound:'声音',caption:'字卡',history:'说明'};
  for(const [key,label] of Object.entries(labels)){
    if(!shot[key] || (key==='action' && shot.action===shot.frame) || (key==='caption' && !shot.lines.length)) continue;
    fields.append(add('dt',label),add('dd',shot[key]));
  }
  view.replaceChildren(shotTitle(shot),top,lines(shot),fields);
  if(shot.evidence?.length) {
    for(const k of shot.evidence) {
      const p=add('p',null,'proof');
      p.append(add('code',k),' '+film.facts[k].claim);
      view.append(p);
    }
  } else view.append(add('p','本镜为情境演绎或创作说明。','guide'));
  view.scrollTop=0;
  for(const id of ['scriptlist','storylist']) {
    const entries=$(id).querySelectorAll('.entry');
    $(id).querySelector('[aria-current]')?.removeAttribute('aria-current');
    entries[i].setAttribute('aria-current','step');
  }
}

function selectTab(key) {
  for(const id of buttons) {
    const b=$(id);
    b.setAttribute('aria-pressed',String(id===key));
    $(b.getAttribute('aria-controls')).hidden=id!==key;
  }
  const box=$( $(key).getAttribute('aria-controls') );
  const target=box.querySelector('[aria-current]');
  if(target) box.scrollTop=target.offsetTop < box.clientHeight ? 0 : target.offsetTop-44;
}

function seek(i, fromList=false) {
  if(!film || i<0 || i>=film.shots.length) return;
  showShot(i);
  const start=film.shots[i].start/24;
  // Stay just inside the frame interval; a seek never starts audio without the visitor.
  if(video.readyState>=1) video.currentTime=start+0.012;
  else pending=start+0.012;
  selectTab('onair');
  if(fromList) {
    $('onair').focus({preventScroll:true});
    const bounds=video.getBoundingClientRect();
    if(bounds.top<0 || bounds.bottom>innerHeight) video.scrollIntoView({block:'start'});
  }
  history.replaceState(null,'','#'+film.slug+'/'+(i+1));
}

function tracking() {
  if(!film || pending!==null || !video.readyState) return;
  const frame=Math.floor(video.currentTime*24+.0001);
  const next=film.shots.findIndex(shot=>frame<shot.end);
  showShot(next<0 ? film.shots.length-1 : next);
}
video.addEventListener('loadedmetadata',()=>{
  if(pending!==null) {
    const to=pending; pending=null;
    video.currentTime=to;
  }
});
for(const event of ['timeupdate','seeking','seeked','ended']) video.addEventListener(event,tracking);
video.addEventListener('error',()=>{if(film && video.hasAttribute('src')) $('problem').hidden=false;});
$('before').onclick=()=>seek(index-1);
$('after').onclick=()=>seek(index+1);
for(const id of buttons) $(id).onclick=()=> {
  selectTab(id);
  const suffix=({onair:String(index+1),dialogue:'script',story:'board'})[id];
  history.replaceState(null,'','#'+film.slug+'/'+suffix);
};

function loadFilm(movie) {
  film=movie; index=-1; pending=null;
  $('problem').hidden=true;
  video.pause();
  video.poster=file(movie,'cover.webp');
  video.src=file(movie,'film.mp4');
  video.setAttribute('aria-label','播放《'+movie.title+'》');
  $('info').replaceChildren(add('small',[movie.object,movie.mode,mmss(movie.seconds),movie.shots.length+' 镜'].join('　/　')),
    add('h1',movie.title),add('p',movie.summary),add('p',movie.note,'limit'));
  $('mp4').href=video.src;
  $('book').href=file(movie,'script.md');
  $('book').download=movie.title+'-剧本与分镜.md';
  $('srt').href=file(movie,'subtitles.srt');
  $('srt').download=movie.title+'.srt';
  const refs=$('facts');
  refs.replaceChildren(add('p',movie.note),add('p','以下是创作时使用的资料。台词、表情和镜头调度记录的是创作安排，实际画面请以成片为准。'));
  for (const [key,f] of Object.entries(movie.facts)) {
    const p=add('p',null,'fact');
    const a=link(f.publisher+' · '+f.name+' ↗',f.url);
    a.target='_blank';
    a.rel='noopener noreferrer';
    p.append(add('code',key),' '+f.claim+' ',a);
    refs.append(p);
  }
  $('refs').open=false;
  for(const a of $('switches').children) {
    if(a.hash==='#'+movie.slug) a.setAttribute('aria-current','page');
    else a.removeAttribute('aria-current');
  }
  lists();
  showShot(0);
}

function navigate() {
  const [slug,mode]=location.hash.slice(1).split('/');
  const selected=films.find(item=>item.slug===slug);
  $('shelf').hidden=!!selected;
  $('theatre').hidden=!selected;
  if(!selected) {
    document.title='作品展示 · 物证博物馆影片工坊';
    if(film) {
      video.pause(); film=null; pending=null;
      video.removeAttribute('src'); video.removeAttribute('poster'); video.load();
    }
  } else {
    document.title=selected.title+' · 作品展示 | 物证博物馆影片工坊';
    if(selected!==film) loadFilm(selected);
    selectTab(mode==='board'?'story':mode==='script'?'dialogue':'onair');
    if(/^[0-9]+$/.test(mode||'')) seek(Number(mode)-1);
  }
  window.scrollTo(0,0);
}
window.addEventListener('hashchange',navigate);
collection();
navigate();
