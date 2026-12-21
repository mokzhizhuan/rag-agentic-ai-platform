/* RAG i18n v5 */
import {createInstance} from 'i18next'
import {initReactI18next, useTranslation} from 'react-i18next'
import en from './i18n/locales/en.json'
import zh from './i18n/locales/zh-CN.json'
import ko from './i18n/locales/ko.json'
import ja from './i18n/locales/ja.json'
const key='rag.interface.language'
type Lang='en'|'zh-CN'|'ja'|'ko'
function read():Lang {
 try {const v=localStorage.getItem(key);if(v==='zh-CN'||v==='ja'||v==='ko') return v} catch {}
 return 'en'
}
let current=read()
if(typeof document!=='undefined')document.documentElement.lang=current

export const i18n=createInstance()
void i18n.use(initReactI18next).init({
 lng:current, fallbackLng:'en', load:'currentOnly', initAsync:false, showSupportNotice:false,
 keySeparator:false, nsSeparator:false, returnEmptyString:false,
 interpolation:{escapeValue:false}, react:{useSuspense:false},
 resources:{en:{translation:en},'zh-CN':{translation:zh},ja:{translation:ja},ko:{translation:ko}}
})
export function useRagLanguage(){return useTranslation(undefined,{i18n}).i18n.language as Lang}
export function ragText(en:string):string {
 if(!Object.prototype.hasOwnProperty.call(i18n.getResourceBundle('en','translation'),en))return en
 return i18n.t(en,{defaultValue:en,skipInterpolation:true})
}
export function ragUpdatedAt(iso:string){
 const date=new Date(iso)
 if(current!=='en')return date.toLocaleString(current,{year:'numeric',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false})
 return date.toLocaleDateString('en-GB',{day:'numeric',month:'short',year:'numeric'})+', '+date.toLocaleTimeString('en-US',{hour:'numeric',minute:'2-digit',hour12:true})
}
export function LanguageMenu(){
 const value=useRagLanguage()
 return <select className="rag-language-picker" aria-label="Language / 语言 / 言語 / 언어" value={value} style={{width:'auto',maxWidth:'29vw',minWidth:0,padding:'6px',background:'#111a2b',color:'#f0f5ff',border:'1px solid #566282',borderRadius:7,fontSize:14}} onChange={e=>{
 current=e.currentTarget.value as Lang
 if(typeof document!=='undefined')document.documentElement.lang=current
 try{localStorage.setItem(key,current)}catch{}
 void i18n.changeLanguage(current)
 }}>
 <option lang="en" value="en">English</option>
 <option lang="zh-CN" value="zh-CN">简体中文</option>
 <option lang="ja" value="ja">日本語</option>
 <option lang="ko" value="ko">한국어</option>
 </select>
}


export function ragDisplay(value:unknown):string{
 const s=String(value??'')
 if(current==='en')return s
 const prefix='Generation failed: '
 if(s.startsWith(prefix))return ragText(prefix)+ragText(s.slice(prefix.length))
 const split=s.indexOf(' — ')
 if(split>0&&ragText(s)===s)return ragText(s.slice(0,split))+s.slice(split)
 return ragText(s)
}
