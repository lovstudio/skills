// Exercise the production uploader against an isolated, synthetic form.
// This file runs only in node. No browser or network is involved.
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';

const sha = value => createHash('sha256').update(value).digest('hex');
const source = fileURLToPath(import.meta.url);
const bridge = readFileSync(new URL('../scripts/ui/video-library.mjs', import.meta.url),'utf8');
const execute = new (async()=>{}).constructor('cfg','taskSpace','document','location',
  bridge.slice(0,bridge.lastIndexOf('try {\n  console.log(')) + '\nreturn await run();');

async function scenario(mode) {
  const actions = [];
  const cfg = {account:'demo', mode:'upload', space:7, title:'demo video', cover:4, source,
    sha:sha(readFileSync(source)), controls:[sha(JSON.stringify('wxv_1'))]};
  cfg.agreementFor = mode==='changed' ? 'changed' : cfg.sha;
  let cropped=false, modal=false, uploaded=false, saved=false;
  const visible = {getBoundingClientRect:()=>({width:10,height:10,x:0,y:0})};
  const original={...visible,checked:false};
  const consent={...visible,checked:false,closest:()=>({innerText:'公众平台视频上传服务规则'})};
  const image={...visible,complete:true,naturalWidth:1,naturalHeight:1};
  const images=[image,image,image];
  const preview={innerText:'重新选择',querySelectorAll:()=>images,querySelector:()=>null};
  const cover={recommendCoverStatus:'normal',recommendCovers:[1,2,3,4],editCoverDialog:{},
    validate:()=>true,onClickCover(index){actions.push('cover');modal=true;
      this.editCoverIdx=index;this.editCoverDialog.isShow=true;}};
  const vm={$options:{name:'mp-video-edit-form'},$refs:{cover},form:{title:''},
    videoStatus:0,isAddVideo:true,isSaveBtnDisabled:false,onClickSave(){},
    polosave(flag){actions.push(flag===false?'save':'wrong');this.whichBtnClicked='save';saved=true;}};
  const form={__vue__:vm};
  const input={files:[],form,__vue__:{$options:{name:'mp-video-upload'},uploaderObj:{},$parent:vm}};
  const title={form,dispatchEvent(){vm.form.title=this.value;}};
  const dialog={innerText:'封面预览 视频消息封面',getAnimations:()=>mode==='moving'?[{pending:true}]:[],
    querySelectorAll:key=>key==='img'?images:[{width:10,height:10}]};
  const done={...visible,innerText:'完成',closest:s=>s==='button'?done:dialog};
  const row={title:'other',vid:'wxv_1'};
  const label={innerText:'other',closest:()=>({cells:[{}, {innerText:'已通过'}]}),
    __vue__:{$props:{data:{body:[{name:{data:row},status:{data:row}}]}}}};
  const location={origin:'https://mp.weixin.qq.com',pathname:'/cgi-bin/filepage'};
  const document={readyState:'complete',links:[{innerText:'公众平台视频上传服务规则',
      href:location.origin+'/?key='+(mode==='wrong_rule'?'changed':'11534769283aZG4O')}],
    body:{get innerText(){return saved?cfg.title:'内容管理 添加视频 '+(uploaded?'视频上传成功 video_form.mjs ':'')+
      (modal?'封面预览':'');}},
    elementFromPoint:()=>done,
    querySelector(k){
      if(k.includes('nav_current'))return {innerText:'视频'};
      if(k.includes('name=vid'))return input;
      if(k.includes('name=title'))return saved?null:title;
      if(k==='.cover__preview')return cropped?preview:null;
    },
    querySelectorAll(k){
      if(k.includes('nickname'))return [{...visible,innerText:'demo'}];
      if(k==='li.weui-desktop-tab__nav a')return [{...visible,innerText:'视频'}];
      if(k.includes('simple-video'))return [label];
      if(k.includes('name=vid'))return [input];
      if(k.includes('checkbox'))return [original,consent];
      if(k==='button')return [{...visible,innerText:'保存'},...(modal?[done]:[])];
      if(k.includes('cover__options'))return [image,...images];
      if(k.includes('cover__preview'))return cropped?images:[];
      return [];
    }};
  const tab={openedBy:'agent',url:async()=>'about:blank',goto:async()=>{},close:async()=>{},
    waitForEvent:async()=>tab,waitForSelector:async()=>{},waitForLoadState:async()=>{},
    evaluate:async(fn,arg)=>fn(arg),waitForFunction:async(fn,arg)=>{
      if(!fn(arg))throw Error('wait');return true;
    },
    click:async key=>{
      if(key.includes('视频'))location.pathname='/cgi-bin/appmsg';
      if(key.includes('完成')){
        actions.push('crop');
        if(mode==='retry_crop' && actions.filter(x=>x==='crop').length===1)return;
        cropped=true;modal=false;
      }
      if(key.includes('checkbox')){
        actions.push('consent');consent.checked=vm.form.agree=true;
        if(mode==='original')original.checked=true;
      }
    },
    setInputFiles:async()=>{actions.push('upload');uploaded=true;vm.videoStatus=2;title.value='video_form';}};
  const status=await execute(cfg,async()=>({newPage:async()=>tab}),document,location)
    .catch(err=>err.stage||err.message);
  return [status,actions];
}

assert.deepEqual(await scenario('normal'),['save_requested',['upload','cover','crop','consent','save']]);
assert.deepEqual(await scenario('retry_crop'),['save_requested',['upload','cover','crop','crop','consent','save']]);
assert.deepEqual(await scenario('original'),['before_save',['upload','cover','crop','consent']]);
assert.deepEqual(await scenario('moving'),['wait',['upload','cover']]);
assert.deepEqual(await scenario('wrong_rule'),['unexpected_page_or_rules',[]]);
assert.deepEqual(await scenario('changed'),['file_or_approval_changed',[]]);
