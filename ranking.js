'use strict';
// 浏览器只接收预审题目、事实卡与 BGE-M3 相似度。排序在每次调整后重新计算。
const rankTopics = (() => {
  const {subjects, config} = catalog;
  const mean = values => values.reduce((n, x) => n + x, 0) / values.length;
  const overlap = (a, b) => a.refs.filter(k => b.refs.includes(k)).length;
  const jaccard = (a, b) => overlap(a, b) / new Set([...a.refs, ...b.refs]).size;
  const angleList = (sub, t) => t.refs.map(k => sub.facts[k].angle);
  const pool = new Map(subjects.flatMap(sub => sub.items.map(t =>
    [t.id, {...t, tags: [...new Set(angleList(sub, t))]}])));
  const order = (a, b) => b.score - a.score || a.id.localeCompare(b.id);
  const decay = i => 2 ** (-i / 8);

  // 还原 feedback.py 中的角度偏向。最新一票优先，每题只计一次。
  function feedback(votes) {
    const counts = new Map(), marks = new Map();
    for (const [id, sign] of votes.slice(0, 40)) {
      if (!pool.has(id) || marks.has(id) || Math.abs(sign) !== 1) continue;
      const {tags} = pool.get(id), weight = decay(marks.size);
      marks.set(id, {sign, weight});
      for (const tag of tags) {
        const stat = counts.get(tag) || {vote: 0, mass: 0};
        stat.vote += sign * weight / tags.length;
        stat.mass += weight / tags.length;
        counts.set(tag, stat);
      }
    }
    function signal(id, angles) {
      const prior = mean(angles.map(tag => {
        const s = counts.get(tag);
        return s ? s.vote / (2 + s.mass) : 0;
      }));
      const own = marks.get(id);
      const direct = own ? 0.8 * own.weight : 0;
      return (1 + direct * (own?.sign || 0) + (1 - direct) * prior) / 2;
    }
    return {marks, signal};
  }

  function diversify(candidate, sub) {
    const {semantic, relevance} = config.mmr;
    const picked = [];
    for (let round = 0; round < 3; round++) {
      const rest = candidate.filter(t => !picked.includes(t));
      for (const t of rest) {
        const penalty = Math.max(0, ...picked.map(p =>
          semantic * sub.similarity[t.index][p.index] + (1 - semantic) * jaccard(t, p)));
        t.mmr = round ? relevance * t.score - (1 - relevance) * penalty : t.score;
      }
      rest.sort((a, b) => b.mmr - a.mmr || order(a, b));
      picked.push(rest[0]);
    }
    return picked;
  }

  function cover(top, all, explicit) {
    const full = set => explicit.every(tag => set.some(t => t.tags.includes(tag)));
    if (explicit.length !== 2 || full(top)) return;
    const [a,b,c] = top;
    const crowd = t => Number(jaccard(t, a) >= .5) + Number(jaccard(t, b) >= .5);
    const gap = config.paired_gap + 1e-8;
    const last = t => +t.mmr.toFixed(6);
    const ok = all.filter(t => !top.includes(t) && full([a,b,t]) && crowd(t) <= crowd(c)
      && last(c) - last(t) <= gap && c.score - t.score <= gap);
    if (ok.length) top[2] = ok.sort((x,y) => last(y) - last(x) || order(x,y))[0];
  }

  function promote(top, all, explicit, marks) {
    const first = top[0];
    if (marks.get(first.id)?.sign === 1) return;
    const near = all.filter(t => marks.get(t.id)?.sign === -1 &&
      (t === first || (overlap(t, first) >= 2 && jaccard(t, first) >= 2 / 3)));
    if (!near.length) return;
    const gap = .05 * Math.max(...near.map(t => marks.get(t.id).weight));
    const relevant = t => t.tags.some(tag => explicit.includes(tag));
    const choices = top.slice(1).filter(t => marks.get(t.id)?.sign !== -1 &&
      first.score - t.score <= gap + 1e-12 && !near.some(p => overlap(p,t)) &&
      (!relevant(first) || relevant(t)));
    if (choices.length) {
      const best = choices.sort((a,b) => b.score - a.score)[0];
      top.splice(top.indexOf(best), 1);
      top.unshift(best);
    }
  }

  return (subject, interests, depth, votes = []) => {
    const sub = subjects[subject], key = interests.join('');
    const tags = catalog.profiles[key], {marks, signal} = feedback(votes);
    const rows = sub.items.map((item,index) => {
      const angles = angleList(sub, item);
      const fractions = angles.map(a => a === tags[0] ? 1 : a === tags[1] ? .8 : .25);
      const bonus = tags.length === 1 ? config.bonus : 0;
      const A = bonus * Math.max(...fractions) + (1-bonus) * mean(fractions);
      const features = {S: item.semantic[key], A, D: 1 - Math.abs(depth - item.depth) / 2,
        H: signal(item.id, angles)};
      return {...pool.get(item.id), index, features};
    });
    const h = rows.map(t => t.features.H);
    const useFeedback = Math.max(...h) - Math.min(...h) > 1e-10;
    const {S,A,D} = config.weights, scale = (useFeedback ? .82 : 1) / (S + A + D);
    const weights = {S: S * scale, A: A * scale, D: D * scale};
    if (useFeedback) weights.H = .18;
    for (const t of rows) {
      t.score = Object.entries(weights).reduce((s,[k,w]) => s + w * t.features[k],0);
    }
    const top = diversify(rows, sub);
    if (marks.size) promote(top, rows, tags, marks);
    else cover(top, rows, tags);
    return {top, weights, tags};
  };
})();
