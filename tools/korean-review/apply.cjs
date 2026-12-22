const fs=require('node:fs'),path=require('node:path')
if(fs.existsSync('frontend/src/i18n'))process.chdir('frontend')
const dir='src/i18n/locales/',ko=dir+'ko.json',tool='scripts/rag-i18n.cjs'
const read=f=>fs.readFileSync(f,'utf8'),json=f=>JSON.parse(read(f).replace(/^\uFEFF/,''))
const en=json(dir+'en.json'),d=json(ko),review=json(path.join(__dirname,'ko.review.json'))
const changed=[]
for(const [key,v] of Object.entries(review)){
 if(!Object.hasOwn(en,key)){console.warn('Skipped absent key:',key);continue}
 if(!/[가-힣]/.test(v))throw Error(key)
 if(d[key]!==v){changed.push(key);d[key]=v}
}
function auditKorean(en,ko){
 const review=[]
 for(const [k,v] of Object.entries(en)){
  const text=ko[k]
  if(!text?.trim()){review.push({key:k,reason:'missing'});continue}
  const words=text.replace(/https?:\/\/\S+|\{\{.*?\}\}|\b(?:Ollama|LangChain|LangGraph|Langflow|LangSmith|Langfuse|LlamaIndex|OpenAI|Gemini|Groq|OpenRouter|Keycloak|PostgreSQL|Python|Markdown|Top-K|pgvector|JavaScript|TypeScript|React|RAGAS|Docker|GitHub|Microsoft|Google|Ctrl|Shift|MiB|KiB|ms)\b/g,' ')
  if(!/[가-힣]/.test(text)&&/[a-z]{2}/.test(words))review.push({key:k,value:text,reason:text.trim()===v.trim()?'same as English':'no Hangul'})
  else if(/[가-힣]/.test(text)&&/\b[A-Za-z]*[a-z]{3,}\b/.test(words))review.push({key:k,value:text,reason:'mixed text'})
 }
 return review
}
const old=read(tool)
let next=old
if(!old.includes('function auditKorean(')){
 if(!old.includes('const missing=Object.keys(en).filter')||!old.includes('v.trim()!==k.trim()'))throw Error('Expected V6 scanner. No changes made.')
 next=auditKorean.toString()+'\n'+old.replace('const missing=Object.keys(en).filter',`
 if(mode==='check'&&targets.ko){
  const flags=auditKorean(en,targets.ko)
  console.log('Korean review candidates:',flags.length,'(may include technical terms)')
  if(flags.length)console.table(flags.slice(0,12).map(x=>({reason:x.reason,key:x.key.slice(0,50)})))
 }
 const missing=Object.keys(en).filter`).replace("v.trim()!==k.trim()","(v.trim()!==k.trim()||auditKorean({[k]:k},{[k]:v}).length>0)")
 new Function(next)
}
const backup='.ko-review-'+Date.now()
fs.mkdirSync(backup)
for(const f of [ko,tool])fs.copyFileSync(f,backup+'/'+path.basename(f))
try{
 if(changed.length)fs.writeFileSync(ko,JSON.stringify(d,null,2)+'\n')
 if(next!==old)fs.writeFileSync(tool,next)
 for(const [k,v] of Object.entries(review))if(Object.hasOwn(en,k)&&json(ko)[k]!==v)throw Error(k)
}catch(e){for(const f of [ko,tool])fs.copyFileSync(backup+'/'+path.basename(f),f);throw e}
const flags=auditKorean(en,d)
fs.writeFileSync(backup+'/review.json',JSON.stringify(flags,null,2))
console.log('Updated Korean labels:',changed.length,'Review candidates:',flags.length,'Backup and report:',backup)
