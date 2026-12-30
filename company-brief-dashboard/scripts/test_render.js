// Optional deep check: renders the page in jsdom, draws every chart, exercises filters. Needs: npm i jsdom @napi-rs/canvas
// Usage: node test_render.js <html> [png_out_dir]
const {JSDOM,VirtualConsole}=require('jsdom');const fs=require('fs');
const html=fs.readFileSync(process.argv[2],'utf8');
const errs=[];const vc=new VirtualConsole();vc.on('jsdomError',e=>errs.push(String(e.message).slice(0,200)));vc.on('error',e=>errs.push('console.error '+String(e).slice(0,200)));
const dom=new JSDOM(html,{runScripts:'dangerously',resources:'usable',pretendToBeVisual:true,virtualConsole:vc,beforeParse(w){w.IntersectionObserver=class{observe(){}disconnect(){}};w.ResizeObserver=class{observe(){}unobserve(){}disconnect(){}};w.scrollTo=()=>{};
  const P=w.HTMLElement.prototype; for(const [k,v] of [['clientWidth',720],['offsetWidth',720],['clientHeight',260],['offsetHeight',260]]) Object.defineProperty(P,k,{get(){ if(this.classList&&this.classList.contains('cv')) return k.endsWith('Width')?720:parseInt(this.style.height)||260; return v;},configurable:true});
  P.getBoundingClientRect=function(){const h=this.classList&&this.classList.contains('cv')?(parseInt(this.style.height)||260):260;return {width:720,height:h,top:0,left:0,right:720,bottom:h,x:0,y:0,toJSON(){}}};}});
setTimeout(()=>{
 const w=dom.window,d=w.document;
 console.log('sections:',[...d.querySelectorAll('#sections section')].map(s=>s.id).join(','));
 console.log('nav:',[...d.querySelectorAll('#navLinks h6')].map(h=>h.textContent).join('|'),'links',d.querySelectorAll('#navLinks a').length);
 console.log('charts:',w.eval('Object.keys(CH).join(",")'));
 console.log('errbox:',d.getElementById('errbox').textContent||'(none)');
 fs.mkdirSync((process.argv[3]||'png'),{recursive:true});
 for(const id of w.eval('Object.keys(CH)')){ try{ const c=w.eval('CH["'+id+'"]'); const u=c.canvas.toDataURL('image/png'); fs.writeFileSync((process.argv[3]||'png')+'/'+id+'.png',Buffer.from(u.split(',')[1],'base64')); }catch(e){console.log('png fail',id,e.message)} }
 console.log('pngs:',fs.readdirSync((process.argv[3]||'png')).length);
 // interactions
 const click=el=>el.dispatchEvent(new w.MouseEvent('click',{bubbles:true}));
 click(d.querySelector('[data-jfn="Manufacturing & production"]')); console.log('jobs filtered:',d.getElementById('jbCount').textContent);
 click(d.querySelector('[data-ncat="Partnerships"]')); console.log('news filtered:',d.getElementById('nwCount').textContent);
 click(d.querySelector('[data-li="20"]')); console.log('li 20 posts:',d.querySelectorAll('#linkedin .post').length);
 click(d.querySelector('[data-li="all"]')); console.log('li all posts:',d.querySelectorAll('#linkedin .post').length);
 click(d.querySelector('[data-gd="low"]')); console.log('reviews 1-2 star:',d.querySelectorAll('#reviews .rev').length);
 const q=d.getElementById('jbQ'); q.value='welding'; q.dispatchEvent(new w.Event('input',{bubbles:true})); console.log('jobs search welding:',d.getElementById('jbCount').textContent);
 console.log('badges in nav:',/open web|akta\.pro|llm/i.test(d.getElementById('nav').textContent));
 console.log('errors:',errs);
 process.exit(0);
},1500);
