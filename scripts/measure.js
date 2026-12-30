// Read-only desktop profile measurement. Optional CSS backdrop size at the last line.
((staticSize) => {
  const style = e => getComputedStyle(e);
  const round = n => Math.round(n * 1000) / 1000;
  const viewport = {width: document.documentElement.clientWidth, height: innerHeight};
  const visible = e => {
    const r = e.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && r.right > 0 && r.bottom > 0 &&
      r.left < viewport.width && r.top < viewport.height &&
      (e.checkVisibility ? e.checkVisibility({checkOpacity:true, checkVisibilityCSS:true}) :
        style(e).visibility === 'visible' && +style(e).opacity > 0);
  };
  const find = (root, q) => [...root.querySelectorAll(q)].filter(visible);
  const box = (e, area = 'content-box') => {
    const r = e.getBoundingClientRect(), s = style(e);
    const inset = d => area === 'border-box' ? 0 : (parseFloat(s['border'+d+'Width']) || 0) +
      (area === 'content-box' ? parseFloat(s['padding'+d]) || 0 : 0);
    const l = inset('Left'), t = inset('Top');
    return [r.left+l, r.top+t, r.width-l-inset('Right'), r.height-t-inset('Bottom')].map(round);
  };
  const length = (v, span) => /^-?[\d.]+%$/.test(v) ? parseFloat(v)*span/100 :
    /^-?[\d.]+px$/.test(v) ? parseFloat(v) : NaN;
  // Return the full painted image before clipping. Complex layouts need manual measurement.
  const paint = ([x,y,w,h], size, fit, position) => {
    if (!size || !size.every(v => v > 0)) return null;
    const [a,b] = size, ratio = Math.min(w/a, h/b);
    let rw, rh;
    if (fit === 'fill') [rw,rh] = [w,h];
    else if (['cover','contain','none','scale-down'].includes(fit)) {
      const scale = fit === 'cover' ? Math.max(w/a,h/b) :
        fit === 'contain' ? ratio : fit === 'none' ? 1 : Math.min(1,ratio);
      rw = a*scale; rh = b*scale;
    } else {
      const [u,v='auto'] = fit.split(' ');
      rw = u === 'auto' ? null : length(u,w);
      rh = v === 'auto' ? null : length(v,h);
      rw ??= rh === null ? a : rh*a/b;
      rh ??= rw*b/a;
    }
    const pos = position.split(' ');
    if (pos.length !== 2) return null;
    const rect = [x+length(pos[0],w-rw),y+length(pos[1],h-rh),rw,rh];
    return rect.every(Number.isFinite) && rw > 0 && rh > 0 ? rect.map(round) : null;
  };
  const media = e => {
    const rect = box(e), s = style(e);
    const natural = [e.videoWidth ?? e.naturalWidth, e.videoHeight ?? e.naturalHeight];
    return {rect, natural, objectFit:s.objectFit, objectPosition:s.objectPosition,
      paint:paint(rect,natural,s.objectFit,s.objectPosition)};
  };
  const resize = img => {
    const data = {};
    try {
      const url = new URL(img.currentSrc);
      if (!/(^|\.)(steamusercontent\.com|steamstatic\.com|steamuserimages-a\.akamaihd\.net)$/i.test(url.hostname)) return data;
      for (const key of ['imw','imh','w','h','width','height','ima','impolicy']) {
        const value = url.searchParams.get(key);
        if (/^\d{1,5}$/.test(value)) data[key] = Number(value);
        else if (/^(fit|fill|inside|resize|letterbox|crop)$/i.test(value)) data[key] = value;
      }
    } catch { /* no selected source */ }
    return data;
  };
  const image = e => {
    const slot = e.closest('.screenshot_showcase_screenshot, .artwork_showcase_screenshot');
    return {...media(e), slot:slot ? box(slot) : null, resize:resize(e)};
  };
  const page = find(document,'div.profile_page')[0];
  const video = page && find(page,'.profile_animated_background > video')[0];
  const sidebar = find(document,'.profile_rightcol')[0];
  const panel = sidebar ? {rect:box(sidebar,'border-box'), color:style(sidebar).backgroundColor,
    blur:/blur\([\d.]+px\)/.exec(style(sidebar).backdropFilter)?.[0] || null} : null;
  const theme = [...document.body.classList].find(c => /^[A-Za-z][A-Za-z0-9]{0,31}Theme$/.test(c)) || null;
  let background = null;
  if (page) {
    const fullWidth = page.classList.contains('full_width_background');
    if (video) background = {type:'video', fullWidth, ...media(video)};
    else {
      const s = style(page), rect = box(page,s.backgroundOrigin);
      const single = /^url\(/.test(s.backgroundImage) && !s.backgroundImage.includes('),');
      const ok = single && s.backgroundAttachment === 'scroll' && s.backgroundRepeat === 'no-repeat';
      background = {type:single ? 'css-image' : 'unknown', fullWidth, rect,
        size:s.backgroundSize, position:s.backgroundPosition, repeat:s.backgroundRepeat,
        paint:ok ? paint(rect,staticSize,s.backgroundSize,s.backgroundPosition) : null};
    }
  }
  const candidates = find(document,'.screenshot_showcase_primary img, .artwork_showcase_primary img')
    .map(e => {
      const group = e.closest('.screenshot_showcase, .artwork_showcase, .profile_customization');
      const main = image(e);
      const side = group ? find(group,'.screenshot_showcase_rightcol img, .artwork_showcase_rightcol img')
        .map(image).sort((a,b) => a.rect[1]-b.rect[1]) : [];
      const [x,y,w] = main.rect, bg = background?.paint;
      const single = e.closest('.screenshot_showcase_primary.single, .artwork_showcase_primary.single');
      return {
        kind:single ? 'single' : side.length ? 'paired' : 'unknown', main, side,
        gap:side.length ? round(side[0].rect[0]-x-w) : null,
        dy:side.length ? round(side[0].rect[1]-y) : null,
        origin:bg ? [Math.round(x-bg[0]),Math.round(y-bg[1])] : null,
        background_size:bg ? bg.slice(2).map(Math.round) : null
      };
    });
  return {viewport, theme, panel, background, candidates};
})(null)
