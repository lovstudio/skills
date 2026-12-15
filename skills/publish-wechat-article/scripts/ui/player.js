'use strict';
const $$=(s,el=document)=>[...el.querySelectorAll(s)];
const players=$$('video,audio');
function clearButtons(){for(const x of $$('.active[data-for]')){x.classList.remove('active');x.setAttribute('aria-pressed','false')}}
function solo(on){for(const a of players) if(a!==on&&!a.paused)a.pause()}
function fail(a){const f=a.closest('.soundslot');if(f)f.querySelector('.alert').textContent='这段声音或视频没能打开。请用支持该格式的浏览器重试。'}
for(const a of players){
 a.addEventListener('play',()=>{solo(a);clearButtons();const button=document.querySelector('[data-for="'+a.id+'"]');if(button&&button.hasAttribute("data-sample")){button.classList.add('active');button.setAttribute('aria-pressed','true')}});
 a.addEventListener('ended',clearButtons);
 a.addEventListener('error',()=>fail(a));
 if(a.dataset.start){a.addEventListener('loadedmetadata',()=>{if(!a.currentTime&&a.paused)a.currentTime=+a.dataset.start},{once:true})}
}
for(const b of $$('button[data-for]')){
 b.addEventListener('click',()=>{const a=document.getElementById(b.dataset.for);solo(a);a.currentTime=+(b.dataset.seek??a.dataset.start??0);a.play().catch(e=>{if(e.name!=='AbortError')fail(a)})})
}
document.addEventListener('toggle',e=>{if(e.target.tagName==='DETAILS'&&!e.target.open){for(const a of $$('audio,video',e.target)) a.pause();clearButtons()}},true);
const dlg=document.querySelector('dialog'),box=dlg.querySelector('.scroll'),full=box.querySelector('img');
for(const im of $$('img[data-enlarge]')){
 im.tabIndex=0;im.setAttribute('role','button');im.setAttribute('aria-label','放大查看'+im.alt);
 const open=()=>{full.src=im.src;full.alt=im.alt;dlg.showModal();box.scrollTo(0,0)};
 im.addEventListener('click',open);im.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();open()}})
}
dlg.querySelector('button').onclick=()=>dlg.close();
dlg.addEventListener('close',()=>full.removeAttribute('src'));
